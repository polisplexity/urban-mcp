"""Single local MCP endpoint for Urban MCP's isolated Docker services (Python 3.11+)."""
import asyncio
import json
import os
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".urban-mcp" / "unified"
CATALOG = DATA / "catalog.json"
VERSION = "2025-11-25"
FAMILIES = {"tools/list": "tools", "resources/list": "resources",
            "resources/templates/list": "resourceTemplates", "prompts/list": "prompts"}
CASES = {
    "bim": ("bim-footprints", "bim"), "land": ("england-land-use", "stock"),
    "city": ("city-models", "models"), "lidar": ("lidar-heights", "lidar"),
    "participation": ("participation", "surveys"), "queue": ("queue-choice", "queues"),
    "sensor": ("sensor-coverage", "sensor"), "noise": ("environmental-noise", "noise"),
    "load": ("electric-load", "loads"), "office": ("building-energy", "office"),
    "shaking": ("shaking-exposure", "exposure"), "temperature": ("urban-temperature", "stations"),
}
MAIN = ("municipal", "walking", "vegetation", "sumo", "swmm")
SERVICES = (*MAIN, "local", "hello", "trip", *CASES, "registry", "shapely")


def launch(key):
    """Build a fixed command. No request can supply a command, path or Docker flag."""
    if key in ("registry", "shapely"):
        toolkit = ROOT.parent / "urban-mcp-toolkit"
        python = toolkit / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        return [str(python), "-I", "-B", "-X", "utf8", "-m", "urban_mcp_toolkit",
                "--root", str(toolkit), "serve", key], os.environ.copy()
    docker = shutil.which("docker")
    if not docker:
        raise RuntimeError("Docker Desktop CLI not found")
    env = os.environ.copy()
    compose = ROOT / "compose.yaml"
    options, mounts = [], []
    if key in CASES:
        folder, name = CASES[key]
        compose = ROOT / "cases" / folder / "compose.yaml"
        command = [name, "serve"]
        if key == "temperature":
            mounts.extend(["-v", f"{DATA / '24REDMET.zip'}:/data/24REDMET.zip:ro"])
    elif key in ("hello", "trip"):
        compose = ROOT / "cases/sumo-reference-hello/compose.yaml"
        command = [key]
    else:
        profile = "walking" if key == "local" else key
        options = ["--profile", profile]
        part = "" if profile == "municipal" else profile.upper() + "_"
        env[f"URBAN_MCP_{part}WORKDIR"] = str(DATA / key)
        command = [profile + "-mcp"]
        module = "urban_mcp_" + ("case" if profile == "municipal" else profile)
        for path in ([module, "urban_mcp_case"] if profile == "vegetation" else [module]):
            mounts.extend(["-v", f"{ROOT / path}:/opt/urban-mcp/{path}:ro"])
        case = "helsinki-service-inventory" if profile == "municipal" else "two-city-" + profile
        for path in (ROOT / "cases" / case).glob("*.json"):
            mounts.extend(["-v", f"{path}:/opt/urban-mcp/cases/{case}/{path.name}:ro"])
        if key == "local":
            command = ["walking", "serve-study"]
            package = ROOT / "cases/two-city-walking/fixtures/synthetic-grid"
            mounts.extend(["-v", f"{package}:/data/local-case:ro"])
    return [docker, "--context", "desktop-linux", "compose", "-f", str(compose), *options,
            "run", "--rm", "-T", "--no-deps", "--pull", "never", *mounts, *command], env


def encode(obj):
    return (json.dumps(obj, allow_nan=False, separators=(",", ":")) + "\n").encode()


class RemoteError(Exception):
    def __init__(self, error):
        self.error = error
        super().__init__(error.get("message", "MCP error"))


