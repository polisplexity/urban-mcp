"""Explicit project coordinate checks and source-linked local GeoPackage conversions."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
from uuid import uuid4

from . import datasets, study_area
from .layers import EPSG, DatasetError, require
from .metadata import ID_PATTERN
from .storage import directory, read_bytes

UNIT = {"type": "string", "enum": ["degree", "m"]}
SOURCE = dict(project_id=datasets.PROJECT, dataset_id=datasets.PROPERTIES["dataset_id"],
              axis_order={"type": "string", "enum": ["xy", "yx"]}, x_unit=UNIT, y_unit=UNIT)
CONVERT = dict(SOURCE, target_crs={"type": "string", "pattern": "^" + EPSG + "$"}, target_unit=UNIT)
TOOLS = [
    dict(name="validate_dataset",
         description="Check imported geometry against the current study boundary without reprojecting a layer. "
                     "Declare source axis order and both source units. Optional conversion_id verifies a saved "
                     "result. Inspect blockers and planar_measurements_allowed before measuring.",
         annotations=dict(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
         inputSchema=dict(type="object", required=list(SOURCE), additionalProperties=False,
                          properties=dict(SOURCE, conversion_id={"type": "string", "pattern": "^" + ID_PATTERN + "$"}))),
    dict(name="transform_coordinates",
         description="Explicitly reproject a selected dataset into a new local GeoPackage with source row links. "
                     "Declare source axis order and both source units, target EPSG CRS and target unit. "
                     "Check study coverage and store a receipt. Never guess a CRS, axis order or units.",
         annotations=dict(readOnlyHint=False, destructiveHint=False, openWorldHint=False),
         inputSchema=dict(type="object", required=list(CONVERT), properties=CONVERT, additionalProperties=False)),
]
OUTPUT_LIMIT = 32 * 1024 * 1024


def system(code):
    from pyproj import CRS
    from pyproj.exceptions import CRSError

    require(isinstance(code, str) and re.fullmatch(EPSG, code), "Declare an EPSG CRS.")
    try:
        crs = CRS.from_epsg(int(code[5:]))
    except CRSError:
        raise DatasetError("Unknown EPSG CRS. Verify the source or target code.") from None
    axes = crs.axis_info
    require(len(axes) == 2 and {a.direction for a in axes} == {"east", "north"},
            "Use a 2D east/north CRS.")
    if crs.is_geographic and all(a.unit_name == "degree" for a in axes):
        return crs, "degree"
    require(crs.is_projected and all(a.unit_name == "metre" for a in axes),
            "Unsupported CRS units. Use geographic degrees or projected metres.")
    return crs, "m"


def project(geometries, source, target):
    import numpy as np
    import shapely
    from pyproj import Transformer

    transformer = Transformer.from_crs(source, target, always_xy=True, allow_ballpark=False, only_best=True)
    output = shapely.transform(geometries, lambda x, y: transformer.transform(x, y, errcheck=True),
                               interleaved=False)
    require(np.isfinite(shapely.get_coordinates(output)).all() and shapely.is_valid(output).all()
            and not shapely.is_empty(output).any(), "Invalid transformed geometry. Check axes and CRS.")
    require(transformer.definition and not transformer.definition.startswith("unavailable"),
            "A single reproducible local coordinate operation is required.")
    return output, transformer.definition


def in_domain(geometries, crs):
    """Screen vertices against the EPSG area-of-use rectangle, never clip them."""
    import numpy as np
    import shapely
    from pyproj import Transformer

    if crs.area_of_use is None:
        return False
    west, south, east, north = crs.area_of_use.bounds
    coords = shapely.get_coordinates(geometries)
    lon, lat = Transformer.from_crs(crs, 4326, always_xy=True, allow_ballpark=False,
                                    only_best=True).transform(*coords.T, errcheck=True)
    horizontal = ((lon >= west) & (lon <= east)) if west <= east else ((lon >= west) | (lon <= east))
    return bool(np.all(horizontal & (lat >= south) & (lat <= north)))


class GeographyError(DatasetError):
    """The requested operation would exceed its geographic scope."""


def coverage(geometries, boundary):
    import shapely

    area = shapely.geometry.shape(boundary["geometry"])
    shapely.prepare(area)
    if shapely.covers(area, geometries).all():
        return
    swapped = shapely.transform(geometries, lambda x, y: (y, x), interleaved=False)
    if shapely.covers(area, swapped).all():
        raise DatasetError("Likely reversed axes. Verify x/y and reimport. No axes were swapped.")
    raise GeographyError("Features outside the study area. Check extent, axes, units and CRS.")


def assessment(geometries, code, crs, unit):
    import shapely

    # Passing a coordinate check cannot establish projection suitability for every analysis.
    metric = bool(crs.utm_zone and unit == "m")
    return dict(crs=code, unit=unit, extent_xy=shapely.total_bounds(geometries).tolist(),
                planar_measurements_allowed=metric, blockers=[] if metric else ["Use a suitable local UTM CRS."])


def publish(path, receipt, geometries, fids):
    import numpy as np
    from pyogrio import raw
    import shapely

    root = directory(path / "prepared") / "coordinates"
    root.mkdir(mode=0o700, exist_ok=True)
    key = uuid4().hex
    target = directory(root) / key
    with tempfile.TemporaryDirectory(dir=root, prefix=".convert-") as temp:
        staged = Path(temp) / "result"
        staged.mkdir(mode=0o700)
        file = staged / "coordinates.gpkg"
        fields = {"source_row": np.arange(1, len(geometries) + 1, dtype=np.int64)}
        if fids is not None:
            fields["source_fid"] = fids
        code = receipt["result"]["crs"]
        types = {g.geom_type for g in geometries}
        geometry_type = next(iter(types)) if len(types) == 1 else "Unknown"
        raw.write(file, shapely.to_wkb(geometries), list(fields.values()), list(fields),
                  layer="coordinates", driver="GPKG", geometry_type=geometry_type, crs=code)
        data = read_bytes(file, OUTPUT_LIMIT)
        meta, _, wkb, columns = raw.read(file, layer="coordinates")
        require(meta["crs"] == code and list(meta["fields"]) == list(fields)
                and all(np.array_equal(a, b) for a, b in zip(columns, fields.values(), strict=True))
                and np.array_equal(shapely.to_wkb(shapely.from_wkb(wkb)), shapely.to_wkb(geometries)),
                "Derived geometry or row links failed the GeoPackage read-back check.")
        receipt.update(conversion_id=key, output_sha256=sha256(data).hexdigest(),
                       output=f"prepared/coordinates/{key}/coordinates.gpkg",
                       created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        encoded = json.dumps(receipt, sort_keys=True, allow_nan=False).encode()
        require(len(encoded) <= 32000, "Coordinate receipt exceeds the storage limit.")
        (staged / "receipt.json").write_bytes(encoded)
        (staged / "receipt.sha256").write_bytes(sha256(encoded).hexdigest().encode())
        require(not os.path.lexists(target), "Conversion ID collision.")
        staged.rename(target)
    return receipt


def read_conversion(path, key, origin):
    require(isinstance(key, str) and re.fullmatch(ID_PATTERN, key), "Invalid conversion ID.")
    folder = directory(directory(directory(path / "prepared") / "coordinates") / key)
    raw = read_bytes(folder / "receipt.json", 32000)
    require(sha256(raw).hexdigest().encode() == read_bytes(folder / "receipt.sha256", 64),
            "Changed coordinate receipt.")
    receipt = json.loads(raw)
    require(receipt["conversion_id"] == key and receipt["origin"] == origin,
            "Source or study revision differs. Recheck and convert again.")
    data = read_bytes(folder / "coordinates.gpkg", OUTPUT_LIMIT)
    require(sha256(data).hexdigest() == receipt["output_sha256"], "Changed coordinate output.")
    return receipt, data


def verify(path, key, origin):
    receipt, _ = read_conversion(path, key, origin)
    return dict(validation=receipt["result"], receipt=receipt)


def load_source(path, args):
    import pyproj

    require(not pyproj.network.is_network_enabled(), "Disable PROJ network access before local checks.")
    require(args["axis_order"] == "xy", "Expected longitude/easting first. Correct axis order and reimport.")
    require(args["x_unit"] == args["y_unit"], "Mixed axis units. Verify both coordinate columns.")
    area = study_area.current(path, full=True)
    require(area, "Set a study area before checking coordinates.")
    boundary = area["boundary"]
    study_area.validate(boundary)
    item, decoded, manifest_hash = datasets.reopen(path, args["dataset_id"])
    source, unit = system(item["crs"])
    require(args["x_unit"] == unit, "Source units disagree with the imported CRS.")
    origin = dict(project_id=path.name, dataset_id=item["dataset_id"], layer=item["layer"],
                  crs=item["crs"], unit=unit, axis_order="xy", row_count=item["row_count"],
                  source_id=item["source_id"], license=item["license"], source_sha256=item["sha256"],
                  manifest_sha256=manifest_hash, study_revision=area["revision"],
                  study_crs=boundary["crs"], study_sha256=area["record_sha256"])
    return origin, decoded, source, boundary, item


def check(path, args, convert, *, preview=False, loaded=None):
    import pyproj
    from pyproj.exceptions import ProjError

    origin, decoded, source, boundary, _ = loaded or load_source(path, args)
    if "conversion_id" in args:
        return verify(path, args["conversion_id"], origin)

    shapes = decoded.geometries
    study, _ = system(boundary["crs"])
    if source == study:
        coverage(shapes, boundary)
    elif not convert:
        raise GeographyError("Different study CRS. Request transform_coordinates explicitly to compare coverage.")
    try:
        if not in_domain(shapes, source):
            raise GeographyError("Outside source CRS area of use. Check axes, units and CRS.")
        if not convert:
            return dict(validation=assessment(shapes, origin["crs"], source, origin["unit"]), origin=origin)
        target, target_unit = system(args["target_crs"])
        require(target != source, "Target CRS equals source. Use validate_dataset.")
        require(args["target_unit"] == target_unit, "Target units disagree with the target CRS.")
        output, operation = project(shapes, source, target)
        comparison = None
        if source != study:
            if target == study:
                coverage(output, boundary)
            else:
                compared, comparison = project(shapes, source, study)
                coverage(compared, boundary)
        if not in_domain(output, target):
            raise GeographyError("Outside target CRS area of use. Choose a suitable projection.")
    except ProjError:
        raise DatasetError("Local projection failed. Verify CRS, axes and available grids.") from None
    result = assessment(output, args["target_crs"], target, target_unit)
    if preview:
        return dict(validation=result)
    receipt = dict(schema_version=1, origin=origin, result=result, operation=operation,
                   comparison_operation=comparison, always_xy=True, pyproj_version=pyproj.__version__,
                   proj_version=pyproj.proj_version_str)
    return dict(receipt=publish(path, receipt, output, decoded.fids))


def run(path, name, args, *, preview=False):
    if name == "transform_coordinates":
        require(args.keys() == CONVERT.keys(), "Declare source axes, units and an explicit target CRS and unit.")
        return check(path, args, True, preview=preview)
    require(name == "validate_dataset" and SOURCE.keys() <= args.keys() <= SOURCE.keys() | {"conversion_id"},
            "Declare source axis order and both units.")
    try:
        return check(path, args, False)
    except DatasetError as exc:
        if preview:
            raise
        return dict(validation=dict(planar_measurements_allowed=False, blockers=[str(exc)]))
