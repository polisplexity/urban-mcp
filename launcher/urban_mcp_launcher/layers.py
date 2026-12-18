"""Inspect bounded point tables and vector layers without exporting feature values."""
from typing import NamedTuple
import csv
from io import StringIO
import json
import math
import re
import warnings

from .storage import unique_fields

ROWS = 50000
FIELDS = 64
EPSG = r"EPSG:[1-9][0-9]{0,5}"


class DatasetError(ValueError):
    """Safe message for the client. Do not include filenames or data values."""


class UseRestriction(DatasetError):
    """An operator restriction prevents the requested use."""


def require(condition, message):
    if not condition:
        raise DatasetError(message)


def label(value):
    require(isinstance(value, str) and 0 < len(value) <= 128 and value.isprintable()
            and value == value.strip(), "Use trimmed printable labels of 1 to 128 characters.")
    return value


def check_names(names):
    require(len(names) <= FIELDS and len(set(names)) == len(names), "Use at most 64 distinct fields.")
    for name in names:
        label(name)


def check_ids(values):
    seen = set()
    for value in values:
        require(type(value) in (str, int) and str(value).strip() and str(value) not in seen,
                "Use unique, nonempty string or integer IDs.")
        seen.add(str(value))


class Decoded(NamedTuple):
    report: dict
    geometries: object
    columns: dict
    fids: object = None


def summary(crs, geometries, columns, id_field, declared=None, fids=None):
    import numpy as np
    import shapely
    from pyproj import CRS

    require(0 < len(geometries) <= ROWS, "Use 1 to 50000 features.")
    require(isinstance(crs, str) and re.fullmatch(EPSG, crs), "Supply a recognized EPSG code.")
    system = CRS.from_epsg(int(crs[5:]))
    require(len(system.axis_info) == 2 and (system.is_projected or
            (system.is_geographic and all(a.unit_name == "degree" for a in system.axis_info))),
            "Use a 2D projected or geographic degree CRS.")
    require(np.all(shapely.get_coordinate_dimension(geometries) == 2)
            and np.all(shapely.is_valid(geometries)) and not np.any(shapely.is_empty(geometries)),
            "Correct missing, empty, non-2D or invalid geometry first.")
    coords = shapely.get_coordinates(geometries)
    require(np.isfinite(coords).all(), "Use finite coordinates.")
    if system.is_geographic:
        require((np.abs(coords) <= [180, 90]).all(), "Longitude or latitude out of range.")
    types = sorted({geom.geom_type for geom in geometries})
    require("GeometryCollection" not in types, "Split geometry collections before import.")
    check_names(columns)
    if id_field is not None:
        require(id_field in columns, "ID field not found.")
        check_ids(columns[id_field])
    fields = []
    for key, values in columns.items():
        present = [v for v in values if v is not None and v != ""]
        if declared is None:
            kinds = {str: "string", bool: "boolean", int: "integer", float: "number"}
            require(all(type(v) in kinds and (type(v) is not float or math.isfinite(v)) for v in present),
                    "Use flat, finite GeoJSON properties.")
            dtype = "|".join(sorted({kinds[type(v)] for v in present})) or "null"
        else:
            dtype = declared[key]
        fields.append(dict(name=key, type=dtype, missing=len(values) - len(present)))
    report = dict(row_count=len(geometries), crs=crs, geometry_types=types, fields=fields)
    return Decoded(report, geometries, columns, fids)


def points(data, mapping, id_field):
    import shapely

    require(isinstance(mapping, dict) and set(mapping) == {"x", "y", "crs"},
            "Declare coordinates with x, y and crs for CSV points.")
    x, y = label(mapping["x"]), label(mapping["y"])
    reader = csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    names = next(reader, [])
    check_names(names)
    require(x in names and y in names and x != y, "Map two distinct coordinate columns.")
    columns = {key: [] for key in names}
    for index, row in enumerate(reader):
        require(index < ROWS and len(row) == len(names), "Check CSV row count and column widths.")
        for key, value in zip(names, row):
            columns[key].append(value)
    require(columns[x], "CSV contains no data rows.")
    geometry = shapely.points([float(v) for v in columns[x]], [float(v) for v in columns[y]])
    return summary(mapping["crs"], geometry, columns, id_field, dict.fromkeys(names, "string"))


def geojson(data, id_field):
    import shapely

    doc = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_fields)
    require(isinstance(doc, dict) and doc.get("type") == "FeatureCollection" and "crs" not in doc
            and isinstance(doc.get("features"), list) and 0 < len(doc["features"]) <= ROWS,
            "Supply an RFC 7946 FeatureCollection of 1 to 50000 features without legacy CRS.")
    rows, shapes, ids, names = [], [], [], {}
    for feature in doc["features"]:
        require(isinstance(feature, dict) and feature.get("type") == "Feature" and "crs" not in feature,
                "Expected a GeoJSON Feature.")
        if "id" in feature:
            ids.append(feature["id"])
        geom = feature.get("geometry")
        require(isinstance(geom, dict) and "crs" not in geom and "coordinates" in geom
                and geom.get("type") in ("Point", "MultiPoint", "LineString", "MultiLineString",
                                         "Polygon", "MultiPolygon"),
                "Expected an explicit GeoJSON coordinate geometry.")
        shapes.append(json.dumps(geom, allow_nan=False))
        row = feature.get("properties")
        require(isinstance(row, dict) or row is None, "Expected GeoJSON properties.")
        rows.append(row or {})
        names.update(dict.fromkeys(row or {}))
        require(len(names) <= FIELDS, "Use at most 64 fields.")
    check_ids(ids)
    return summary("EPSG:4326", shapely.from_geojson(shapes),
                   {key: [row.get(key) for row in rows] for key in names}, id_field)


def geopackage(path, layer, id_field):
    import numpy as np
    import pyogrio
    import shapely
    from pyogrio import raw

    # Read a standalone private copy, never an operator path or its SQLite sidecars.
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        layers = dict(pyogrio.list_layers(path))
        if layer is None:
            require(len(layers) == 1, "Specify layer for a multi-layer GeoPackage.")
            layer = label(next(iter(layers)))
        require(layers.get(layer), "Choose an existing GeoPackage vector layer.")
        info = pyogrio.read_info(path, layer=layer)
        require(info["driver"] == "GPKG" and 0 < info["features"] <= ROWS, "Check GeoPackage feature count.")
        check_names(info["fields"])
        meta, fids, wkb, arrays = raw.read(path, layer=layer, max_features=ROWS + 1, return_fids=True)
        require(wkb is not None and len(wkb) == info["features"], "Incomplete GeoPackage feature read.")
        check_ids(fids.tolist())
        columns = {}
        for key, values in zip(meta["fields"], arrays, strict=True):
            if values.dtype.kind == "f":
                columns[key] = [None if np.isnan(v) else v.item() for v in values]
            else:
                columns[key] = values.tolist()
        declared = dict(zip(meta["fields"], meta["dtypes"], strict=True))
        return layer, summary(meta["crs"], shapely.from_wkb(wkb), columns, id_field, declared, fids)