class Service:
    def __init__(self, key):
        self.key = key
        self.lock = asyncio.Lock()
        self.proc = None
        self.serial = 0

    async def rpc(self, method, params):
        self.serial += 1
        msg = dict(jsonrpc="2.0", method=method, params=params)
        if not method.startswith("notifications/"):
            msg["id"] = self.serial
        self.proc.stdin.write(encode(msg))
        await self.proc.stdin.drain()
        if "id" not in msg:
            return
        while line := await self.proc.stdout.readline():
            response = json.loads(line)
            if "id" not in response:
                continue
            if response["id"] != self.serial:
                raise RuntimeError("Unexpected MCP response")
            if "error" in response:
                raise RemoteError(response["error"])
            return response["result"]
        raise RuntimeError(f"{self.key} disconnected. Check Docker, inputs and the local image.")

    async def start(self):
        args, env = launch(self.key)
        self.proc = await asyncio.create_subprocess_exec(
            *args, cwd=ROOT, env=env, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=None, limit=64 * 1024 * 1024)
        info = await self.rpc("initialize", dict(protocolVersion=VERSION, capabilities={},
                                                clientInfo=dict(name="urban-mcp", version="1.0")))
        await self.rpc("notifications/initialized", {})
        return info

    async def listing(self, method):
        result, params = [], {}
        while True:
            page = await self.rpc(method, params)
            result.extend(page[FAMILIES[method]])
            if not page.get("nextCursor"):
                return result
            params["cursor"] = page["nextCursor"]

    async def stop(self):
        if self.proc is None:
            return
        proc, self.proc = self.proc, None
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), 12)
        except TimeoutError:
            proc.kill()
            await proc.wait()

    async def discover(self):
        try:
            async with asyncio.timeout(120):
                info = await self.start()
                catalog = {"instructions": info.get("instructions", ""), "server": info["serverInfo"]}
                for method, family in FAMILIES.items():
                    catalog[family] = (await self.listing(method)
                                       if method.split("/")[0] in info["capabilities"] else [])
                return catalog
        finally:
            await self.stop()


async def refresh():
    slots = asyncio.Semaphore(3)

    async def read(key):
        async with slots:
            result = await Service(key).discover()
            print(key, *(len(result[f]) for f in FAMILIES.values()), flush=True)
            return result

    records = await asyncio.gather(*(read(key) for key in SERVICES), return_exceptions=True)
    errors = {k: repr(v) for k, v in zip(SERVICES, records) if isinstance(v, BaseException)}
    if errors:
        raise RuntimeError(errors)
    catalog = dict(zip(SERVICES, records))
    Gateway(catalog)  # Reject ambiguous names before replacing the working catalog.
    tmp = CATALOG.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(encode(catalog))
    tmp.replace(CATALOG)


GUIDE = """Urban MCP. Use urban_catalog to find tools and original instructions by module.
Check the relevant status before harvesting or preparing data. Historical SUMO and SWMM
replays are not calibrated predictions. The local walking package is synthetic-grid.
Unprefixed GDAL tools use Helsinki inventory. vegetation_* GDAL tools use vegetation files.
Research catalog entries are not installed tools. Preserve sources, dates, rights and limits."""
INDEX = {
    "name": "urban_catalog",
    "description": "List all Urban MCP modules and tools. Set module for original instructions and resources.",
    "inputSchema": {"type": "object", "properties": {"module": {"type": "string", "enum": list(SERVICES)}},
                    "additionalProperties": False},
    "annotations": {"readOnlyHint": True, "openWorldHint": False},
}


def template_pattern(uri):
    return re.compile("".join("[^?#]+" if s.startswith("{") else re.escape(s)
                              for s in re.split(r"(\{[^{}]+\})", uri)))


