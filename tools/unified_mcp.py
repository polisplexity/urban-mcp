"""Single local MCP endpoint for Urban MCP's isolated Docker services (Python 3.11+)."""
import asyncio
from functools import cache
from hashlib import sha256
import json
import math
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
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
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


def schema_index(items):
    """Fingerprint JSON contracts by tool name, preserving array order and JSON scalar types."""
    if not isinstance(items, list):
        raise ValueError("Expected a list of tools")
    result = {}
    for tool in items:
        name = tool.get("name") if isinstance(tool, dict) else None
        if not isinstance(name, str) or not name.strip() or name in result:
            raise ValueError("Invalid or duplicate tool name")
        contract = {k: tool[k] for k in ("inputSchema", "outputSchema", "annotations") if k in tool}
        if "inputSchema" not in contract or not all(isinstance(v, dict) for v in contract.values()):
            raise ValueError("Invalid tool schema or annotations")
        raw = json.dumps(contract, sort_keys=True, separators=(",", ":"), allow_nan=False)
        result[name] = sha256(raw.encode()).hexdigest()
    return result


# Coverage describes the provisioned examples. It is not an admission of a new study area.
# Each example is an entry point, never a template for inventing the user's inputs.
SCOPES = {
    "gateway": ("discovery", "Current connection", "Discovery only. Check readiness separately.", "urban_catalog"),
    "starter": ("example", "Synthetic or supplied interval load", "No grid simulation or forecast.", "starter_load_summary"),
    "projects": ("user_data", "Local project workspace", "Check permissions and analysis readiness.", "list_projects"),
    "municipal": ("reference", "Helsinki inventory and bare GDAL workspace",
                  "Registrations cannot confirm service access.", "municipal_status"),
    "walking": ("reference", "Helsinki and Amsterdam walking studies",
                "Mapped objects and graph paths. Verify access in the field.", "walking_status"),
    "vegetation": ("reference", "Helsinki and Amsterdam land cover and vegetation_ GDAL workspace",
                   "Historical classes. No current canopy survey.", "vegetation_status"),
    "sumo": ("reference", "Bologna and Ingolstadt SUMO traffic", "Historical replay without calibration.", "sumo_status"),
    "swmm": ("reference", "Odense and Utrecht SWMM drainage",
             "Historical replay without calibration. Two workers per backend.", "swmm_status"),
    "local": ("example", "Synthetic walking grid", "Artificial distances only.", "walking_local_preflight"),
    "hello": ("example", "Synthetic SUMO route", "Single demonstration route.", "inspect_sumo_hello_route"),
    "trip": ("example", "Synthetic SUMO trip", "No measured traffic demand.", "check_sumo_hello_inputs"),
    "bim": ("example", "Estonian IFC slabs", "Example geometry only.", "bim_slab_inventory"),
    "land": ("example", "England land use", "April 2022 geography.", "find_land_use_areas"),
    "city": ("example", "Delft building meshes", "Check mesh validity before volume.", "city_model_compare"),
    "lidar": ("example", "Zürich height sample", "2018 sample only.", "lidar_height_summary"),
    "participation": ("example", "Madrid consultations", "Responses may overlap.", "consultation_channels"),
    "queue": ("example", "Hamburg bicycle queues", "Hypothetical counters.", "queue_seed_sweep"),
    "sensor": ("example", "Hamburg bicycle sensors", "One week in December 2026.", "bike_sensor_week"),
    "noise": ("example", "Madrid sound levels", "Respect missing periods.", "noise_month"),
    "load": ("example", "Konstanz electricity and interval profiles", "No demand forecast.", "grid_import_summary"),
    "office": ("example", "Chicago reference office", "Simulated energy only.", "office_energy_profile"),
    "shaking": ("example", "Mexico City shaking exposure", "Historical intensity, no prediction.", "metro_shaking_summary"),
    "temperature": ("example", "REDMET station temperatures", "2024 observations only.", "temperature_stations"),
    "registry": ("research", "Toolkit research index", "Candidates do not imply installed adapters.", "catalog_search"),
    "shapely": ("user_data", "Supplied planar geometry", "Local metric coordinates only.", "geometry_validate"),
}
EXAMPLE_ARGS = {
    "queue": {"date_cet": "2026-12-07"}, "local": {"city": "synthetic-grid"}, "noise": {"month": "2025-10"}, "shaking": {"threshold": 7},
    "temperature": {"month": 5}, "office": {"weekday_percent": 60}, "registry": {"query": "traffic", "limit": 2},
    "shapely": {"crs": "LOCAL_METRIC", "geometry": {"type": "Polygon",
                "coordinates": [[[0, 0], [3, 0], [3, 4], [0, 4], [0, 0]]]}},
}
UNITS = {
    "latitude": "degrees", "longitude": "degrees", "start_utc": "UTC", "date_cet": "CET",
    "hectares": "ha", "distance": "layer CRS units", "tolerance": "layer CRS units",
    "threshold_m3": "m³", "speed_kph": "km/h", "laeq_db": "dB",
    "weekday_percent": "%", "col": "pixels", "row": "pixels", "band": "band index",
    "seconds": "s", "counts_by_interval": "crossings per interval", "readings": "counts per slot",
}
READS = {
    "service_catalog", "raster_info", "raster_stats", "vector_info", "vegetation_class_catalog",
    "get_sumo_info", "sumo_network_info", "query_simulation_state", "run_analysis", "inspect_swmm_case",
    "model_inspect", "model_list_objects", "simulation_task_status", "simulation_observe", "run_summary",
    "output_inspect", "output_query_series", "output_query_snapshot",
}


