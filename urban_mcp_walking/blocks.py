"""Measure a supplied block or inspect possible street enclosures in the walking graph."""
from __future__ import annotations

import math
from statistics import median

from pyproj import Transformer
from shapely import make_valid
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, transform, unary_union
from shapely.validation import explain_validity

from . import data, engine


STREETS = ("living_street", "pedestrian", "primary", "residential", "secondary", "tertiary", "unclassified")
FORMULA = "4 * pi * net area / total boundary length squared. Hole edges count in the perimeter."


def measure(polygon):
    if (polygon.geom_type not in ("Polygon", "MultiPolygon") or not polygon.is_valid
            or polygon.is_empty or not math.isfinite(polygon.area) or polygon.area <= 0):
        raise ValueError("Expected positive polygonal area without collapsed line or point remnants")
    parts = [polygon] if polygon.geom_type == "Polygon" else polygon.geoms
    return {
        "parts": len(parts), "holes": sum(len(p.interiors) for p in parts),
        "area_m2": round(polygon.area, 4) or polygon.area,
        "perimeter_m": round(polygon.length, 4) or polygon.length,
        "compactness": round(4 * math.pi * polygon.area / polygon.length**2, 8),
    }


def supplied(rings, repair=False):
    """Accept GeoJSON Polygon coordinates only. Never infer closure or drop remnants."""
    if type(repair) is not bool:
        raise ValueError("repair must be a Boolean")
    if not isinstance(rings, list) or not 1 <= len(rings) <= 16:
        raise ValueError("Provide an exterior ring and at most 15 holes")
    if any(not isinstance(r, list) or len(r) < 4 for r in rings) or sum(map(len, rings)) > 256:
        raise ValueError("Use at least four positions per ring, 256 positions total at most")
    for ring in rings:
        for point in ring:
            if (not isinstance(point, list) or len(point) != 2
                    or any(type(v) not in (float, int) for v in point)
                    or not -180 <= point[0] <= 180 or not -80 <= point[1] <= 84):
                raise ValueError("Use finite WGS84 [longitude, latitude] pairs within the UTM latitude range")
        if ring[0] != ring[-1] or len(set(map(tuple, ring))) < 3:
            raise ValueError("Each ring must be closed with at least three distinct vertices")

    geographic = Polygon(rings[0], rings[1:])
    lons, lats = zip(*(point for ring in rings for point in ring))
    west, south, east, north = min(lons), min(lats), max(lons), max(lats)
    if east - west > 1 or north - south > 1:
        raise ValueError("Expected one local block without an antimeridian crossing")
    zone = min(60, 1 + math.floor(((west + east) / 2 + 180) / 6))
    epsg = (32600 if south + north >= 0 else 32700) + zone
    project = Transformer.from_crs(4326, epsg, always_xy=True)
    polygon = transform(project.transform, geographic)
    xs, ys = project.transform(lons, lats)
    if math.hypot(max(xs) - min(xs), max(ys) - min(ys)) > 5000:
        raise ValueError("Projected block bounding diagonal exceeds 5000 m")
    reason = None if polygon.is_valid else explain_validity(polygon)
    if reason and not repair:
        raise ValueError("Invalid block geometry. Review the rings or explicitly allow repair: " + reason)
    if reason:
        polygon = make_valid(polygon, method="linework")
    return {
        "source": "supplied coordinates", "analysis_crs": f"EPSG:{epsg}",
        "repaired": reason is not None, "original_problem": reason,
        "repair_method": "GEOS make_valid linework" if reason else None,
        **measure(polygon), "formula": FORMULA,
        "limits": "Check the intended boundary and any repaired parts. Shape alone cannot establish use or access.",
    }


def enclosures(graph, cfg, radius):
    """Polygonize unique unsimplified street segments before applying the study boundary."""
    edges = set()
    for u, v, attrs in graph.edges(data=True):
        if attrs.get("highway") not in STREETS or u == v:
            continue
        if any(attrs.get(k) not in (None, "no", "0", 0, False) for k in ("bridge", "tunnel", "layer")):
            continue
        if attrs.get("geometry") is not None:
            raise ValueError("Expected unsimplified segments between adjacent source nodes")
        edges.add((min(u, v), max(u, v)))
    if not edges:
        raise ValueError("No eligible street segments")
    project = Transformer.from_crs(4326, cfg["analysis_crs"], always_xy=True)
    ids = sorted({n for edge in edges for n in edge})
    xs, ys = project.transform([graph.nodes[i]["x"] for i in ids], [graph.nodes[i]["y"] for i in ids])
    points = dict(zip(ids, zip(xs, ys, strict=True), strict=True))
    lines = [LineString([points[u], points[v]]) for u, v in sorted(edges) if points[u] != points[v]]
    faces = list(polygonize(unary_union(lines)))
    x, y = project.transform(cfg["center_lon"], cfg["center_lat"])
    inside = [p for p in faces if all(math.hypot(a-x, b-y) <= radius for a, b in p.exterior.coords)]
    inside.sort(key=lambda p: (-p.area, p.bounds))
    return inside, {"unique_segments": len(lines), "polygonized_faces": len(faces),
                    "excluded_by_core": len(faces) - len(inside), "retained": len(inside)}


def survey(city, limit=5):
    if type(limit) is not int or not 1 <= limit <= 15:
        raise ValueError("limit must be an integer from 1 to 15")
    folder, receipt = data.verify(city)
    graph, _, loaded = engine.load(city)
    if receipt != loaded:
        raise ValueError("Input changed after graph loading. Restart the server.")
    cfg, radius = data.city_config(city), data.recipe()["core_radius_m"]
    faces, totals = enclosures(graph, cfg, radius)
    metrics = [measure(p) for p in faces]
    to_geo = Transformer.from_crs(cfg["analysis_crs"], 4326, always_xy=True)
    examples = []
    for i, face in enumerate(faces[:limit]):
        point = face.representative_point()
        lon, lat = to_geo.transform(point.x, point.y)
        examples.append({"area_rank": i+1, "interior_lon_lat": [round(lon, 7), round(lat, 7)], **metrics[i]})
    return {
        "city": city, "analysis_crs": cfg["analysis_crs"], "core_radius_m": radius,
        "core_lon_lat": [cfg["center_lon"], cfg["center_lat"]], "street_types": list(STREETS),
        "manifest_sha256": data.sha(folder / "manifest.json"), "retrieved_at": receipt["retrieved_at"],
        "license": receipt["license"], "license_url": receipt["license_url"], "attribution": receipt["attribution"],
        **totals, "median_area_m2": round(median(p.area for p in faces), 4) if faces else None,
        "median_compactness": round(median(r["compactness"] for r in metrics), 8) if faces else None,
        "largest": examples, "formula": FORMULA,
        "limits": ("Exploratory faces of selected walking-network street centrelines. Crossings are planar. "
                   "Missing streets, grades and divided roads can split or merge faces. No cadastral status."),
    }
