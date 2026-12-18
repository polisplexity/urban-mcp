"""Entry point for the installed starter and optional provisioned runtime."""
import argparse
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile

from . import __version__, profiles, settings, walking, unified_mcp as gateway
from .projects import Projects
from . import load_jobs

EXAMPLE = Path(__file__).with_name("example.json")
EXAMPLE_SHA = "64773039ea6f2387a664b14af2d94230b1e41f9c736bbbeef6294422ee7b3ef7"
FIELDS = {
    "start_utc": {"type": "string", "description": "Aligned UTC start as YYYY-MM-DDTHH:MM:00Z."},
    "interval_minutes": {"type": "integer", "enum": [15, 60]},
    "unit": {"type": "string", "enum": ["W", "kW", "MW"]},
    "series": {"type": "object", "minProperties": 2, "maxProperties": 12,
               "propertyNames": {"pattern": "^[a-z][a-z0-9_]{0,23}$"},
               "additionalProperties": {"type": "array", "minItems": 2, "maxItems": 672,
                                        "items": {"type": "number", "minimum": 0}}},
}
TOOL = {
    "name": "starter_load_summary",
    "description": "Calculate joint peak kW and energy kWh. Omit profile for the synthetic example. "
                   "Or supply 2 to 12 anonymous aligned mean power series of equal length, "
                   "at whole-watt precision, up to 7 days and 1 GW per site.",
    "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
        "profile": {"type": "object", "additionalProperties": False,
                    "required": list(FIELDS), "properties": FIELDS}}},
    "annotations": {"readOnlyHint": True, "openWorldHint": False},
}


def calculate(arguments):
    if not arguments:
        raw = EXAMPLE.read_bytes()
        if sha256(raw).hexdigest() != EXAMPLE_SHA:
            raise ValueError("Reinstall the wheel to restore the bundled example.")
        data = json.loads(raw)
        source = "Synthetic school and library example (Polisplexity, MIT)"
    else:
        data = arguments.get("profile")
        if set(arguments) != {"profile"} or not isinstance(data, dict) or set(data) != set(FIELDS):
            raise ValueError("Provide one profile with start_utc, interval_minutes, unit and series.")
        source = "Caller-supplied mean active power. No quality flags supplied."
    start, watts = profiles.operator(**data)
    flags = [set() for _ in range(len(next(iter(watts.values()))))]
    result = profiles.summary(start, data["interval_minutes"], watts, flags, False)
    result.update(source=source, input_unit=data["unit"], synthetic_example=not arguments)
    return result