def input_units(key, name, fields):
    units = {}
    for field in fields:
        if field in UNITS:
            units[field] = UNITS[field]
        for suffix, unit in (("_mm", "mm"), ("_m", "m"), ("_seconds", "s"), ("_minutes", "min")):
            if field.endswith(suffix):
                units[field] = unit
    if "resolution" in fields:
        units["resolution"] = "segments per quadrant" if name == "vector_buffer" else "target CRS units"
    if key == "vegetation" and "threshold" in fields:
        units["threshold"] = "fraction"
    if key == "swmm":
        for field in ("node_generated_inflows", "outfall_stages", "raingage_total_precipitation"):
            if field in fields:
                units[field] = "model-specific units, inspect the model first"
    if "bounds" in fields:
        units["bounds"] = "declared CRS units" if "crs" in fields else "layer CRS units"
    if key == "walking" and "rings" in fields:
        units["rings"] = "WGS84 longitude and latitude in degrees"
    if key == "shaking" and "coordinates" in fields:
        units["coordinates"] = "longitude and latitude in degrees"
    if key in ("municipal", "vegetation") and "geometry" in fields:
        units["geometry"] = "source layer CRS units"
    if key == "projects":
        for k, v in (("boundary", "declared CRS and units"), ("distance_crs", "metric UTM"),
                     ("coordinates", "declared CRS units"), ("window", "pixels")):
            if k in fields:
                units[k] = v
    if "series" in fields:
        units["series"] = "declared by unit"
    if "profile" in fields and key == "starter":
        units["profile"] = "W, kW or MW, interval_minutes in minutes, start_utc in UTC"
    if key == "shaking" and "threshold" in fields:
        units["threshold"] = "MMI"
    if key == "shapely" and "geometry" in fields:
        units["geometry"] = "m"
    if "points" in fields and key == "lidar":
        units["points"] = "east, north and z in cm, class code"
    return units


def effect(key, name, hints):
    if name == "run_cleanup":
        return "may_delete"
    if name.startswith("harvest_") or name == "download_open_data":
        return "network_and_write"
    if hints.get("destructiveHint") is True and hints.get("readOnlyHint") is not True:
        return "may_delete"
    if hints.get("readOnlyHint") is False:
        return "may_write"
    if (hints.get("readOnlyHint") is True or key in ("registry", "shapely") or name in READS
            or name.endswith("_status") or name.startswith("read_")):
        return "read"
    return "may_write"


