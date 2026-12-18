"""Single local MCP endpoint for Urban MCP's isolated Docker services (Python 3.11+)."""
import asyncio
from functools import cache
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from threading import Lock

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".urban-mcp" / "unified"
CATALOG = DATA / "catalog.json"
CONTEXT_ENV = "URBAN_MCP_DOCKER_CONTEXT"
_target_lock = Lock()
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


def _probe(argv):
    """Read fixed local Docker metadata. Never echo daemon output or diagnostic text."""
    try:
        result = subprocess.run(argv, capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.decode("utf-8", errors="replace").strip() if result.returncode == 0 else None


def docker_target():
    """Return a verified context name without selecting a global Docker context."""
    docker = shutil.which("docker")
    if not docker:
        return None, None
    name = os.environ.get(CONTEXT_ENV)
    if name is None:
        name = _probe([docker, "context", "show"])
    if not name or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        return docker, None
    actual = _probe([docker, "context", "inspect", "--format", "{{.Name}}", name])
    return docker, name if actual == name else None


@cache
def _session_target():
    """Pin all Docker services in this launcher process to one target."""
    return docker_target()


def _required_inputs():
    yield "hello", ROOT / ".urban-mcp/cases/sumo-reference-hello/inputs", [
        "hello." + ext for ext in ("edg.xml", "net.xml", "nod.xml", "rou.xml", "settings.xml", "sumocfg")]
    yield "local", ROOT / "cases/two-city-walking/fixtures/synthetic-grid", [
        "case.lock.json", "manifest.json", "recipe.json", "network.graphml", "features.geojson"]
    yield "temperature", DATA, ["24REDMET.zip"]
    yield "municipal", DATA / "municipal", ["active.json", "prepared/quality.json", "prepared/services.json"]
    for city in ("helsinki", "amsterdam"):
        yield "walking." + city, DATA / "walking/inputs" / city, [
            "manifest.json", "network.graphml", "features.geojson"]
        yield "vegetation." + city, DATA / "vegetation", [
            f"inputs/{city}/manifest.json", f"prepared/{city}/quality.json", f"prepared/{city}/landcover.tif"]
    for city in ("bologna", "ingolstadt"):
        yield "sumo." + city, DATA / "sumo", [
            f"inputs/{city}/manifest.json", f"prepared/{city}/quality.json"]
    for city in ("odense", "utrecht"):
        yield "swmm." + city, DATA / "swmm", [
            f"sources/{city}/manifest.json", f"models/{city}/quality.json", f"models/{city}/baseline.inp"]


def profile(value):
    if value is None:
        return SERVICES
    keys = [key.strip() for key in value.split(",")]
    selected = tuple(key for key in SERVICES if key in keys)
    if len(keys) != len(selected):
        raise ValueError("URBAN_MCP_MODULES requires distinct names from " + ", ".join(SERVICES))
    return selected


def catalog_path(modules):
    if modules == SERVICES:
        return CATALOG
    return CATALOG.parent / "profiles" / ("-".join(modules) + ".json")


def load_gateway(modules, projects=None):
    try:
        return Gateway.from_catalog(json.loads(catalog_path(modules).read_bytes()), modules, projects)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise RuntimeError("Run refresh for the selected Urban MCP modules.") from exc


def doctor(json_output=False, modules=SERVICES):
    """Check selected prerequisites without starting a single MCP backend."""
    checks = []
    unavailable = set()
    toolkit_modules = set(modules) & {"registry", "shapely"}
    docker_modules = set(modules) - toolkit_modules
    reference = set(modules) & {"hello", "trip"}

    def record(key, ok, remedy, owners=modules):
        checks.append(dict(id=key, ok=bool(ok), action=None if ok else remedy))
        if not ok:
            unavailable.update(owners)

    record("python", sys.version_info >= (3, 11), "Use Python 3.11 or newer.")
    context = None
    images = set()
    if docker_modules:
        docker, context = docker_target()
        record("docker.cli", docker, "Install Docker with the Compose plugin and check PATH.", docker_modules)
        cmd = [docker, "--context", context]
        record("docker.compose", context and _probe(cmd + ["compose", "version", "--short"]),
               "Install the Docker Compose plugin.", docker_modules)
        inventory = _probe(cmd + ["image", "ls", "--format", "{{.Repository}}:{{.Tag}}"]) if context else None
        record("docker.context", inventory is not None,
               f"Start the engine for {context}." if context else
               f"Check docker context show or set {CONTEXT_ENV} to an existing context.", docker_modules)
        images = set((inventory or "").splitlines())
    for key in MAIN:
        owners = {key} & docker_modules
        if key == "walking" and "local" in modules:
            owners.add("local")
        if key == "sumo":
            owners.update(reference)
        if not owners:
            continue
        module = "urban_mcp_" + ("case" if key == "municipal" else key)
        case = "helsinki-service-inventory" if key == "municipal" else "two-city-" + key
        files = [ROOT / "compose.yaml", ROOT / module / "__main__.py", ROOT / "cases" / case / "recipe.json"]
        if key in modules or "local" in owners:
            if key == "vegetation":
                files.append(ROOT / "urban_mcp_case/__main__.py")
            record("source." + key, all(p.is_file() for p in files),
                   f"Restore the {key} case and adapter sources.", owners - reference)
        tag = "urban-mcp-" + ("inventory" if key == "municipal" else key) + ":dev"
        record("image." + key, tag in images, f"Build {tag} using the {key} case instructions.", owners)
    for key, (folder, service) in CASES.items():
        if key not in modules:
            continue
        compose = ROOT / "cases" / folder / "compose.yaml"
        try:
            project = re.search(r"(?m)^name:\s*([a-z0-9_-]+)\s*$", compose.read_text(encoding="utf-8"))
        except (OSError, UnicodeError):
            project = None
        record("source." + key, project, f"Restore cases/{folder}/compose.yaml.", [key])
        record("image." + key, project and f"{project[1]}-{service}:latest" in images,
               f"Build {service} using cases/{folder}/README.md.", [key])
    if reference:
        hello = ROOT / "cases/sumo-reference-hello"
        record("source.hello", all((hello / name).is_file() for name in ("compose.yaml", "binding.py", "trip.py"))
               and (ROOT / "tools/reference_case.py").is_file(),
               "Restore the SUMO Hello case and reference utility.", reference)
    if "local" in modules:
        record("source.local", (ROOT / "urban_mcp_walking/local_server.py").is_file(),
               "Restore the local walking server.", ["local"])
    if toolkit_modules:
        toolkit = ROOT.parent / "urban-mcp-toolkit"
        venv = toolkit / ".venv"
        source = toolkit / "src/urban_mcp_toolkit"
        record("toolkit.checkout", (source / "server.py").is_file(),
               "Check out urban-mcp-toolkit alongside urban-mcp.", toolkit_modules)
        sites = [venv / "Lib/site-packages", *venv.glob("lib/python*/site-packages")]
        installed = [site for site in sites if all(any(site.glob(pkg + "-*.dist-info"))
                                                   for pkg in ("urban_mcp_toolkit", "mcp"))]
        record("toolkit.environment", toolkit_python().is_file() and installed,
               "Install the editable Toolkit in the sibling .venv.", toolkit_modules)
        if "shapely" in modules:
            record("toolkit.geometry", (source / "adapters/shapely.py").is_file()
                   and any(any(site.glob("shapely-*.dist-info")) for site in installed),
                   "Install the Toolkit geometry extra in the sibling .venv.", ["shapely"])
    for key, folder, names in _required_inputs():
        owners = reference if key == "hello" else {key.split(".")[0]} & docker_modules
        if not owners:
            continue
        try:
            present = all((folder / item).is_file() and (folder / item).stat().st_size for item in names)
        except OSError:
            present = False
        record("inputs." + key, present, f"Prepare the {key} inputs listed in docs/unified-mcp.md.", owners)
    try:
        count = len(load_gateway(modules).public["tools"])
    except RuntimeError:
        count = 0
    record("catalog", count, "Run refresh after resolving the other checks.")
    states = dict.fromkeys(SERVICES, "unconfigured")
    for key in modules:
        states[key] = "unavailable" if key in unavailable else "available"
    ok = all(item["ok"] for item in checks)
    report = dict(ok=ok, context=context, python=sys.version.split()[0], catalog_tools=count,
                  modules=states, checks=checks, scope="Local prerequisites only. No live tool or data integrity verification.")
    if json_output:
        print(json.dumps(report))
    else:
        print(f"Urban MCP | Python {report['python']} | Docker {context or 'unavailable'} | {count} catalog entries")
        for state in ("available", "unavailable", "unconfigured"):
            print(state, ", ".join(k for k, v in states.items() if v == state) or "-")
        for item in checks:
            print("OK  " if item["ok"] else "FAIL", item["id"], item["action"] or "")
        print(report["scope"])
    return 0 if ok else 1


def toolkit_python():
    return ROOT.parent / "urban-mcp-toolkit/.venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def launch(key):
    """Build a fixed command. No request can supply a command, path or Docker flag."""
    if key in ("registry", "shapely"):
        toolkit = ROOT.parent / "urban-mcp-toolkit"
        python = toolkit_python()
        return [str(python), "-I", "-B", "-X", "utf8", "-m", "urban_mcp_toolkit",
                "--root", str(toolkit), "serve", key], os.environ.copy()
    with _target_lock:
        docker, context = _session_target()
    if not docker:
        raise RuntimeError("Docker CLI not found")
    if not context:
        raise RuntimeError(f"Unknown Docker context. Check {CONTEXT_ENV} and restart the gateway.")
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
    return [docker, "--context", context, "compose", "-f", str(compose), *options,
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

    async def start(self, launcher=None):
        args, env = await asyncio.to_thread(launcher or launch, self.key)
        self.proc = await asyncio.create_subprocess_exec(
            *args, cwd=ROOT, env=env, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL if launcher else None,
            limit=64 * 1024 * 1024)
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


async def refresh(modules=SERVICES):
    slots = asyncio.Semaphore(3)

    async def read(key):
        async with slots:
            result = await Service(key).discover()
            print(key, *(len(result[f]) for f in FAMILIES.values()), flush=True)
            return result

    records = await asyncio.gather(*(read(key) for key in modules), return_exceptions=True)
    errors = {k: repr(v) for k, v in zip(modules, records) if isinstance(v, BaseException)}
    if errors:
        raise RuntimeError(errors)
    catalog = dict(zip(modules, records))
    Gateway.from_catalog(catalog, modules)
    payload = encode(catalog)
    path = catalog_path(modules)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    try:
        tmp.write_bytes(payload)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


GUIDE = """Urban MCP. Use urban_catalog to find tools and original instructions by module.
Check the relevant status before harvesting or preparing data. Historical SUMO and SWMM
replays are not calibrated predictions. The walking_local_* tools use synthetic-grid.
Unprefixed GDAL tools use Helsinki inventory. vegetation_* GDAL tools use vegetation files.
Research catalog entries are not installed tools. Preserve sources, dates, rights and limits."""


def index_tool(modules):
    return {
        "name": "urban_catalog",
        "description": "List configured modules and tools. Set module for original instructions and resources.",
        "inputSchema": {"type": "object", "properties": {"module": {"type": "string", "enum": list(modules)}},
                        "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    }


def vegetation_alias(family, name):
    """Inventory owns bare GDAL names even when it is absent."""
    if family == "tools":
        return name == "store_justification" or name.startswith(("raster_", "vector_"))
    if family == "prompts":
        return name.startswith("justify")
    return name.startswith(("catalog:", "query:", "reference:", "metadata:"))


def template_pattern(uri):
    return re.compile("".join("[^?#]+" if s.startswith("{") else re.escape(s)
                              for s in re.split(r"(\{[^{}]+\})", uri)))


class Gateway:
    guide = GUIDE
    server_version = "1.0.0"

    @classmethod
    def from_catalog(cls, data, modules, projects=None):
        for key in modules:
            record = data[key]
            if (not all(isinstance(record[f], list) for f in FAMILIES.values())
                    or not record["tools"] or not isinstance(record["server"], dict)
                    or not isinstance(record["instructions"], str)
                    or any(not isinstance(t["inputSchema"], dict) for t in record["tools"])):
                raise ValueError(f"Invalid discovery for {key}")
        return cls(data, modules, projects)

    def __init__(self, data, modules=SERVICES, projects=None):
        if set(data) != set(modules):
            raise ValueError("Catalog does not match selected modules")
        self.services = {k: Service(k) for k in modules}
        self.projects = projects
        if projects is not None:
            modules = (*modules, "projects")
            data = {**data, "projects": projects.catalog()}
            self.guide += " " + data["projects"]["instructions"]
        self.data = data
        self.slots = asyncio.Semaphore(4)
        self.routes = {f: {} for f in FAMILIES.values()}
        self.public = {f: [] for f in FAMILIES.values()}
        self.templates = []
        self.public["tools"].append(index_tool(modules))
        for key in modules:
            for family, field in (("tools", "name"), ("prompts", "name"),
                                  ("resources", "uri"), ("resourceTemplates", "uriTemplate")):
                for item in data[key][family]:
                    original = name = item[field]
                    if not isinstance(name, str) or not name.strip():
                        raise ValueError(f"Invalid {family} identity for {key}")
                    if key == "vegetation" and vegetation_alias(family, name):
                        name = key + ("_" if field == "name" else "-") + name
                        item = {**item, field: name, "description": f"[{key} workspace] " +
                                (item.get("description") or original)}
                    if name in self.routes[family] or name == "urban_catalog":
                        raise ValueError(f"Ambiguous {name}")
                    self.routes[family][name] = (key, original)
                    self.public[family].append(item)
                    if family == "resourceTemplates":
                        self.templates.append((template_pattern(name), key, len(name) - len(original)))

    def index(self, args):
        key = args.get("module")
        if args and (set(args) != {"module"} or key not in self.data):
            raise ValueError("Unknown module")
        info = {"tool_count": len(self.public["tools"]), "guide": self.guide, "modules": {}}
        for k in [key] if key else self.data:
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
                    "serverInfo": {"name": "urban-mcp", "version": self.server_version},
                    "capabilities": {"tools": {}, "resources": {}, "prompts": {}}, "instructions": self.guide}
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
        if family == "tools" and name == "urban_catalog":
            return self.index(args)
        key, real = self.routes[family][name]
        if key == "projects":
            return await self.projects.request(real, args)
        return await self.forward(key, method, {"name": real, "arguments": args})

    async def close(self):
        if self.projects is not None:
            await self.projects.close()
        await asyncio.gather(*(s.stop() for s in self.services.values()))


async def serve(modules=SERVICES):
    await serve_stdio(load_gateway(modules))


async def serve_stdio(gateway):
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


async def call_once(modules=SERVICES):
    return await dispatch_once(load_gateway(modules))


async def dispatch_once(gateway, output=None):
    """Dispatch one complete tools/call parameter object from stdin."""
    try:
        if output is not None:
            if output.exists() or output.is_symlink():
                raise ValueError("Choose a new export filename. Existing files are never replaced.")
            if not output.parent.is_dir():
                raise ValueError("Choose an existing directory for the export.")
        result = await gateway.request("tools/call", json.load(sys.stdin))
        sys.stdout.buffer.write(encode(result))
        if result.get("isError"):
            return 1
        if output is not None:
            if not isinstance(result.get("structuredContent"), dict):
                raise ValueError("The call completed without a structured result to export.")
            data = encode(result["structuredContent"])
            try:
                with output.open("xb") as stream:
                    stream.write(data)
            except OSError as exc:
                raise RuntimeError("The call completed but the export failed. Check stdout before retrying.") from exc
        return 0
    finally:
        await gateway.close()


if __name__ == "__main__":
    try:
        selected = profile(os.environ.get("URBAN_MCP_MODULES"))
        if sys.argv[1:] in (["doctor"], ["doctor", "--json"]):
            sys.exit(doctor("--json" in sys.argv, selected))
        actions = {"serve": serve, "refresh": refresh, "call": call_once}
        if len(sys.argv) != 2 or sys.argv[1] not in actions:
            sys.exit("Usage: unified_mcp.py serve|refresh|call|doctor [--json]")
        sys.exit(asyncio.run(actions[sys.argv[1]](selected)))
    except (RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
