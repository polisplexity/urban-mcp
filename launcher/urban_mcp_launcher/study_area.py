"""Validate explicit local study boundaries and publish immutable project revisions."""
from datetime import datetime, timezone
from functools import cache
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import tempfile
import unicodedata

from .metadata import ID_PATTERN
from .storage import directory, read_record

LABEL = {"type": "string", "minLength": 1, "maxLength": 256}
FIELDS = {
    "name": LABEL, "municipal_code": LABEL, "source_id": LABEL, "license": LABEL,
    "crs": {"type": "string", "pattern": "^EPSG:[1-9][0-9]{0,5}$"},
    "units": {"type": "string", "enum": ["degree", "m"]},
    "geometry": {"type": "object", "required": ["type", "coordinates"], "additionalProperties": False,
                 "properties": {"type": {"enum": ["Polygon", "MultiPolygon"]}, "coordinates": {"type": "array"}}},
}
REQUIRED = ["name", "source_id", "geometry", "crs", "units"]
TOOL = {
    "name": "set_study_area",
    "description": "Set a versioned boundary for the explicitly selected project. Supply either boundary "
                   "(2D x,y, closed rings, degree or m) or a name and/or municipal_code from the project's "
                   "local boundaries.json. Never guess a CRS, code or match. No network lookup.",
    "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    "inputSchema": {"type": "object", "additionalProperties": False, "required": ["project_id"],
                    "properties": {"project_id": {"type": "string", "pattern": "^" + ID_PATTERN + "$"},
                                   "name": LABEL, "municipal_code": LABEL,
                                   "boundary": {"type": "object", "required": REQUIRED, "properties": FIELDS,
                                                "additionalProperties": False}}},
}
LIMIT = 8 * 1024 * 1024


class StudyError(ValueError):
    """Safe diagnostic without local paths or operator-supplied data."""


@cache
def available():
    # Load native libraries during catalog construction, before the Windows stdin worker starts.
    try:
        import pyproj
        import shapely.geometry
    except (ImportError, OSError):
        return False
    return True


def require(condition, reason):
    if not condition:
        raise StudyError(reason)


def label(value):
    require(type(value) is str and 1 <= len(value) <= 256 and value.isprintable() and value == value.strip(),
            "Use trimmed, printable text for labels, source IDs, licenses and codes.")
    return value


def resolve(path, args):
    keys = set(args) - {"project_id"}
    if keys == {"boundary"}:
        return args["boundary"]
    require(keys and keys <= {"name", "municipal_code"}, "Supply a boundary or a local selector, not both.")
    selectors = {key: label(args[key]) for key in keys}
    try:
        catalog = read_record(path / "inputs" / "boundaries.json", LIMIT)
    except (ValueError, OSError, RecursionError):
        raise StudyError("Provide a valid local inputs/boundaries.json up to 8 MiB.") from None
    require(isinstance(catalog, list), "The local boundary catalog must be an array.")

    def fold(text):
        return unicodedata.normalize("NFC", text).casefold()

    def matches(record):
        require(isinstance(record, dict), "Expected a local boundary object.")
        name = label(record.get("name"))
        code = label(record["municipal_code"]) if "municipal_code" in record else None
        if "municipal_code" in selectors and selectors["municipal_code"] != code:
            return False
        return "name" not in selectors or fold(name) == fold(selectors["name"])

    found = [record for record in catalog if matches(record)]
    require(found, "No local boundary matches the supplied selector.")
    require(len(found) == 1, "Ambiguous local boundary. Supply a unique code or an explicit boundary.")
    return found[0]


def validate_fields(boundary):
    require(isinstance(boundary, dict) and set(REQUIRED) <= boundary.keys() <= FIELDS.keys(),
            "Supply name, source_id, geometry, crs and units. Only license and municipal_code are optional.")
    for key in ("name", "source_id", "license", "municipal_code"):
        if key in boundary:
            label(boundary[key])
    crs = boundary["crs"]
    require(isinstance(crs, str) and re.fullmatch(FIELDS["crs"]["pattern"], crs), "Use an explicit EPSG code.")
    geom = boundary["geometry"]
    require(isinstance(geom, dict) and set(geom) == {"type", "coordinates"}
            and geom["type"] in ("Polygon", "MultiPolygon"), "Supply a Polygon or MultiPolygon geometry.")