def module_info(key, available):
    kind, scope, limits, example = SCOPES[key]
    if key in ("starter", "gateway"):
        needs = "Current launcher or gateway."
    elif key == "projects":
        needs = "Writable projects root. Select a project before analysis. Check optional geo and engine support."
    elif key in ("registry", "shapely"):
        needs = "Provisioned Toolkit environment."
    else:
        needs = "Provisioned Docker runtime and module image."
        if key in MAIN:
            needs += " Check case status and required source snapshots before analysis."
    info = dict(kind=kind, coverage=scope, limits=limits, prerequisites=needs,
                availability="listed" if available else "unavailable_in_profile")
    if available and example in available:
        info["example"] = dict(name=example, arguments=EXAMPLE_ARGS.get(key, {}))
    return info


def operation_info(tool, key, original, digest):
    name = tool["name"]
    schema = tool["inputSchema"]
    fields = schema.get("properties", {})
    row = dict(name=name, module=key, backend_name=original, schema_sha256=digest,
               effect=effect(key, original, tool.get("annotations", {})),
               required=schema.get("required", []), input_units=input_units(key, original, fields),
               summary=(tool.get("description") or name)[:350])
    if vegetation_alias("tools", original) and key in ("municipal", "vegetation"):
        row["namespace"] = "GDAL inventory" if key == "municipal" else "GDAL vegetation"
        row["prerequisites"] = "Use this workspace's files and justification prompts."
    if name in ("block_shape_metrics", "walking_passage_summary"):
        row.update(coverage="User-supplied inputs", prerequisites="No city snapshot required.")
    if key == "projects" and "project_id" in fields:
        row["prerequisites"] = "Use an existing ID from list_projects."
        if name != "select_project":
            row["prerequisites"] += " Select that project first."
        if name.startswith("project_"):
            row["prerequisites"] += " Check the bound engine package with check_analysis_readiness."
    return row


