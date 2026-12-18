"""Check a local wheel with Python/TOML and Node/JSON peers, without AI hosts or providers."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = "2025-11-25"
FAMILIES = {"tools/list": ("tools", "name"), "resources/list": ("resources", "uri"),
            "resources/templates/list": ("resourceTemplates", "uriTemplate"), "prompts/list": ("prompts", "name")}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write(path, value):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


@asynccontextmanager
async def connect(entry, env, path):
    with path.open("xb") as trace:
        child = await asyncio.create_subprocess_exec(
            entry["command"], *entry["args"], env={**env, **entry.get("env", {})}, cwd=path.parent,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, limit=8 * 1024 * 1024)
        serial = 0

        async def rpc(method, **params):
            nonlocal serial
            serial += 1
            msg = dict(jsonrpc="2.0", method=method, params=params)
            if method != "notifications/initialized":
                msg["id"] = serial
            wire = (json.dumps(msg) + "\n").encode()
            trace.write(wire)
            child.stdin.write(wire)
            await child.stdin.drain()
            if "id" not in msg:
                return
            data = await asyncio.wait_for(child.stdout.readline(), 60 if method == "initialize" else 120)
            trace.write(data)
            require(data.endswith(b"\n"), "Incomplete response line")
            reply = json.loads(data)
            require(reply["jsonrpc"] == "2.0" and type(reply["id"]) is int and reply["id"] == serial,
                    "Mismatched response")
            if method == "resources/subscribe":
                require("result" not in reply and reply["error"]["code"] == -32601, "Unexpected subscriptions")
                return
            require("error" not in reply and isinstance(reply.get("result"), dict), "RPC failed: " + method)
            return reply["result"]

        try:
            hello = await rpc("initialize", protocolVersion=PROTOCOL, capabilities={},
                              clientInfo={"name": "urban-python-check", "version": "1"})
            require(hello["protocolVersion"] == PROTOCOL and
                    hello["capabilities"] == dict(tools={}, resources={}, prompts={}), "Negotiation failed")
            await rpc("notifications/initialized")
            yield rpc
        finally:
            child.stdin.close()
            try:
                await asyncio.wait_for(child.wait(), 30)
            except TimeoutError:
                child.kill()
                await child.wait()
                raise
        require(child.returncode == 0 and not await child.stdout.read(), "Unclean disconnect")


async def call(rpc, tool, **args):
    result = await rpc("tools/call", name=tool, arguments=args)
    require(not result.get("isError") and json.loads(result["content"][0]["text"]) == result["structuredContent"],
            "Tool content mismatch: " + tool)
    return result["structuredContent"]


async def discover(rpc):
    names = {}
    for method, (key, field) in FAMILIES.items():
        names[key] = set()
        params, visited = {}, set()
        while True:
            reply = await rpc(method, **params)
            for item in reply[key]:
                require(item[field] and item[field] not in names[key], "Duplicate discovery item")
                names[key].add(item[field])
            cursor = reply.get("nextCursor")
            if not cursor:
                break
            require(cursor not in visited, "Repeated cursor")
            visited.add(cursor)
            params = dict(cursor=cursor)
    await rpc("resources/subscribe", uri="example://unsupported")
    require(await rpc("ping") == {}, "No recovery from unsupported method")
    operations = []
    while True:
        page = await call(rpc, "urban_catalog", query="", offset=len(operations))
        require(page["match_count"] == page["tool_count"] == len(names["tools"]), "Wrong tool count")
        require(page["operations"], "Empty catalog page")
        operations.extend(row["name"] for row in page["operations"])
        if page["next_offset"] is None:
            break
        require(page["next_offset"] == len(operations) < page["match_count"], "Catalog page gap")
    require(len(operations) == len(set(operations)) and set(operations) == names["tools"], "Incomplete catalog")
    return names


async def python_peer(entry, env, out, profile):
    async with connect(entry, env, out / f"python-{profile}-1.jsonl") as rpc:
        names = await discover(rpc)
        if profile == "gdal":
            for prefix, count in (("", 1), ("vegetation_", 2)):
                scheme = prefix.replace("_", "-") + "metadata"
                prompt, tool = prefix + "justify_crs_selection", prefix + "vector_info"
                require(scheme + "://{file}/vector" in names["resourceTemplates"]
                        and prompt in names["prompts"] and tool in names["tools"], "Missing GDAL route")
                vector = await call(rpc, tool, uri="/data/sample.geojson")
                require(vector["feature_count"] == count and vector["crs"] == "EPSG:4326", "Wrong workspace")
                uri = scheme + "://%2Fdata%2Fsample.geojson/vector"
                item, = (await rpc("resources/read", uri=uri))["contents"]
                require(item["uri"] == uri and json.loads(item["text"]) == vector, "Resource mismatch")
                answer = await rpc("prompts/get", name=prompt, arguments={"dst_crs": "EPSG:32631"})
                require(any("EPSG:32631" in m["content"]["text"] for m in answer["messages"]), "Bad prompt")
            return
        require(not any(names[k] for k in names if k != "tools"), "Unexpected starter content")
        bad = await rpc("tools/call", name="starter_load_summary", arguments={"profile": {}})
        require(bad["isError"] and bad["_meta"]["org.polisplexity/error"]["code"] == "invalid_input",
                "Missing argument error")
        value = await call(rpc, "starter_load_summary", profile=dict(start_utc="2026-01-01T00:00:00Z",
                           unit="W", interval_minutes=60, series={"a": [1000, 2000], "b": [2000, 0]}))
        require(value["energy_kwh"] == 5 and value["coincident_peak_kw"] == 3, "Unexpected energy or peak")
        pid = (await call(rpc, "create_project", name="Río"))["project"]["project_id"]
        selected = await call(rpc, "select_project", project_id=pid)
        require(selected["selected_project_id"] == pid, "Selection failed")
    async with connect(entry, env, out / "python-starter-2.jsonl") as rpc:
        state = await call(rpc, "list_projects")
        require(state["selected_project_id"] is None and state["projects"] == [selected["project"]],
                "Unexpected session or storage state after restart")
        require(await call(rpc, "select_project", project_id=pid) == selected, "Project changed after reconnect")
        sample = await call(rpc, "starter_load_summary")
        require(sample["coincident_peak_kw"] == 8 and sample["energy_kwh"] == 6.5, "Failed after restart")


def provision(runtime):
    """Use a fresh two-module runtime and synthetic data. Leave live catalogs untouched."""
    runtime.mkdir()
    compose = (ROOT / "compose.yaml").read_text(encoding="utf8")
    (runtime / "compose.yaml").write_text(compose.replace("network_mode: bridge", "network_mode: none"),
                                           encoding="utf8")
    for module, case, package, count in (("municipal", "helsinki-service-inventory", "urban_mcp_case", 1),
                                         ("vegetation", "two-city-vegetation", "urban_mcp_vegetation", 2)):
        for directory, pattern in ((Path(package), "*.py"), (Path("cases", case), "*.json")):
            (runtime / directory).mkdir(parents=True)
            for source in (ROOT / directory).glob(pattern):
                shutil.copyfile(source, runtime / directory / source.name)
        workspace = runtime / ".urban-mcp/unified" / module
        workspace.mkdir(parents=True)
        features = [dict(type="Feature", properties=dict(code=f"P{i}"),
                         geometry=dict(type="Point", coordinates=[i * 0.001, 0])) for i in range(count)]
        write(workspace / "sample.geojson", dict(type="FeatureCollection", features=features))


def launch(command, node, work, out, profile, peer):
    env = {k: v for k, v in os.environ.items() if not k.startswith("URBAN_MCP_")}
    env["PYTHONNOUSERSITE"] = "1"
    folder = work / f"{peer}-{profile}"
    folder.mkdir()
    if profile == "gdal":
        context = os.environ.get("URBAN_MCP_DOCKER_CONTEXT") or subprocess.check_output(
            ["docker", "context", "show"], text=True, timeout=10).strip()
        endpoint = subprocess.check_output(["docker", "context", "inspect", "--format",
                                             "{{.Endpoints.docker.Host}}", context], text=True, timeout=10).strip()
        require(endpoint.startswith(("unix:///", "npipe:////./pipe/")), "Use a local Docker context")
        env["URBAN_MCP_DOCKER_CONTEXT"] = context
        provision(folder / "runtime")
        args = ["--runtime", str(folder / "runtime")]
        env["URBAN_MCP_MODULES"] = "municipal,vegetation"
        subprocess.run([command, *args, "refresh"], env=env, cwd=folder, check=True, timeout=180)
    else:
        (folder / "projects").mkdir()
        args = ["--projects-root", str(folder / "projects")]
    config = "codex" if peer == "python" else "json"
    raw = subprocess.check_output([command, *args, "setup", "--client", config], cwd=folder, env=env, timeout=30)
    env.pop("URBAN_MCP_MODULES", None)
    entry = (tomllib.loads(raw.decode())["mcp_servers"] if peer == "python"
             else json.loads(raw)["mcpServers"])["urban_mcp"]
    expected_env = {"URBAN_MCP_MODULES": "municipal,vegetation"} if profile == "gdal" else {}
    require(Path(entry["command"]) == command and entry["args"] == args + ["serve"]
            and entry.get("env", {}) == expected_env, "Wrong launcher settings")
    if peer == "python":
        asyncio.run(python_peer(entry, env, out, profile))
    else:
        subprocess.run([node, ROOT / "tools/compatibility_client.mjs", profile], input=raw, env=env,
                       cwd=out, check=True, timeout=600)


def install(wheel, work):
    venv = work / "client test"
    subprocess.run([sys.executable, "-I", "-B", "-m", "venv", venv], check=True, timeout=90)
    scripts = venv / ("Scripts" if os.name == "nt" else "bin")
    subprocess.run([scripts / ("python.exe" if os.name == "nt" else "python"), "-I", "-B", "-m", "pip", "--isolated", "--disable-pip-version-check",
                    "install", "--no-index", "--no-deps", "--no-cache-dir", wheel], check=True, timeout=90)
    return scripts / ("urban-mcp.exe" if os.name == "nt" else "urban-mcp")


def exchanges(path):
    """Read one complete, sequential session. The peers deliberately use different ID types."""
    data = path.read_bytes()
    require(data.endswith(b"\n"), "Incomplete transcript")
    lines = data.splitlines()
    packets = iter(json.loads(line) for line in lines)
    pairs, ids = [], set()
    for request in packets:
        require(request["jsonrpc"] == "2.0", "Wrong protocol")
        if request["method"] == "notifications/initialized":
            require(len(pairs) == 1 and "id" not in request, "Unexpected notification")
            continue
        reply = next(packets, None)
        require(reply and reply["jsonrpc"] == "2.0" and type(request["id"]) in (str, int)
                and type(request["id"]) is type(reply["id"]) and request["id"] == reply["id"]
                and request["id"] not in ids and (("result" in reply) != ("error" in reply)), "Broken exchange")
        ids.add(request["id"])
        pairs.append((request, reply))
    require(len(lines) == 2 * len(pairs) + 1 and pairs[0][0]["method"] == "initialize", "Incomplete session")
    return pairs


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def compare(left, right, profile):
    """Compare complete stable payloads. Project IDs and creation times belong to each peer."""
    same, pages = [], 0
    listings, shapes = {}, set()
    protocols = {}
    methods = []
    for peer, trace, expected in (("python", left, PROTOCOL), ("node", right, "2025-06-18")):
        offer, reply = trace[0]
        hello = reply["result"]
        require(offer["params"]["protocolVersion"] == hello["protocolVersion"] == expected,
                "Unexpected protocol version")
        protocols[peer] = expected
    for (a, x), (b, y) in zip(left, right, strict=True):
        method = a["method"]
        require(method == b["method"], "Method order changed")
        name = a["params"].get("name")
        require(name == b["params"].get("name"), "Different operations")
        methods.append(name or method)
        if method == "initialize":
            for field in ("serverInfo", "capabilities", "instructions"):
                require(x["result"][field] == y["result"][field], "Different initialization")
            continue
        if name in ("create_project", "list_projects", "select_project"):
            for reply in (x, y):
                result = reply["result"]
                require(json.loads(result["content"][0]["text"]) == result["structuredContent"],
                        "Truncated project data")
                record = result["structuredContent"]
                project = record["projects"][0] if name == "list_projects" else record["project"]
                require(project["name"] == "Río" and project["project_id"] and project["created_utc"],
                        "Unexpected project metadata")
            continue
        require(canonical(a["params"]) == canonical(b["params"]), "Different parameters")
        field = "result" if "result" in x else "error"
        require(field in y and canonical(x[field]) == canonical(y[field]), "Different complete reply: " + method)
        payload = x[field]
        same.append(payload)
        if method in FAMILIES:
            key = FAMILIES[method][0]
            listings[key] = listings.get(key, 0) + len(payload[key])
        if method == "resources/subscribe":
            require(field == "error" and payload["code"] == -32601, "Expected unsupported method")
            shapes.add("error.data")
        if method == "tools/call":
            shapes.add("isError + _meta" if payload.get("isError") else "content + structuredContent")
        if method in ("resources/read", "prompts/get"):
            key = "contents" if method == "resources/read" else "messages"
            require(payload[key], "Missing resource or prompt")
            shapes.add(key)
        if name == "urban_catalog":
            pages += 1
    ending = {
        "starter": ["starter_load_summary", "starter_load_summary", "create_project", "select_project"],
        "restart": ["list_projects", "select_project", "starter_load_summary"],
        "gdal": ["vector_info", "resources/read", "justify_crs_selection",
                 "vegetation_vector_info", "resources/read", "vegetation_justify_crs_selection"],
    }[profile]
    require(methods[-len(ending):] == ending, "Truncated session")
    if profile != "restart":
        require(pages > 1 and len(listings) == len(FAMILIES) and "resources/subscribe" in methods,
                "Incomplete discovery")
    return dict(protocols=protocols, server=hello["serverInfo"], capabilities=hello["capabilities"],
                exchanges_per_peer=len(left), discovery=listings, catalog_pages=pages,
                compared_result_types=sorted(shapes), identical_payloads=len(same),
                combined_sha256=sha256(canonical(same)).hexdigest() if same else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("output", type=Path, help="New private directory for complete synthetic transcripts")
    parser.add_argument("--gdal", action="store_true", help="Also exercise both prebuilt GDAL backends")
    args = parser.parse_args()
    node = shutil.which("node")
    require(node, "Install Node.js 20 or later")
    node_version = subprocess.check_output([node, "--version"], text=True).strip()
    require(int(node_version.lstrip("v").split(".")[0]) >= 20, "Use Node.js 20 or later")
    wheel = args.wheel.resolve(strict=True)
    out = args.output.resolve()
    out.mkdir(parents=True)
    report = dict(schema_version=1, wheel_sha256=sha256(wheel.read_bytes()).hexdigest(),
                  python=sys.version.split()[0], node=node_version,
                  deadlines_seconds=dict(initialize=60, request=120, shutdown=30), sessions={})
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)
        command = install(wheel, work)
        for profile in (["starter", "gdal"] if args.gdal else ["starter"]):
            for peer in ("python", "node"):
                launch(command, node, work, out, profile, peer)
            for number in ([1, 2] if profile == "starter" else [1]):
                name = profile if number == 1 else "restart"
                traces = [exchanges(out / f"{peer}-{profile}-{number}.jsonl") for peer in ("python", "node")]
                report["sessions"][name] = compare(*traces, name)
                print(name, report["sessions"][name]["exchanges_per_peer"], "exchanges per client")
                if name == "gdal":
                    report["routes"] = [dict(request=q, response=r) for q, r in traces[0]
                                        if q["method"] == "resources/read"]
                if name == "starter":
                    report["recovery"] = [dict(request=q, response=r) for q, r in traces[0]
                                          if q["params"].get("name") == "starter_load_summary"]
    report["scope"] = "Independent protocol clients using synthetic inputs. No AI host or agent assessment."
    report["traces"] = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(out.glob("*.jsonl"))}
    write(out / "receipt.json", report)


if __name__ == "__main__":
    main()
