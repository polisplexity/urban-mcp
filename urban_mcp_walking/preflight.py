"""Read-only checks before using a single local walking study."""
from collections import deque
from datetime import datetime
import json
import math
import re
from threading import Lock
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError

import geopandas as gpd
import networkx as nx
import osmnx as ox
from pyproj import CRS, network
from pyproj.exceptions import ProjError
from shapely.errors import ShapelyError
from shapely.geometry import Point, shape

from . import data, engine, local_case


_LOCK = Lock()  # Avoid multiplying a potentially large graph in simultaneous stdio calls.
_NUMERIC = ("core_radius_m", "network_buffer_m", "threshold_m", "max_snap_m", "walking_speed_kph")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _finite(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def _wgs84(x, y):
    return _finite(x) and _finite(y) and -180 <= x <= 180 and -90 <= y <= 90


def _timestamp(value):
    if not _text(value) or "T" not in value:
        raise ValueError
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError
    return stamp


def _metadata(cfg, recipe, manifest, report, block):
    if not all(_text(cfg[k]) for k in ("name", "geographic_id")) or not re.fullmatch(
            "[A-Z]{2}", str(cfg["country_code"])):
        block("geography", "Provide a place name, geographic ID and uppercase two-letter country code.")
    center = cfg["center_lon"], cfg["center_lat"]
    if not _wgs84(*center):
        block("center", "Supply finite WGS84 coordinates in longitude, latitude order.")
    if network.is_network_enabled():
        block("offline", "Disable PROJ network access and supply the projection data locally.")
    else:
        try:
            if not re.fullmatch(r"EPSG:[0-9]{4,6}", str(cfg["analysis_crs"])):
                raise ValueError
            crs = CRS.from_epsg(int(cfg["analysis_crs"][5:]))
            if not crs.is_projected or len(crs.axis_info) != 2 or any(
                    axis.unit_name != "metre" for axis in crs.axis_info):
                raise ValueError
            if _wgs84(*center) and crs.area_of_use:
                w, s, e, n = crs.area_of_use.bounds
                lon, lat = center
                if not (s <= lat <= n and (w <= lon <= e if w <= e else lon >= w or lon <= e)):
                    block("projection_area", "Select a metric CRS whose area of use includes the study centre.")
        except (ValueError, ProjError):
            block("projection", "Supply a projected EPSG code with two metre axes, for example EPSG:32631 in its zone.")
    if not all(_finite(recipe[k]) and recipe[k] > 0 for k in _NUMERIC):
        block("units", "Use finite positive numbers for the radii, threshold and connector in metres and speed in km/h.")
    else:
        if recipe["walking_speed_kph"] > 10:
            block("speed", "Supply an explicit assumed walking speed at most 10 km/h.")
        if recipe["threshold_m"] > recipe["network_buffer_m"] - recipe["max_snap_m"]:
            block("buffer", "Check the study extent. Buffer must cover the threshold plus the maximum connector.")
    if recipe["network_type"] != "walk" or any(type(recipe[k]) is not bool for k in ("simplify", "retain_all")):
        block("network_type", "Specify a walking network and boolean simplify and retain_all settings.")
    if recipe["feature_tags"] not in ({"amenity": ["school", "library"]}, {"amenity": ["library", "school"]}):
        block("categories", "Use exactly the school and library amenity categories.")
    if not isinstance(recipe["limits"], list) or not recipe["limits"] or not all(map(_text, recipe["limits"])):
        block("limits", "Record the study limitations and assumptions in the recipe.")
    try:
        url = urlsplit(recipe["license_url"])
        if (not _text(recipe["source"]) or url.scheme not in ("http", "https") or not url.hostname
                or url.username is not None or any(c.isspace() for c in recipe["license_url"])):
            raise ValueError
    except ValueError:
        block("source", "Give the input source and a public license URL without credentials. Review rights separately.")
    synthetic = recipe["kind"] == "synthetic"
    if manifest.get("edge_length_unit", "m" if synthetic else None) != "m":
        block("edge_unit", "Confirm edge lengths are in metres and declare edge_length_unit as m in the manifest.")
    try:
        retrieved = _timestamp(manifest["retrieved_at"])
        if not synthetic or "observation_period" in manifest:
            period = manifest.get("observation_period")
            if not isinstance(period, dict) or set(period) != {"start", "end"} or not (
                    _timestamp(period["start"]) <= _timestamp(period["end"]) <= retrieved):
                raise ValueError
    except (ValueError, OverflowError):
        block("period", "Supply ISO 8601 timestamps with time zones. For municipal data record observation_period "
              "with start <= end <= retrieved_at. Retrieval alone does not date the observations.")
    if any(type(manifest[k]) is not int or manifest[k] < 0 for k in ("nodes", "edges", "features")):
        block("counts", "Supply nonnegative integer node, edge and feature counts.")
    if not report["blockers"]:
        report["study"] = {**cfg, **{k: recipe[k] for k in (*_NUMERIC, *sorted(local_case.RIGHTS), "source", "limits")},
                           "edge_length_unit": "m", "retrieved_at": manifest["retrieved_at"],
                           "observation_period": manifest.get("observation_period")}


def _graph(folder, manifest, buffered, report, block):
    graph = ox.load_graphml(folder / "network.graphml")
    report["nodes"] = len(graph)
    report["edges"] = graph.number_of_edges()
    if report["nodes"] != manifest["nodes"] or report["edges"] != manifest["edges"]:
        block("graph_counts", "Reconcile the manifest with the actual node and directed edge counts.")
    if not graph.is_directed() or not graph.number_of_edges() or not _text(graph.graph.get("snapshot_model")):
        block("graph", "Supply a nonempty directed walking graph with a snapshot_model description.")
    if graph.graph.get("city") != manifest["city"] or str(graph.graph.get("crs")).upper() != "EPSG:4326":
        block("graph_area", "Check the graph city key and supply WGS84 nodes tagged EPSG:4326.")
    if any(not _wgs84(d.get("x"), d.get("y")) for _, d in graph.nodes(data=True)):
        block("coordinates", "Check each node for finite WGS84 x and y coordinates.")
    elif not any(buffered.covers(Point(d["x"], d["y"])) for _, d in graph.nodes(data=True)):
        block("extent", "No graph node intersects the buffered study. Check coordinates and coverage.")
    if graph.graph.get("edge_length_unit", "m") != "m" or any(
            type(key) is not int or not _finite(d.get("length")) or d["length"] <= 0
            for _, _, key, d in graph.edges(data=True, keys=True)):
        block("edges", "Check integer edge keys and finite, positive length values in metres.")
    return graph


def _features(folder, manifest, report, block):
    # Parse only GeoJSON from the verified file. No driver selection or external layers.
    obj = json.loads((folder / "features.geojson").read_text(encoding="utf-8"), object_pairs_hook=local_case._unique)
    if not isinstance(obj, dict) or obj.get("type") != "FeatureCollection" or not isinstance(obj.get("features"), list):
        raise ValueError
    if "crs" in obj and obj["crs"] not in [
            {"type": "name", "properties": {"name": name}} for name in
            ("EPSG:4326", "urn:ogc:def:crs:OGC:1.3:CRS84", "urn:ogc:def:crs:EPSG::4326")]:
        block("feature_crs", "Supply WGS84 GeoJSON in longitude, latitude order.")
    report["features"] = len(obj["features"])
    if report["features"] != manifest["features"]:
        block("feature_count", "Reconcile the manifest with the feature count, including rejected objects.")
    rows, seen = [], set()
    for index, item in enumerate(obj["features"]):
        if not isinstance(item, dict) or item.get("type") != "Feature" or not isinstance(item.get("properties"), dict):
            raise ValueError
        props = item["properties"]
        element, key = props.get("element"), props.get("id")
        if not _text(element) or not (_text(key) or type(key) is int) or "/" in element + str(key):
            block("feature_id", f"Give feature {index} a stable element and ID without slashes.")
            break
        identity = element.strip(), str(key).strip()
        if identity in seen:
            block("duplicate_id", f"Resolve the repeated element/ID at feature {index} against the source.")
            break
        seen.add(identity)
        if props.get("amenity") not in ("school", "library"):
            block("amenity", f"Check the school or library category of feature {index}.")
            break
        access = props.get("access")
        if access is not None and not isinstance(access, str):
            block("access", f"Use a text access tag or null for feature {index}.")
            break
        geometry = shape(item["geometry"]) if item.get("geometry") else None
        if geometry is not None and (geometry.geom_type not in ("Point", "Polygon", "MultiPolygon") or (
                not geometry.is_empty and not (_wgs84(*geometry.bounds[:2]) and _wgs84(*geometry.bounds[2:])))):
            block("geometry", f"Check WGS84 point or polygon coordinates of feature {index}.")
            break
        rows.append({"element": identity[0], "id": identity[1], "geometry": geometry, "amenity": props["amenity"],
                     "name": props.get("name") if _text(props.get("name")) else "Unnamed mapped object",
                     "access": access.strip().lower() if _text(access) else "unknown"})
    return rows


def _connect(graph, features, buffered, recipe, report, block):
    origins, destinations, quality = engine.connect_features(graph, features, buffered, recipe["max_snap_m"])
    usable = [f["snap"]["node"] for f in origins if f["snap"] and f["snap"]["accepted"]]
    quality["accepted_school_objects"] = len(usable)
    report["connectors"] = quality
    if not usable:
        block("no_origins", "No usable schools. Check school tags, representative points inside the core, "
              "network coverage and the connector limit.")
    if not destinations:
        block("no_destinations", "No usable libraries. Check library tags, access exclusions (no/private), "
              "geometry in the buffer and distance to the walking network.")
    if quality["unknown_library_access"]:
        report["warnings"].append("Some accepted libraries have unknown access. Verify eligibility and hours.")
    if quality["invalid_geometries"] or quality["representative_points_outside_buffer"]:
        report["warnings"].append("Inspect missing, invalid or out-of-buffer features before interpreting counts.")
    if usable and destinations:
        # Reverse reachability only. No shortest paths, threshold results or artifacts.
        seen = {f["snap"]["node"] for f in destinations}
        pending = deque(seen)
        while pending:
            for node in graph.predecessors(pending.popleft()):
                if node not in seen:
                    seen.add(node)
                    pending.append(node)
        count = sum(node in seen for node in usable)
        quality["connected_school_objects"] = count
        if not count:
            block("disconnected", "No school can reach a library. Check graph direction, gaps and components.")
        elif count != len(usable):
            report["warnings"].append("Some accepted schools have no directed connection to a library.")
    return origins, destinations


def diagnose(city):
    """Return one JSON receipt, including actionable blockers for a failed check."""
    return _inspect(city)[0]


def prepare(city):
    """Pass the very graph and connectors checked by preflight to one local run."""
    report, inputs = _inspect(city)
    if not report["input_checks_passed"]:
        raise ValueError("Local preflight blocked. " + " ".join(
            f"{item['code']}: {item['action']}" for item in report["blockers"]))
    return report, inputs


def _inspect(city):
    report = {"integrity_verified": False, "input_checks_passed": False, "product_qualified": False,
              "blockers": [], "warnings": [],
              "scope": "Offline input checks only. Verify source rights, coverage, entrances, public access and "
                       "straight connectors independently. No calibration or municipal acceptance."}

    def block(code, action):
        report["blockers"].append({"code": code, "action": action})

    try:
        folder, recipe, manifest, lock = local_case.load(city)
    except (ValueError, OSError, RecursionError, RuntimeError) as exc:
        detail = str(exc) if isinstance(exc, ValueError) else "Check the local directory and file permissions"
        block("identity", f"{detail}. Check the five files against the trusted package before continuing.")
        return report, None
    report.update(lock, integrity_verified=True)
    cfg = recipe["cities"][city]
    if recipe["kind"] == "synthetic":
        report["warnings"].append("Synthetic software test. No real observations or municipal coverage.")
    _metadata(cfg, recipe, manifest, report, block)
    if report["blockers"]:
        return report, None
    inputs = None
    with _LOCK:
        try:
            stage, action = "boundary", "Check the metric CRS, centre, radius and buffer for valid study boundaries."
            core = data.study_area(cfg, recipe)
            buffered = data.study_area(cfg, recipe, buffered=True)
            if any(p.is_empty or not p.is_valid or not p.covers(Point(cfg["center_lon"], cfg["center_lat"]))
                   for p in (core, buffered)):
                raise ValueError
            stage, action = "graph_file", "Check network.graphml against the OSMnx reader and numeric node/edge fields."
            graph = _graph(folder, manifest, buffered, report, block)
            stage, action = "features_file", "Check features.geojson for valid WGS84 features and geometries."
            rows = _features(folder, manifest, report, block)
            if report["blockers"]:
                return report, None
            features = []
            if rows:
                frame = gpd.GeoDataFrame(rows, crs=4326)
                features = engine.feature_records(city, frame, cfg, core)["features"]
            stage, action = "connectors", "Check the walking graph coordinates and representative point geometry."
            origins, destinations = _connect(graph, features, buffered, recipe, report, block)
            if not report["blockers"]:
                inputs = graph, origins, destinations
        except (OSError, ValueError, TypeError, LookupError, AttributeError, ArithmeticError, RecursionError,
                ParseError, ProjError, ShapelyError, nx.NetworkXException):
            block(stage, action)
    report["input_checks_passed"] = not report["blockers"]
    return report, inputs