def index_tool(modules):
    return {
        "name": "urban_catalog",
        "description": "Find installed operations, coverage, effects, units and prerequisites. Set module for "
                       "instructions. Set query to search, or an empty string to browse. Page with next_offset.",
        "inputSchema": {"type": "object", "properties": {
            "module": {"type": "string", "enum": list(modules)},
            "query": {"type": "string", "maxLength": 120},
            "offset": {"type": "integer", "minimum": 0}}, "additionalProperties": False},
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
            schema_index(record["tools"])
            if (not all(isinstance(record[f], list) for f in FAMILIES.values())
                    or not record["tools"] or not isinstance(record["server"], dict)
                    or not isinstance(record["instructions"], str)):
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

        contracts = schema_index(self.public["tools"])
        self.operations = []
        for tool in self.public["tools"]:
            name = tool["name"]
            owner, original = self.routes["tools"].get(name, ("gateway", "urban_catalog"))
            self.operations.append(operation_info(tool, owner, original, contracts[name]))

    def index(self, args):
        key = args.get("module")
        query = args.get("query", "")
        offset = args.get("offset", 0)
        search = "query" in args or "offset" in args
        if (set(args) - {"module", "query", "offset"}
                or ("module" in args and (not isinstance(key, str) or key not in self.data))
                or not isinstance(query, str) or len(query) > 120 or type(offset) is not int or offset < 0):
            raise ValueError("Check module, query and offset")
        info = {"tool_count": len(self.operations), "guide": self.guide, "modules": {},
                "module_info": {}, "unavailable_modules": [k for k in SCOPES if k != "gateway" and k not in self.data],
                "availability": "Listed in this profile. Verify live dependencies and inputs before use."}
        for k in [key] if key else self.data:
            record = {f: [name for name, (owner, _) in table.items() if owner == k]
                      for f, table in self.routes.items() if key or f == "tools"}
            if key:
                record.update(instructions=self.data[k]["instructions"], server=self.data[k]["server"])
            info["modules"][k] = record
            info["module_info"][k] = module_info(k, record["tools"])
        if search:
            if not key:
                info["module_info"]["gateway"] = module_info("gateway", ["urban_catalog"])
            terms = query.casefold().split()
            info["unavailable_matches"] = {}
            if terms and not key:
                for missing in info["unavailable_modules"]:
                    details = module_info(missing, [])
                    text = (missing + " " + " ".join(details.values())).casefold()
                    if all(term in text for term in terms):
                        info["unavailable_matches"][missing] = details
            matches = []
            for row in self.operations:
                owner = row["module"]
                if key and key != owner:
                    continue
                module = info["module_info"][owner]
                text = " ".join(str(value) for field, value in row.items() if field != "schema_sha256")
                text += " " + " ".join(module[k] for k in ("kind", "coverage", "limits", "prerequisites"))
                if all(term in text.casefold() for term in terms):
                    matches.append(row)
            end = offset + 6
            rows = matches[offset:end]
            info.update(match_count=len(matches), operations=rows,
                        next_offset=end if end < len(matches) else None)
            if not key:
                # Keep search pages small even with every module enabled.
                owners = {row["module"] for row in rows}
                info["module_info"] = {k: v for k, v in info["module_info"].items() if k in owners}
                info["modules"] = {k: {"tools": [r["name"] for r in rows if r["module"] == k]}
                                   for k in self.data if k in owners}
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
                        if key == "swmm" and "session_id" in params.get("arguments", {}):
                            raise ConnectionError("Open a new SWMM session.")
                        await service.start()
                        live = await service.listing("tools/list")
                        try:
                            current = schema_index(live)
                        except ValueError as exc:
                            raise RuntimeError(f"Invalid live contracts for {key}. Check the backend and refresh.") from exc
                        if current != schema_index(self.data[key]["tools"]):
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
            if key == "projects":
                return self.projects.resource(raw)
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
            if family == "prompts":
                return await self.projects.prompt(real, args)
            return await self.projects.request(real, args)
        return await self.forward(key, method, {"name": real, "arguments": args})

    async def close(self):
        if self.projects is not None:
            await self.projects.close()
        await asyncio.gather(*(s.stop() for s in self.services.values()))


async def serve(modules=SERVICES):
    await serve_stdio(load_gateway(modules))


# Only fixed text crosses the client boundary on failure. Provider messages can
# contain arbitrary input, filesystem paths, URLs, credentials or stack traces.
ERROR_KEY = "org.polisplexity/error"
RECOVERY = {
    "invalid_input": ("Invalid request or arguments.",
                      "Check the method, tool name, required fields and units against tools/list."),
    "missing_data": ("Required data is missing or unavailable.",
                     "Check the module status or project readiness and verify the authorized inputs."),
    "unsupported_region": ("The requested city or geometry is outside the supported coverage.",
                           "Check urban_catalog, the study boundary, coordinate order, units and CRS."),
    "restricted": ("The requested operation is restricted.",
                   "Ask the project operator to check source rights and permissions."),
    "project_not_selected": ("This project is not selected on the current connection.",
                             "Use list_projects, then select_project with the intended project ID."),
    "session_disconnected": ("The connection or session is no longer available.",
                             "Reconnect, inspect saved results and open a new session. Discard stale session IDs."),
    "timeout": ("The operation timed out.",
                "Check session status and saved outputs before deciding whether to submit a new request."),
    "contract_changed": ("The live tool contract differs from discovery.",
                         "Check the backend version, review the changes and refresh the selected profile."),
    "backend_error": ("The operation could not be completed.",
                      "Check doctor, engine status, input integrity and existing results before proceeding."),
}
SAFE_DIAGNOSTICS = {
    "All series must have equal length",
    "interval_minutes must be 15 or 60",
    "unit must be W, kW or MW of mean active power",
    "Provide one profile with start_utc, interval_minutes, unit and series.",
    "Features outside the study area. Check extent, axes, units and CRS.",
    "Unknown EPSG CRS. Verify the source or target code.",
    "Likely reversed axes. Verify x/y and reimport. No axes were swapped.",
    "Use a lowercase dataset ID.",
    "Declare coordinates for CSV only.",
    "Values must resolve to whole watts",
    "Supply 2 to 12 series",
    "Use short lowercase series IDs with letters, numbers and underscores",
    "Each series needs at least two intervals and at most seven days",
    "Supply finite, nonnegative mean loads up to 1 GW per site",
    "start_utc must use YYYY-MM-DDTHH:MM:00Z",
    "start_utc must align with the interval and fall within 1900 to 2100",
    "Dataset ID already exists. Choose a new ID.",
    "Choose a dataset_id from list_project_layers or import the missing layer first.",
    "Check module, query and offset",
    "city must be helsinki or amsterdam",
    "Choose odense or utrecht",
    "Unknown city; inspect sumo_status",
    "Unknown city; inspect vegetation_status for configured cases",
}


def failure(code, diagnostic=""):
    message, action = RECOVERY[code]
    info = dict(code=code, message=message, next_action=action, automatic_retry=False)
    if diagnostic in SAFE_DIAGNOSTICS:
        info["diagnostic"] = diagnostic
    return info


def classify(text, default):
    """Use bounded hints from legacy engines only for classification, never for interpolation."""
    text = text[:1024] if isinstance(text, str) else ""
    for diagnostic in SAFE_DIAGNOSTICS:
        if text.endswith(": " + diagnostic):
            text = diagnostic
            break
    hint = text.casefold()
    for code, markers in (
        ("timeout", ("timed out", "timeout")),
        ("session_disconnected", ("disconnected", "session not found", "unknown session", "invalid session",
                                  "session closed", "session expired", "closed session", "session does not exist")),
        ("contract_changed", ("refresh the catalog", "invalid live contracts")),
        ("project_not_selected", ("select this project first",)),
        ("restricted", ("restricted use", "operator restrictions", "check permission", "check source rights",
                        "check project restrictions", "check the project operator", "project restrictions",
                        "check walking permissions", "analysis and output permissions")),
        ("unsupported_region", ("unknown city", "unsupported city", "unsupported region", "city must be",
                                "choose odense or utrecht", "outside the study", "outside source crs",
                                "outside target crs", "unsupported geography", "different study crs")),
        ("missing_data", ("missing layer", "missing data", "no such file", "file not found", "missing input",
                          "does not exist under the model root",
                          "not prepared", "not harvested", "stage an ordinary", "set a study area",
                          "no study area", "no local boundary", "restore the authorized snapshot")),
        ("backend_error", ("replay failed", "could not run the isolated", "reinstall the wheel")),
        ("invalid_input", ("invalid input", "invalid argument", "validation error", "required field",
                           "invalid parameter", "invalid request", "malformed")),
    ):
        if any(marker in hint for marker in markers):
            return failure(code, text)
    return failure(default, text)


def tool_failure(info):
    text = f"[{info['code']}] {info.get('diagnostic', info['message'])} {info['next_action']}"
    return {"isError": True, "content": [{"type": "text", "text": text}], "_meta": {ERROR_KEY: info}}


def protocol_failure(code, info=None):
    info = info or failure("invalid_input")
    return {"code": code, "message": info["message"], "data": info}


def exception_info(exc):
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
        return failure("timeout")
    if isinstance(exc, (ConnectionError, EOFError)):
        return failure("session_disconnected")
    if isinstance(exc, FileNotFoundError):
        return failure("missing_data")
    if isinstance(exc, PermissionError):
        return failure("restricted")
    if isinstance(exc, ValueError) and exc.args:
        return classify(exc.args[0], "invalid_input")
    if isinstance(exc, (ValueError, TypeError, KeyError, RecursionError)):
        return failure("invalid_input")
    if isinstance(exc, RuntimeError) and exc.args:
        return classify(exc.args[0], "backend_error")
    return failure("backend_error")


async def client_request(gateway, method, params):
    """Return one JSON-RPC outcome for stdio or a one-shot client. Never replay a call."""
    try:
        if not isinstance(params, dict):
            return {"error": protocol_failure(-32602)}
        result = await gateway.request(method, params)
        if method != "tools/call":
            return {"result": result}
        structured = result.get("structuredContent")
        if result.get("isError") or (isinstance(structured, dict) and structured.get("success") is False):
            content = result.get("content")
            text = (content[0].get("text") if isinstance(content, list) and content
                    and isinstance(content[0], dict) else "")
            if isinstance(structured, dict) and isinstance(structured.get("error"), str):
                text = structured["error"]
            name = params.get("name")
            owner = gateway.routes["tools"].get(name, (None,))[0]
            default = "invalid_input" if owner in ("starter", "projects") else "backend_error"
            # Some SWMM errors arrive without the original exception text.
            city = params.get("arguments", {}).get("city")
            if owner == "swmm" and isinstance(city, str) and city not in ("odense", "utrecht"):
                default = "unsupported_region"
            result = tool_failure(classify(text, default))
        return {"result": result}
    except RemoteError as exc:
        code = exc.error.get("code")
        if type(code) is not int or not -32768 <= code <= -32000:
            code = -32603
        default = "invalid_input" if code in (-32601, -32602) else "backend_error"
        return {"error": protocol_failure(code, classify(exc.error.get("message"), default))}
    except Exception as exc:
        info = exception_info(exc)
        if method == "tools/call" and isinstance(params.get("name"), str):
            name = params["name"]
            if name == "urban_catalog" or name in gateway.routes["tools"]:
                return {"result": tool_failure(info)}
        return {"error": protocol_failure(-32602 if info["code"] == "invalid_input" else -32603, info)}


def finite_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Invalid JSON number")
    return number


async def serve_stdio(gateway):
    tasks = {}

    def send(ident, **data):
        sys.stdout.buffer.write(encode({"jsonrpc": "2.0", "id": ident, **data}))
        sys.stdout.buffer.flush()

    async def handle(ident, msg):
        reply = await client_request(gateway, msg["method"], msg.get("params", {}))
        try:
            send(ident, **reply)
        except (ValueError, TypeError, RecursionError):
            send(ident, error=protocol_failure(-32603, failure("backend_error")))

    def retire(ident, task):
        if tasks.get(ident) is task:
            tasks.pop(ident)

    try:
        while line := await asyncio.to_thread(sys.stdin.buffer.readline):
            try:
                msg = json.loads(line, parse_constant=finite_number, parse_float=finite_number)
            except (ValueError, RecursionError):
                send(None, error=protocol_failure(-32700))
                continue
            if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
                send(None, error=protocol_failure(-32600))
                continue
            if "id" not in msg:
                params = msg.get("params", {})
                if msg["method"] == "notifications/cancelled" and isinstance(params, dict):
                    cancelled = params.get("requestId")
                    if type(cancelled) in (str, int) and cancelled in tasks:
                        tasks[cancelled].cancel()
                continue
            ident = msg["id"]
            if type(ident) not in (int, str) or ident in tasks:
                send(None, error=protocol_failure(-32600))
                continue
            tasks[ident] = asyncio.create_task(handle(ident, msg))
            # Cancellation may happen before the coroutine reaches its first instruction.
            tasks[ident].add_done_callback(lambda task, key=ident: retire(key, task))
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
        try:
            params = json.load(sys.stdin, parse_constant=finite_number, parse_float=finite_number)
        except (ValueError, RecursionError):
            result = tool_failure(failure("invalid_input"))
        else:
            reply = await client_request(gateway, "tools/call", params)
            result = reply["result"] if "result" in reply else tool_failure(reply["error"]["data"])
        try:
            raw = encode(result)
        except (ValueError, TypeError, RecursionError):
            result = tool_failure(failure("backend_error"))
            raw = encode(result)
        sys.stdout.buffer.write(raw)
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
