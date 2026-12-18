"""Operator-scoped project storage with connection-local selection."""
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from . import (__version__, datasets, discovery, downloads, gis_workflow, project_sumo, project_swmm,
               readiness, study_area, walking)
from .storage import directory, read_record
from .metadata import ID_PATTERN, valid_id, validate_metadata

FOLDERS = ("inputs", "prepared", "outputs")
GUIDE = ("Use list_projects and select_project with an exact project_id. Creation never switches "
         "projects. Selection lasts for this connection. Existing case tools keep their own workspaces.")


def tool(name, description, properties, read_only):
    return dict(name=name, description=description,
                inputSchema=dict(type="object", properties=properties, required=list(properties),
                                 additionalProperties=False),
                annotations=dict(readOnlyHint=read_only, destructiveHint=False, openWorldHint=False))


TOOLS = [
    readiness.TOOL,
    discovery.TOOL,
    downloads.TOOL,
    tool("create_project", "Create a project with a display name and a new ID. Selection remains unchanged.",
         {"name": {"type": "string", "minLength": 1, "maxLength": 80}}, False),
    tool("list_projects", "List project metadata and the current connection's selected ID.",
         {}, True),
    tool("select_project", "Reopen an existing project by ID for this connection only.",
         {"project_id": {"type": "string", "pattern": "^" + ID_PATTERN + "$"}}, False),
]