class Gateway:
    def __init__(self, data):
        if set(data) != set(SERVICES):
            raise RuntimeError("Refresh the Urban MCP catalog")
        self.data = data
        self.services = {k: Service(k) for k in SERVICES}
        self.slots = asyncio.Semaphore(4)
        self.routes = {f: {} for f in FAMILIES.values()}
        self.public = {f: [] for f in FAMILIES.values()}
        self.templates = []
        self.public["tools"].append(INDEX)
        for key in SERVICES:
            for family, field in (("tools", "name"), ("prompts", "name"),
                                  ("resources", "uri"), ("resourceTemplates", "uriTemplate")):
                for item in data[key][family]:
                    original = name = item[field]
                    if name in self.routes[family]:
                        name = key + ("_" if field == "name" else "-") + name
                        item = {**item, field: name, "description": f"[{key} workspace] " +
                                (item.get("description") or original)}
                    if name in self.routes[family] or name == INDEX["name"]:
                        raise ValueError(f"Ambiguous {name}")
                    self.routes[family][name] = (key, original)
                    self.public[family].append(item)
                    if family == "resourceTemplates":
                        self.templates.append((template_pattern(name), key, len(name) - len(original)))

    def index(self, args):
        key = args.get("module")
        if args and (set(args) != {"module"} or key not in SERVICES):
            raise ValueError("Unknown module")
        info = {"tool_count": len(self.public["tools"]), "guide": GUIDE, "modules": {}}
        for k in [key] if key else SERVICES:
            record = {f: [name for name, (owner, _) in table.items() if owner == k]
                      for f, table in self.routes.items() if key or f == "tools"}
            if key:
                record.update(instructions=self.data[k]["instructions"], server=self.data[k]["server"])
            info["modules"][k] = record
        return {"content": [{"type": "text", "text": json.dumps(info)}], "structuredContent": info}

    def resource(self, uri):
        if uri in self.routes["resources"]:
            return self.routes["resources"][uri]
        for pattern, key, offset in self.templates:
            if pattern.fullmatch(uri):
                return key, uri[offset:]
        raise ValueError("Unknown Urban MCP resource")

    async def forward(self, key, method, params):
        service = self.services[key]
        async with service.lock, self.slots:
            try:
                async with asyncio.timeout(540):
                    if service.proc is None or service.proc.returncode is not None:
                        await service.stop()
                        await service.start()
                        live = await service.listing("tools/list")
                        def schema(items):
                            return {t["name"]: t["inputSchema"] for t in items}
                        if schema(live) != schema(self.data[key]["tools"]):
                            raise RuntimeError(f"Refresh the catalog for {key}")
                    return await service.rpc(method, params)
            except RemoteError:
                raise
            except BaseException:
                await service.stop()
                raise
            finally:
                if key not in MAIN:
                    await service.stop()

    async def request(self, method, params):
        if method == "initialize":
            version = params.get("protocolVersion")
            return {"protocolVersion": version if version in (VERSION, "2025-06-18", "2025-03-26",
                                                             "2024-11-05") else VERSION,
                    "serverInfo": {"name": "urban-mcp", "version": "1.0.0"},
                    "capabilities": {"tools": {}, "resources": {}, "prompts": {}}, "instructions": GUIDE}
        if method == "ping":
            return {}
        if method in FAMILIES:
            family = FAMILIES[method]
            return {family: self.public[family]}
        if method == "resources/read":
            uri = params["uri"]
            key, raw = self.resource(uri)
            result = await self.forward(key, method, {"uri": raw})
            if raw != uri:
                for item in result["contents"]:
                    if item["uri"] == raw:
                        item["uri"] = uri
            return result
        if method not in ("tools/call", "prompts/get"):
            raise RemoteError({"code": -32601, "message": "Method not found"})
        family = method.split("/")[0]
        name, args = params["name"], params.get("arguments", {})
        if not isinstance(name, str) or not isinstance(args, dict):
            raise ValueError("Invalid MCP arguments")
        if family == "tools" and name == INDEX["name"]:
            return self.index(args)
        key, real = self.routes[family][name]
        return await self.forward(key, method, {"name": real, "arguments": args})

    async def close(self):
        await asyncio.gather(*(s.stop() for s in self.services.values()))


async def serve():
    gateway = Gateway(json.loads(CATALOG.read_bytes()))
    tasks = {}

    def send(ident, **data):
        sys.stdout.buffer.write(encode({"jsonrpc": "2.0", "id": ident, **data}))
        sys.stdout.buffer.flush()

    async def handle(ident, msg):
        try:
            result = await gateway.request(msg["method"], msg.get("params") or {})
            send(ident, result=result)
        except RemoteError as exc:
            send(ident, error=exc.error)
        except (KeyError, TypeError, ValueError) as exc:
            send(ident, error={"code": -32602, "message": f"Invalid parameters: {exc}"})
        except Exception as exc:
            send(ident, error={"code": -32603, "message": f"Urban MCP: {type(exc).__name__} {exc}"})
        finally:
            tasks.pop(ident, None)

    try:
        while line := await asyncio.to_thread(sys.stdin.buffer.readline):
            try:
                msg = json.loads(line)
            except ValueError:
                send(None, error={"code": -32700, "message": "Invalid JSON"})
                continue
            if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
                send(None, error={"code": -32600, "message": "Invalid request"})
                continue
            if not isinstance(msg.get("params", {}), dict):
                if "id" in msg:
                    send(msg["id"], error={"code": -32602, "message": "Expected object parameters"})
                continue
            if "id" not in msg:
                if msg["method"] == "notifications/cancelled":
                    cancelled = (msg.get("params") or {}).get("requestId")
                    if isinstance(cancelled, (str, int)) and cancelled in tasks:
                        tasks[cancelled].cancel()
                continue
            ident = msg["id"]
            if not isinstance(ident, (int, str)) or ident in tasks:
                send(None, error={"code": -32600, "message": "Invalid request ID"})
                continue
            tasks[ident] = asyncio.create_task(handle(ident, msg))
    finally:
        pending = list(tasks.values())
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        await gateway.close()


async def call_once():
    """Dispatch one complete tools/call parameter object from stdin."""
    gateway = Gateway(json.loads(CATALOG.read_bytes()))
    try:
        result = await gateway.request("tools/call", json.load(sys.stdin))
        sys.stdout.buffer.write(encode(result))
        return int(bool(result.get("isError")))
    finally:
        await gateway.close()


if __name__ == "__main__":
    actions = {"serve": serve, "refresh": refresh, "call": call_once}
    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        sys.exit("Usage: unified_mcp.py serve|refresh|call")
    sys.exit(asyncio.run(actions[sys.argv[1]]()))