def check_rings(geometry, geographic):
    coords = geometry["coordinates"]
    polygons = [coords] if geometry["type"] == "Polygon" else coords
    require(isinstance(polygons, list) and polygons, "Empty polygon collection.")
    count = 0
    for polygon in polygons:
        require(isinstance(polygon, list) and polygon, "Empty polygon.")
        for ring in polygon:
            require(isinstance(ring, list) and len(ring) >= 4 and ring[0] == ring[-1],
                    "Each ring needs at least four positions and explicit closure.")
            count += len(ring)
            require(count <= 50000, "Use at most 50000 positions.")
            for index, point in enumerate(ring):
                require(isinstance(point, list) and len(point) == 2
                        and all(type(v) in (int, float) and -1e12 <= v <= 1e12 for v in point),
                        "Supply finite 2D positions within the supported coordinate range.")
                if geographic:
                    x, y = point
                    require(-180 <= x <= 180 and -90 <= y <= 90, "Longitude or latitude out of range.")
                    require(not index or abs(x - ring[index - 1][0]) <= 180, "Split antimeridian crossings first.")


def validate(boundary):
    validate_fields(boundary)
    from pyproj import CRS
    from pyproj.exceptions import CRSError
    from shapely.errors import GEOSException
    from shapely.geometry import shape
    try:
        crs = CRS.from_epsg(int(boundary["crs"][5:]))
    except CRSError:
        raise StudyError("Unknown EPSG code.") from None
    axes = crs.axis_info
    require(len(axes) == 2 and {a.direction for a in axes} == {"east", "north"},
            "Use a two-axis east/north CRS.")
    units = boundary["units"]
    require((crs.is_geographic and units == "degree" and all(a.unit_name == "degree" for a in axes))
            or (crs.is_projected and units == "m" and all(a.unit_name == "metre" for a in axes)),
            "CRS and units must agree. Use geographic degree or projected m.")
    geometry = boundary["geometry"]
    check_rings(geometry, crs.is_geographic)
    try:
        area = shape(geometry)
        valid = area.is_valid and not area.is_empty and math.isfinite(area.area) and area.area > 0
    except (GEOSException, ValueError, TypeError):
        valid = False
    require(valid, "Invalid or degenerate polygon topology. Correct the source boundary.")


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return sha256(data).hexdigest()


def boundary_hash(boundary):
    return digest({key: boundary[key] for key in ("geometry", "crs", "units")})


def summary(record):
    boundary = record["boundary"]
    return {**{k: v for k, v in record.items() if k != "boundary"},
            **{k: v for k, v in boundary.items() if k != "geometry"}}


def current(path, *, full=False):
    folder = path / "prepared" / "study-areas"
    if not os.path.lexists(folder):
        return None
    revisions = [p for p in directory(folder).iterdir() if re.fullmatch("[0-9]{8}", p.name)]
    if not revisions:
        return None
    latest = max(revisions)
    record = read_record(directory(latest) / "area.json", LIMIT)
    fields = {"schema_version", "project_id", "revision", "created_utc", "boundary_sha256", "boundary", "record_sha256"}
    require(isinstance(record, dict) and set(record) == fields and record["project_id"] == path.name
            and type(record["schema_version"]) is int and record["schema_version"] == 1
            and type(record["revision"]) is int and record["revision"] == int(latest.name),
            "Invalid study area record.")
    validate_fields(record["boundary"])
    require(record["boundary_sha256"] == boundary_hash(record["boundary"]), "Study area hash mismatch.")
    require(record["record_sha256"] == digest({k: v for k, v in record.items() if k != "record_sha256"}),
            "Study record hash mismatch.")
    return record if full else summary(record)


def save(path, args):
    boundary = resolve(path, args)
    validate(boundary)
    previous = current(path)
    revision = previous["revision"] + 1 if previous else 1
    require(revision <= 99999999, "Study revision limit reached.")
    record = dict(schema_version=1, project_id=path.name, revision=revision, boundary_sha256=boundary_hash(boundary),
                  created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                  boundary=boundary)
    record["record_sha256"] = digest(record)
    raw = json.dumps(record, ensure_ascii=False, allow_nan=False).encode("utf-8")
    require(len(raw) <= LIMIT, "Study area record exceeds 8 MiB.")
    folder = path / "prepared" / "study-areas"
    folder.mkdir(mode=0o700, exist_ok=True)
    directory(folder)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".new-") as tmp:
        staged = Path(tmp) / "revision"
        staged.mkdir(mode=0o700)
        (staged / "area.json").write_bytes(raw)
        target = folder / f"{revision:08d}"
        require(not os.path.lexists(target), "Study area changed. Reopen the project before retrying.")
        staged.rename(target)
    return summary(record)