class Projects:
    def __init__(self, root):
        try:
            if not root.is_absolute() or not os.access(root, os.R_OK | os.W_OK | os.X_OK):
                raise ValueError
            self.root = directory(root).resolve(strict=True)
        except (ValueError, OSError, RuntimeError):
            raise ValueError("Use an existing, writable absolute project root without links.") from None
        self.selected = None
        self.walking = None
        self.sumo = None
        self.swmm = None
        self.lock = asyncio.Lock()

    def catalog(self):
        tools = list(TOOLS)
        if study_area.available():
            tools.append(study_area.TOOL)
        tools.extend(readiness.available_tools())
        guide = GUIDE
        if self.swmm is not None:
            tools.append(project_swmm.TOOL)
            guide += (" Check swmm_scenario before project_swmm_scenario. Inspect rainfall and continuity. "
                      "Keep historical drainage cases separate. No flood forecasts.")
        if self.sumo is not None:
            tools.append(project_sumo.TOOL)
            guide += (" Check sumo_scenario before project_sumo_scenario. Computational replay only. "
                      "Never substitute a historical traffic model.")
        if self.walking is not None:
            tools.extend(walking.TOOLS)
            guide += (" Use project_walking_* for selected projects. The walking_local_* tools keep "
                      "their separate synthetic example.")
        resources, prompts = [], []
        if any(t["name"] == "export_results" for t in tools):
            resources, prompts = gis_workflow.RESOURCES, [gis_workflow.PROMPT]
            guide += " Request project_gis_export for English or Spanish guidance on user layers and GIS exports."
        return dict(tools=tools, resources=resources, resourceTemplates=[], prompts=prompts, instructions=guide,
                    server={"name": "urban-mcp", "version": __version__})

    def resource(self, uri):
        return gis_workflow.resource(uri)

    async def prompt(self, name, args):
        async with self.lock:
            return gis_workflow.prompt(self, name, args)

    def create(self, name):
        project_id = uuid4().hex
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        record = validate_metadata(dict(schema_version=1, project_id=project_id,
                                        name=name, created_utc=stamp), project_id)
        # Publish a complete, nonempty directory in one rename on the same filesystem.
        root = directory(self.root)
        with tempfile.TemporaryDirectory(dir=root, prefix=".creating-") as temp:
            staged = Path(temp) / project_id
            staged.mkdir(mode=0o700)
            for folder in FOLDERS:
                (staged / folder).mkdir(mode=0o700)
            (staged / "project.json").write_bytes(json.dumps(record, ensure_ascii=False).encode("utf-8"))
            target = root / project_id
            if os.path.lexists(target):
                raise ValueError("Project ID already exists.")
            staged.rename(target)
        return record

    def _open(self, project_id):
        if not valid_id(project_id):
            raise ValueError("Invalid project ID.")
        path = directory(directory(self.root) / project_id)
        for folder in FOLDERS:
            directory(path / folder)
        record = read_record(path / "project.json", 4096)
        return path, validate_metadata(record, project_id)

    def selected_directory(self, project_id):
        """Require the caller's explicit ID to match before any project data access."""
        if not valid_id(project_id) or project_id != self.selected:
            raise datasets.DatasetError("Select this project first.")
        return self._open(project_id)[0]

    def listing(self):
        records = []
        unavailable = 0
        for entry in sorted(directory(self.root).iterdir()):
            if valid_id(entry.name):
                try:
                    records.append(self._open(entry.name)[1])
                except (OSError, ValueError, RecursionError):
                    unavailable += 1
        return dict(projects=records, unavailable_count=unavailable)

    async def close(self):
        if self.walking is not None:
            await self.walking.close()

    async def model_request(self, name, args, key, model, gateway):
        path = self.selected_directory(args.get("project_id"))
        if name == "check_analysis_readiness":
            value = readiness.report(path, args, sumo_enabled=self.sumo is not None, swmm_enabled=self.swmm is not None)
            entry = value["operations"][model.OPERATION]
            if not entry["blockers"]:
                try:
                    report = await asyncio.to_thread(model.replay, path, gateway)
                except datasets.DatasetError as exc:
                    entry.update(status="blocked", blockers=[readiness.blocker(
                        "native_preflight", f"{key.upper()} package or runtime.", str(exc))])
                else:
                    request = dict(project_id=path.name, package_sha256=report["package_sha256"])
                    entry.update(status="ready", ready=True, preflight=report,
                                 next_call=dict(name=model.NAME, arguments=request))
            return self.answer(value)
        rules = readiness.restrictions(path)
        if gateway is None or any(readiness.denied(rules, key, action)
                                  for action in (model.OPERATION, "export_results")):
            raise datasets.DatasetError(f"Check {key.upper()} analysis and output permissions. " + model.RUNTIME)
        return self.answer(await asyncio.to_thread(model.replay, path, gateway, args))

    async def request(self, name, args):
        # Serialize selection and package lifecycle across concurrent stdio requests.
        async with self.lock:
            if name in ("select_project", "set_study_area"):
                await self.close()
            check = name == "check_analysis_readiness" and args.get("operation") == "walking"
            try:
                for key, model, gateway in (("sumo", project_sumo, self.sumo), ("swmm", project_swmm, self.swmm)):
                    preflight = name == "check_analysis_readiness" and args.get("operation") == model.OPERATION
                    if name == model.NAME or preflight:
                        return await self.model_request(name, args, key, model, gateway)
                if name not in walking.SCHEMAS and not check:
                    return self.call(name, args)
                path = self.selected_directory(args.get("project_id"))
                if check:
                    value = readiness.report(path, args, walking_enabled=self.walking is not None,
                                         sumo_enabled=self.sumo is not None, swmm_enabled=self.swmm is not None)
                    entry = value["operations"]["walking"]
                    if entry["blockers"]:
                        return self.answer(value)
                rules = readiness.restrictions(path)
                if self.walking is None or readiness.denied(rules, "walking", "walking"):
                    raise datasets.DatasetError("Check walking permissions. " + walking.RUNTIME)
                if check:
                    try:
                        result = await self.walking.invoke(path, "project_walking_preflight", {"project_id": path.name})
                    except (study_area.StudyError, datasets.DatasetError) as exc:
                        entry.update(status="blocked", blockers=[readiness.blocker(
                            "walking_preflight", "Walking package or runtime.", str(exc))])
                        return self.answer(value)
                    entry.update(ready=result["input_checks_passed"], preflight=result,
                                 status="ready" if result["input_checks_passed"] else "blocked",
                                 blockers=[dict(b, unmet="Walking package.") for b in result["blockers"]])
                else:
                    value = await self.walking.invoke(path, name, args)
                return self.answer(value)
            except (study_area.StudyError, datasets.DatasetError) as exc:
                return dict(isError=True, content=[dict(type="text", text=str(exc))])
            except (ValueError, OSError, RecursionError):
                return dict(isError=True, content=[dict(type="text", text="Check project selection and storage.")])

    def call(self, name, args):
        try:
            if name == "create_project" and set(args) == {"name"}:
                value = {"project": self.create(args["name"])}
            elif name == "list_projects" and not args:
                value = self.listing()
            elif name == "select_project" and set(args) == {"project_id"}:
                path, record = self._open(args["project_id"])
                value = {"project": record}
                current = study_area.current(path)
                if current is not None:
                    value["study_area"] = current
                self.selected = record["project_id"]
            elif name == "set_study_area" and study_area.available():
                path = self.selected_directory(args.get("project_id"))
                value = {"study_area": study_area.save(path, args)}
            elif name == "discover_data_sources":
                path = self.selected_directory(args.get("project_id"))
                value = discovery.discover(path, args)
            elif name == "download_open_data":
                path = self.selected_directory(args.get("project_id"))
                value = downloads.download(path, args)
            elif name == "check_analysis_readiness":
                path = self.selected_directory(args.get("project_id"))
                value = readiness.report(path, args, walking_enabled=self.walking is not None,
                                         sumo_enabled=self.sumo is not None, swmm_enabled=self.swmm is not None)
            elif name in readiness.OPERATIONS:
                path = self.selected_directory(args.get("project_id"))
                value = readiness.execute(path, name, args)
            elif name in ("import_dataset", "list_project_layers", "import_raster"):
                path = self.selected_directory(args.get("project_id"))
                value = readiness.dataset_call(path, name, args)
            else:
                raise ValueError("Unexpected project arguments.")
        except (study_area.StudyError, datasets.DatasetError) as exc:
            return {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
        except (ValueError, OSError, RecursionError):
            message = ("Check the display name and project storage." if name == "create_project"
                       else "Check the project ID, arguments and project storage.")
            return {"isError": True, "content": [{"type": "text", "text": message}]}
        return self.answer(value)

    def answer(self, value):
        value["selected_project_id"] = self.selected
        return {"structuredContent": value, "content": [{"type": "text", "text": json.dumps(value)}]}
