"""Project-scoped prerequisites and non-publishing checks for actual local operations."""
from functools import partial
import re

from . import coordinates, datasets, exports, land_cover, project_sumo, rasters, services, study_area, walking
from .layers import DatasetError, UseRestriction, require
from .storage import directory, read_record

OPERATIONS = {t["name"]: t for t in [*coordinates.TOOLS, *rasters.TOOLS, *exports.TOOLS, *services.TOOLS, land_cover.TOOL]
              if t["name"] != "import_raster"}
# These are requirements for future project bindings, never routes into reference workspaces.
UNBOUND = {
    "swmm_scenario": ("a SWMM model, rainfall series, units and simulation interval", 107),
}
NAMES = [*OPERATIONS, "walking", project_sumo.OPERATION, *UNBOUND]
TOOL = dict(
    name="check_analysis_readiness",
    description="Check only the selected project. Omit operation for an overview. For a local preflight, "
                "supply operation and its exact arguments excluding project_id. No result is saved. "
                "Request sumo_scenario without arguments for both temporary native runs when enabled. "
                "Page available layers with offset. Never infer use rights or substitute a historical case.",
    annotations=dict(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
    inputSchema=dict(type="object", required=["project_id"], additionalProperties=False,
                     properties=dict(project_id=datasets.PROJECT, operation=dict(type="string", enum=NAMES),
                                     arguments=dict(type="object"), offset=dict(type="integer", minimum=0))),
)
RUNTIME = "Install the launcher geo extra in this environment and reconnect."
POLICY = "Ask the project operator to check inputs/use-restrictions.json and the source terms."
DATA = "Check the saved layer and its hashes. Restore the authorized snapshot or import a new dataset ID."
READ_ERRORS = (OSError, ValueError, TypeError, LookupError, RecursionError)


def runtime():
    vector = study_area.available() and datasets.available()
    return dict(vector=vector, raster=vector and rasters.available())


def available_tools():
    installed = runtime()
    tools = datasets.TOOLS + coordinates.TOOLS + exports.TOOLS + services.TOOLS if installed["vector"] else []
    return tools + rasters.TOOLS + [land_cover.TOOL] if installed["raster"] else tools


def dataset_call(path, name, args):
    require(name in {tool["name"] for tool in available_tools()}, RUNTIME)
    handler = rasters.call if name == "import_raster" else datasets.call
    return datasets.guarded(handler, path, name, args)


def restrictions(path):
    """Only the operator can declare denials. Free-text license labels are not permissions."""
    try:
        file = directory(path / "inputs") / "use-restrictions.json"
        try:
            file.lstat()
        except FileNotFoundError:
            return {}
        record = read_record(file, 16384)
        if (not isinstance(record, dict) or set(record) != {"schema_version", "deny"}
                or type(record["schema_version"]) is not int or record["schema_version"] != 1
                or not isinstance(record["deny"], dict)):
            raise ValueError
        for key, names in record["deny"].items():
            if (key != "*" and not re.fullmatch(datasets.IDENTIFIER, key)) or not isinstance(names, list):
                raise ValueError
            if not names or not set(names) <= {*NAMES, "*"}:
                raise ValueError
        return record["deny"]
    except READ_ERRORS:
        raise DatasetError("Cannot verify project restrictions. " + POLICY) from None


def denied(rules, key, name):
    names = rules.get("*", []) + rules.get(key, [])
    return "*" in names or name in names


def execute(path, name, args, *, preview=False):
    require(name in OPERATIONS, "No project operation is available.")
    key = args.get("dataset_id")
    require(isinstance(key, str) and re.fullmatch(datasets.IDENTIFIER, key),
            "Supply an exact dataset_id from list_project_layers.")
    rules = restrictions(path)
    require(not denied(rules, key, name), "Restricted use. " + POLICY)
    require(name in {t["name"] for t in available_tools()}, RUNTIME)
    if name in services.SCHEMAS or name == "land_cover":
        operation = land_cover.run if name == "land_cover" else services.run
        handler = partial(operation, permitted=lambda layer, op: not denied(rules, layer, op))
    elif name in ("export_results", "read_result_page"):
        handler = partial(exports.call, permitted=lambda operation: not denied(rules, key, operation))
    else:
        handler = rasters.call if name == "crop_raster" else coordinates.run
    return datasets.guarded(partial(handler, preview=preview), path, name, args)


def blocker(code, unmet, action):
    return dict(code=code, unmet=unmet, action=action)


def describe_layer(item, rules):
    key = item["dataset_id"]
    layer = dict(dataset_id=key, kind="raster" if "bands" in item else "vector", format=item["format"],
                 crs=item["crs"], sha256=item["sha256"],
                 restricted_operations=[name for name in NAMES if rules is None or denied(rules, key, name)])
    if "bands" in item:
        layer["band_semantics"] = [band["semantics"] for band in item["bands"]]
    else:
        layer["geometry_types"] = item["geometry_types"]
    return layer


def regional_matches(name, layers):
    """Return type matches only. Never infer a school, network or service role from a name."""
    matches = {}
    for layer in layers:
        if name in layer["restricted_operations"]:
            continue
        kinds = set(layer.get("geometry_types", []))
        if ((name in services.SCHEMAS and kinds == {"Point"})
                or (name == "walking" and kinds & {"Point", "MultiPoint"})):
            matches.setdefault("points", []).append(layer["dataset_id"])
        if name in ("service_inventory", "land_cover") and kinds and kinds <= {"Polygon", "MultiPolygon"}:
            matches.setdefault("polygons", []).append(layer["dataset_id"])
        if "categorical" in layer.get("band_semantics", []) and name == "land_cover":
            matches.setdefault("classified_grids", []).append(layer["dataset_id"])
    return matches


def regional(name, area, layers):
    inputs, issue = UNBOUND[name]
    reasons = [blocker("unsupported_geography", "No project binding for this operation.",
                       f"Track #{issue} for local data support. Do not run a reference case for this project."),
               blocker("missing_data", "No verified project package.", f"Prepare {inputs} for this study.")]
    if area is None:
        reasons.append(blocker("missing_data", "Study boundary.", "Call set_study_area with an authorized boundary."))
    requirements = dict(study_area=True, inputs=inputs, runtime="Project-specific adapter")
    result = dict(status="blocked", ready=False, requirements=requirements, blockers=reasons,
                  type_matches_on_page=regional_matches(name, layers))
    if name == "swmm_scenario":
        result["interpretation_blockers"] = [
            blocker("missing_calibration", "No accepted local calibration or validation evidence.",
                    "Compare model outputs to independent local observations before predictive use. "
                    "A computational replay alone cannot establish calibration.")]
    return result


def local(path, name, params, area, installed, layers, complete, rules):
    raster = name in ("crop_raster", "land_cover")
    needs_study = name != "crop_raster"
    kind = "raster" if raster else "vector"
    schema = OPERATIONS[name]["inputSchema"]
    required = [field for field in schema["required"] if field != "project_id"]
    reasons = []
    result = dict(requirements=dict(layer=kind, study_area=needs_study, runtime=kind, arguments=required),
                  blockers=reasons)
    if not installed[kind]:
        fix = RUNTIME + (" Check rasterio.warp and libexpat on Linux." if raster else "")
        reasons.append(blocker("missing_runtime", f"Local {kind} libraries.", fix))
    if needs_study and area is None:
        reasons.append(blocker("missing_data", "Study boundary.", "Call set_study_area with an authorized boundary."))
    key = params.get("dataset_id")
    candidates = [item for item in layers if item["kind"] == kind]
    result["type_matches_on_page"] = {kind: [item["dataset_id"] for item in candidates
                                             if name not in item["restricted_operations"]]}
    if name == "land_cover":
        matches = regional_matches(name, layers)
        result["type_matches_on_page"] = matches
        if complete and key is None and not matches.get("classified_grids"):
            reasons.append(blocker("missing_data", "Available categorical band.", "Import a classified GeoTIFF."))
    if name in services.SCHEMAS:
        result["type_matches_on_page"] = regional_matches(name, layers)
        secondary = "districts_id" if name == "service_inventory" else "origins_id"
        other = params.get(secondary)
        if isinstance(other, str) and rules is not None and denied(rules, other, name):
            reasons.append(blocker("use_restriction", "Operation denied for the second layer.", POLICY))
        if complete and key is None and not result["type_matches_on_page"].get("points"):
            reasons.append(blocker("missing_data", "Available service points.", "Import a permitted point layer."))
        if (complete and other is None and name == "service_inventory"
                and not result["type_matches_on_page"].get("polygons")):
            reasons.append(blocker("missing_data", "Available districts.", "Import district polygons."))
    action = "Import a GeoTIFF with import_raster." if raster else "Import a vector layer with import_dataset."
    if key is None:
        if not candidates and complete:
            reasons.append(blocker("missing_data", f"Imported {kind} layer.", action))
        if rules is not None and (denied(rules, None, name) or
                                  (complete and candidates and all(name in i["restricted_operations"] for i in candidates))):
            reasons.append(blocker("use_restriction", "No permitted layer for this operation.", POLICY))
    elif not isinstance(key, str) or not re.fullmatch(datasets.IDENTIFIER, key):
        reasons.append(blocker("invalid_parameters", "Invalid dataset ID.", "Choose an ID from list_project_layers."))
    elif rules is not None and denied(rules, key, name):
        reasons.append(blocker("use_restriction", "Operation denied for this layer.", POLICY))
    else:
        # A requested ID can be on another page. Never bind a different layer implicitly.
        try:
            item, _, _ = datasets.load_snapshot(path, key)
            if ("bands" in item) != raster:
                reasons.append(blocker("missing_data", f"Expected a {kind} layer.", action))
        except datasets.MissingLayer:
            reasons.append(blocker("missing_data", "Dataset ID not found.", "Use list_project_layers. " + action))
        except READ_ERRORS:
            reasons.append(blocker("invalid_data", "Invalid dataset snapshot.", DATA))
    missing = [field for field in required if field not in params]
    if missing:
        reasons.append(blocker("missing_parameters", missing, f"Supply the missing {name} arguments and retry."))
    if rules is None:
        reasons.append(blocker("use_restriction", "Unverified project restrictions.", POLICY))
    if not reasons:
        request = dict(params, project_id=path.name)
        try:
            checked = execute(path, name, request, preview=True)
            if "validation" in checked:
                validation = checked["validation"]
                result["planar_measurements_allowed"] = validation["planar_measurements_allowed"]
                result["measurement_blockers"] = validation["blockers"]
            result["next_call"] = dict(name=name, arguments=request)
        except datasets.MissingLayer:
            reasons.append(blocker("missing_data", "Dataset ID not found.", "Use list_project_layers. " + action))
        except UseRestriction as exc:
            reasons.append(blocker("use_restriction", "Restricted source operation.", str(exc)))
        except coordinates.GeographyError as exc:
            reasons.append(blocker("unsupported_geography", "Study or CRS coverage.", str(exc)))
        except DatasetError as exc:
            reasons.append(blocker("invalid_parameters", "Operation preflight failed.", str(exc)))
        except READ_ERRORS:
            reasons.append(blocker("invalid_data", "Project inputs could not be verified.", DATA))
    result["ready"] = not reasons
    result["status"] = ("ready" if not reasons else "needs_parameters"
                        if all(b["code"] == "missing_parameters" for b in reasons) else "blocked")
    return result


def walking_status(path, area, rules, enabled):
    reasons = []
    if not enabled:
        reasons.append(blocker("missing_runtime", "Local walking server.", walking.RUNTIME))
    if rules is None or denied(rules, "walking", "walking"):
        reasons.append(blocker("use_restriction", "Walking package restricted.", POLICY))
    elif area is None:
        reasons.append(blocker("missing_data", "Study boundary.", "Call set_study_area with the package code."))
    else:
        try:
            walking.binding(path, area)
        except DatasetError as exc:
            reasons.append(blocker("missing_data", "Walking package or study binding.", str(exc)))
    return dict(status="blocked" if reasons else "needs_preflight", ready=False, blockers=reasons,
                requirements=dict(study_area=True, inputs=walking.PACKAGE, runtime=walking.RUNTIME),
                action="Request operation walking to run the full package preflight.")


def sumo_status(path, area, rules, enabled):
    reasons = []
    if not enabled:
        reasons.append(blocker("missing_runtime", "Local project SUMO.", project_sumo.RUNTIME))
    if rules is None or any(denied(rules, "sumo", action) for action in (project_sumo.OPERATION, "export_results")):
        reasons.append(blocker("use_restriction", "SUMO analysis or output restricted.", POLICY))
    elif area is None:
        reasons.append(blocker("missing_data", "Study boundary.", "Call set_study_area first."))
    else:
        try:
            project_sumo.package(path, area)
        except DatasetError as exc:
            reasons.append(blocker("missing_data", "SUMO model or study binding.", str(exc)))
    return dict(status="blocked" if reasons else "needs_preflight", ready=False, blockers=reasons,
                requirements=dict(study_area=True, inputs=project_sumo.PACKAGE, runtime=project_sumo.RUNTIME),
                action="Request operation sumo_scenario for a temporary native baseline and change.",
                interpretation_blockers=[
                    blocker("missing_calibration", "No accepted local calibration or validation.", project_sumo.LIMITS),
                    blocker("missing_counts", "No verified local traffic counts.", "Check independent field counts.")])


def report(path, args, *, walking_enabled=False, sumo_enabled=False):
    name = args.get("operation")
    params = args.get("arguments", {})
    offset = args.get("offset", 0)
    require(args.keys() <= TOOL["inputSchema"]["properties"].keys() and type(offset) is int and offset >= 0
            and ("operation" not in args or name in NAMES) and isinstance(params, dict)
            and "project_id" not in params and ("arguments" not in args or name in OPERATIONS),
            "Choose a listed operation. For a local check pass its arguments without project_id.")
    installed = runtime()
    try:
        rules = restrictions(path)
    except DatasetError:
        rules = None
    try:
        area = study_area.current(path)
        page = datasets.listing(directory(path / "inputs"), dict(project_id=path.name, offset=offset))
        layers = [describe_layer(item, rules) for item in page["layers"]]
    except READ_ERRORS:
        raise DatasetError("Check the study boundary and layer records. " + DATA) from None
    complete = offset == 0 and page["next_offset"] is None
    results = {}
    for operation in [name] if name else NAMES:
        if operation == "walking":
            entry = walking_status(path, area, rules, walking_enabled)
            entry["type_matches_on_page"] = regional_matches(operation, layers)
        elif operation == project_sumo.OPERATION:
            entry = sumo_status(path, area, rules, sumo_enabled)
        elif operation in UNBOUND:
            entry = regional(operation, area, layers)
            if rules is None or denied(rules, None, operation):
                entry["blockers"].append(blocker("use_restriction", "Project restrictions.", POLICY))
        else:
            entry = local(path, operation, params, area, installed, layers, complete, rules)
        results[operation] = entry
    return dict(scope="selected_project_only", runtime=installed, available_layers=layers,
                use_notice="Operator restrictions apply. Verify source rights separately.",
                next_offset=page["next_offset"], study_revision=area["revision"] if area else None,
                operations=results)