class Starter(gateway.Gateway):
    guide = ("Use starter_load_summary with no arguments for synthetic data or supply a complete profile. "
             "This is interval arithmetic only. No grid simulation, calibration or forecast.")
    server_version = __version__

    @staticmethod
    def ready():
        result = calculate({})
        return bool(
            result.get("coincident_peak_kw") == 8
            and result.get("energy_kwh") == 6.5
        )

    def __init__(self, projects=None):
        record = dict(tools=[TOOL], resources=[], resourceTemplates=[], prompts=[], instructions=self.guide,
                      server={"name": "urban-mcp", "version": __version__})
        super().__init__({"starter": record}, ("starter",), projects)

    async def forward(self, key, method, params):
        try:
            result = calculate(params["arguments"])
        except (ValueError, OSError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "Cannot read the bundled example."
            return {"isError": True, "content": [{"type": "text", "text": reason}]}
        return {"structuredContent": result, "content": [{"type": "text", "text": json.dumps(result)}]}


_RUN_KEYS = {"run_load_calculation": {"project_id", "profile"},
             "get_run_artifact":      {"project_id", "run_id"},
             "delete_run_artifact":   {"project_id", "run_id"}}


class ScratchProjects(Projects):
    """Allow only disposable project metadata and synthetic load results bound to a single authenticated HTTP session. All state is isolated per session and removed on normal close."""

    _MAX_RUNS = 100
    _MAX_ARTIFACTS = 200

    # ---- catalog --------------------------------------------------------

    _OWNER = "__scratch_internal__"

    def __init__(self, root):
        super().__init__(root)
        self.jobs = load_jobs.LoadJobManager(calculate)

    async def request(self, name, args):
        if name in ("submit_load_job", "load_job_status", "cancel_load_job", "load_job_result"):
            async with self.lock:
                self.selected_directory(args.get("project_id"))
                dispatch = {
                    "submit_load_job": self.jobs.submit,
                    "load_job_status": self.jobs.status,
                    "cancel_load_job": self.jobs.cancel,
                    "load_job_result": self.jobs.result,
                }
                result = await dispatch[name](self._OWNER, args)
            return self.answer(result)
        return await super().request(name, args)

    def catalog(self):
        from .projects import TOOLS as BASE_TOOLS
        allowed = {"list_projects", "select_project", "create_project",
                   "run_load_calculation", "get_run_artifact", "delete_run_artifact"}
        base = [t for t in BASE_TOOLS if t["name"] in allowed]
        new = [t for t in _SCRATCH_TOOLS if t["name"] in allowed]
        seen = {t["name"] for t in base}
        tools = base + [t for t in new if t["name"] not in seen]
        tools += load_jobs.tools(TOOL["inputSchema"]["properties"]["profile"])
        return dict(
            tools=tools,
            resources=[],
            resourceTemplates=[
                {
                    "uriTemplate": "urban://runs/{project_id}/{run_id}",
                    "name": "run_artifact",
                    "mimeType": "application/json",
                    "description": "Load calculation result for a run.",
                }
            ],
            prompts=[],
            instructions="Add --scratch-projects to the HTTP server command to enable a temporary workspace where synthetic project metadata is written to a per-session directory on disk and calculated results are held in session memory, discarded at normal close, with a limit of 100 live artifacts per project and 200 per session.",
            server=dict(name="urban-mcp", version=__version__),
        )

    # ---- per-session artifact store ------------------------------------

    def _store(self):
        if not hasattr(self, "_artifact_store"):
            self._artifact_store: dict = {}
        return self._artifact_store

    # ---- synchronous call override ------------------------------------

    def call(self, name, args):
        if name in _RUN_KEYS:
            required = _RUN_KEYS[name]
            if set(args.keys()) != required:
                raise ValueError("Invalid arguments for tool.")
        if name == "run_load_calculation":
            return self._run_load_calculation(args)
        if name == "get_run_artifact":
            return self._get_run_artifact(args)
        if name == "delete_run_artifact":
            return self._delete_run_artifact(args)
        return super().call(name, args)

    # ---- resource read ------------------------------------------------

    def resource(self, uri):
        import re
        m = re.fullmatch(
            r"urban://runs/([0-9a-f]{32})/([0-9a-f]{32})", uri
        )
        if not m:
            raise ValueError("invalid run URI")
        project_id, run_id = m.group(1), m.group(2)
        self.selected_directory(project_id)
        store = self._store()
        entry = store.get((project_id, run_id))
        if entry is None:
            raise ValueError("run not found")
        text = entry["text"]
        return dict(
            contents=[dict(uri=uri, mimeType="application/json", text=text)]
        )

    # ---- tool implementations ----------------------------------------

    def _run_load_calculation(self, args):
        import json as _json
        project_id = args.get("project_id")
        profile = args.get("profile")
        if not isinstance(project_id, str) or not project_id:
            raise ValueError("project_id required")
        if profile is None:
            raise ValueError("profile required")
        self.selected_directory(project_id)
        store = self._store()
        if len(store) >= self._MAX_ARTIFACTS:
            raise ValueError("artifact limit reached")
        run_count = sum(
            1 for (pid, _) in store if pid == project_id
        )
        if run_count >= self._MAX_RUNS:
            raise ValueError("run limit reached for project")
        result = calculate({"profile": profile})
        payload = {
            "project_id": project_id,
            "energy_kwh": result["energy_kwh"],
            "coincident_peak_kw": result["coincident_peak_kw"],
        }
        text = _json.dumps(payload, separators=(",", ":"))
        import secrets
        run_id = secrets.token_hex(16)
        receipt_hash = sha256(text.encode()).hexdigest()
        uri = f"urban://runs/{project_id}/{run_id}"
        store[(project_id, run_id)] = {"text": text}
        value = {
            "project_id": project_id,
            "run_id": run_id,
            "uri": uri,
            "receipt_hash": receipt_hash,
        }
        return self.answer(value)

    def _get_run_artifact(self, args):
        import json as _json
        project_id = args.get("project_id")
        run_id = args.get("run_id")
        if not isinstance(project_id, str) or not project_id:
            raise ValueError("project_id required")
        if not isinstance(run_id, str) or not run_id:
            raise ValueError("run_id required")
        self.selected_directory(project_id)
        store = self._store()
        entry = store.get((project_id, run_id))
        if entry is None:
            raise ValueError("run not found")
        value = {
            "project_id": project_id,
            "run_id": run_id,
            "artifact": _json.loads(entry["text"]),
        }
        return self.answer(value)

    def _delete_run_artifact(self, args):
        project_id = args.get("project_id")
        run_id = args.get("run_id")
        if not isinstance(project_id, str) or not project_id:
            raise ValueError("project_id required")
        if not isinstance(run_id, str) or not run_id:
            raise ValueError("run_id required")
        self.selected_directory(project_id)
        store = self._store()
        key = (project_id, run_id)
        if key not in store:
            raise ValueError("run not found")
        del store[key]
        value = {"project_id": project_id, "run_id": run_id, "deleted": True}
        return self.answer(value)


_ID_SCHEMA = {"type": "string", "pattern": "^[0-9a-f]{32}$",
              "description": "32-character lowercase hex identifier"}
_RUN_ID_SCHEMA = {"type": "string", "pattern": "^[0-9a-f]{32}$",
                  "description": "Run identifier returned by run_load_calculation"}
_ANNOTATIONS_RO   = {"readOnlyHint": True,  "destructiveHint": False, "openWorldHint": False}
_ANNOTATIONS_MUT  = {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}
_ANNOTATIONS_DEL  = {"readOnlyHint": False, "destructiveHint": True,  "openWorldHint": False}

_SCRATCH_TOOLS = [
    {"name": "run_load_calculation",
     "description": "Submit a load profile and store calculated energy artifacts for the session.",
     "annotations": _ANNOTATIONS_MUT,
     "inputSchema": {
         "type": "object",
         "properties": {
             "project_id": _ID_SCHEMA,
             "profile":    TOOL["inputSchema"]["properties"]["profile"]},
         "required": ["project_id", "profile"],
         "additionalProperties": False}},
    {"name": "get_run_artifact",
     "description": "Retrieve calculated metrics artifact for a completed run.",
     "annotations": _ANNOTATIONS_RO,
     "inputSchema": {
         "type": "object",
         "properties": {
             "project_id": _ID_SCHEMA,
             "run_id":     _RUN_ID_SCHEMA},
         "required": ["project_id", "run_id"],
         "additionalProperties": False}},
    {"name": "delete_run_artifact",
     "description": "Permanently delete a stored run artifact from the session.",
     "annotations": _ANNOTATIONS_DEL,
     "inputSchema": {
         "type": "object",
         "properties": {
             "project_id": _ID_SCHEMA,
             "run_id":     _RUN_ID_SCHEMA},
         "required": ["project_id", "run_id"],
         "additionalProperties": False}},
]


class ScratchStarter(Starter):
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory(prefix="urban-http-")
        super().__init__(ScratchProjects(Path(self.temp.name).resolve()))

    async def close(self):
        try:
            await self.projects.jobs.close()
            await super().close()
        finally:
            self.temp.cleanup()


def starter_doctor(as_json):
    try:
        result = calculate({})
        ok = result["coincident_peak_kw"] == 8 and result["energy_kwh"] == 6.5
    except (OSError, ValueError):
        ok = False
    report = dict(ok=ok, version=__version__, python=sys.version.split()[0],
                  modules={"starter": "available" if ok else "unavailable"},
                  checks=[dict(id="starter.example", ok=ok, action=None if ok else "Reinstall the wheel.")])
    print(json.dumps(report) if as_json else f"Urban MCP {__version__} | starter.example {'OK' if ok else 'FAIL'}")
    return int(not ok)


def main():
    parser = argparse.ArgumentParser(prog="urban-mcp")
    parser.add_argument("--version", action="version", version=f"urban-mcp {__version__}")
    parser.add_argument("--runtime", type=Path, help="Absolute path to a trusted provisioned Urban MCP runtime")
    parser.add_argument("--projects-root", type=Path, help="Existing private directory for local MCP projects")
    parser.add_argument("--project-sumo", action="store_true", help="Enable isolated local SUMO project runs")
    parser.add_argument("--project-swmm", action="store_true", help="Enable isolated local SWMM project runs")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor").add_argument("--json", action="store_true")
    setup = commands.add_parser("setup", help="Print validated stdio settings without changing any client files")
    setup.add_argument("--client", choices=("codex", "json"), required=True)
    setup.add_argument("--dry-run", action="store_true", help="Also report validation on stderr")
    http = commands.add_parser("serve-http", help="Serve the offline starter on IPv4 loopback only")
    http.add_argument("--grants-stdin", action="store_true", required=True,
                      help="Read a disposable local issuer snapshot from a private stdin pipe")
    http.add_argument("--scratch-projects", action="store_true",
                      help="Allow temporary project metadata and calculated run artifacts for isolated scope checks")
    http.add_argument("--bind", default="127.0.0.1", choices=["127.0.0.1"])
    http.add_argument("--port", type=int, default=0, help="Local port, zero selects a free port")
    http.add_argument("--origin", help="Allow one exact http://127.0.0.1:PORT Origin header")
    call = commands.add_parser("call")
    call.add_argument("--output", type=Path, help="Save successful structured content to a new JSON file")
    for command in ("version", "refresh", "serve"):
        commands.add_parser(command)
    args = parser.parse_args()
    if args.command == "version":
        print(f"urban-mcp {__version__}")
        return 0
    selection = os.environ.get("URBAN_MCP_MODULES")
    try:
        if args.command == "serve-http":
            if (selection is not None or args.runtime is not None or args.projects_root is not None
                    or args.project_sumo or args.project_swmm):
                parser.error("Local HTTP rejects operator storage, modules and external runtimes.")
            from .http_auth import Grants, MAX_CONFIG
            from .streamable_http import serve
            if sys.stdin.isatty():
                parser.error("Supply the issuer snapshot through a private pipe.")

            factory = ScratchStarter if args.scratch_projects else Starter

            try:
                grants = Grants(sys.stdin.buffer.read(MAX_CONFIG + 1))
                asyncio.run(serve(factory, grants=grants, bind=args.bind, port=args.port, origin=args.origin))
            except KeyboardInterrupt:
                pass
            except OSError:
                sys.exit("Cannot start local HTTP. Check the loopback port.")
            return 0
        if args.runtime is None and (selection is not None or args.command == "refresh"):
            parser.error("Use --runtime for URBAN_MCP_MODULES or refresh. The starter needs neither.")
        if args.runtime is not None and (not args.runtime.is_absolute() or not (args.runtime / "cases").is_dir()):
            parser.error("--runtime requires an absolute Urban MCP directory containing cases/")
        modules = gateway.profile(selection)
        projects = Projects(args.projects_root) if args.projects_root is not None else None
        if args.project_sumo:
            if projects is None:
                parser.error("--project-sumo requires --projects-root")
            projects.sumo = gateway
        if args.project_swmm:
            if projects is None:
                parser.error("--project-swmm requires --projects-root")
            projects.swmm = gateway
        if args.command == "setup":
            text = settings.render(args.client, sys.argv[0], args.runtime,
                                   modules if selection is not None else None, args.projects_root,
                                   args.project_sumo, args.project_swmm)
            sys.stdout.buffer.write(text.encode("utf-8"))
            if args.dry_run:
                print("Executable and settings verified. No files changed or server launched.", file=sys.stderr)
            return 0
        if args.runtime is None:
            if args.command == "doctor":
                return starter_doctor(args.json)
            server = Starter(projects)
        else:
            gateway.ROOT = args.runtime.resolve()
            gateway.DATA = gateway.ROOT / ".urban-mcp" / "unified"
            gateway.CATALOG = gateway.DATA / "catalog.json"
            if args.command == "doctor":
                return gateway.doctor(args.json, modules)
            if args.command == "refresh":
                return asyncio.run(gateway.refresh(modules))
            if projects is not None and "local" in modules:
                projects.walking = walking.Worker(gateway)
            server = gateway.load_gateway(modules, projects)
            server.server_version = __version__
        if args.command == "serve":
            return asyncio.run(gateway.serve_stdio(server))
        return asyncio.run(gateway.dispatch_once(server, args.output))
    except (KeyError, RuntimeError, ValueError, TypeError, gateway.RemoteError) as exc:
        sys.exit(str(exc))
