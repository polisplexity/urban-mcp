"""Operator-scoped project storage with connection-local selection."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from . import __version__, datasets, discovery, downloads, readiness, study_area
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

    def catalog(self):
        tools = list(TOOLS)
        if study_area.available():
            tools.append(study_area.TOOL)
        tools.extend(readiness.available_tools())
        return dict(tools=tools, resources=[], resourceTemplates=[], prompts=[], instructions=GUIDE,
                    server={"name": "urban-mcp", "version": __version__})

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
            raise ValueError("Select this project first.")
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
                value = readiness.report(path, args)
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
        value["selected_project_id"] = self.selected
        return {"structuredContent": value, "content": [{"type": "text", "text": json.dumps(value)}]}
