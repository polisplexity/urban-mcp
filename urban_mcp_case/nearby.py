"""Read-only radius queries on the verified Helsinki point inventory."""
from __future__ import annotations

import json
import math


def validate(longitude, latitude, service_ids, radius_m, limit):
    for value, bound in ((longitude, 180), (latitude, 90)):
        if type(value) not in (int, float) or not -bound <= value <= bound:
            raise ValueError("Expected finite WGS84 longitude, latitude")
    if not isinstance(service_ids, list) or not 1 <= len(service_ids) <= 10 or any(
            type(i) is not int or i <= 0 for i in service_ids):
        raise ValueError("Use 1 to 10 positive integer service IDs from service_catalog")
    if type(radius_m) is not int or not 1 <= radius_m <= 10000:
        raise ValueError("radius_m must be an integer from 1 to 10000")
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("limit must be an integer from 1 to 20")
    return sorted(set(service_ids))


def rank(origin, candidates, radius_m, limit):
    """Filter and order before display rounding. Each row represents one unit."""
    hits = []
    for x, y, unit in candidates:
        distance = math.hypot(x - origin[0], y - origin[1])
        if distance <= radius_m:
            hits.append((distance, unit["unit_id"], unit))
    hits.sort(key=lambda hit: hit[:2])
    return {
        "within_radius": len(hits),
        "truncated": len(hits) > limit,
        "results": [dict(unit, distance_m=round(distance, 3))
                    for distance, _, unit in hits[:limit]],
    }


def search(longitude, latitude, service_ids, radius_m=1000, limit=10):
    import geopandas as gpd
    from pyproj import Transformer
    from pyproj.exceptions import ProjError

    from urban_mcp_case import analysis, sources

    ids = validate(longitude, latitude, service_ids, radius_m, limit)
    source, receipt = sources.active_folder()
    folder, quality = analysis._verified_preparation(source, receipt)
    catalog = {s["id"]: s["name"] for s in json.loads((folder / "services.json").read_bytes())}
    if not set(ids) <= catalog.keys():
        raise ValueError("Unknown service ID. Check service_catalog for this snapshot")
    districts = gpd.read_file(folder / "districts_metric.gpkg")
    points = gpd.read_file(folder / "units_metric.gpkg")
    if any(layer.crs is None or layer.crs.to_epsg() != 3067 for layer in (districts, points)):
        raise ValueError("Expected prepared metric layers in EPSG:3067")
    try:
        x, y = Transformer.from_crs(4326, 3067, always_xy=True).transform(longitude, latitude, errcheck=True)
    except ProjError as exc:
        raise ValueError("Cannot project this origin to EPSG:3067") from exc
    left, bottom, right, top = districts.total_bounds
    if not (left <= x <= right and bottom <= y <= top):
        raise ValueError("Origin outside Helsinki district bounds. Use longitude, latitude")

    wanted = set(ids)
    selected = {u["id"]: u for u in sources.rows_for(source, receipt, "units")
                if wanted.intersection(u.get("services", []))}
    rejected = {u["unit_id"] for u in json.loads((folder / "rejected.json").read_bytes())}
    usable = selected.keys() - rejected
    subset = points[points.unit_id.isin(usable)]
    if set(subset.unit_id) != usable or len(subset) != len(usable):
        raise ValueError("Registry and prepared point IDs disagree")

    def candidates():
        for row in subset.itertuples():
            unit = selected[row.unit_id]
            lon, lat = unit["location"]["coordinates"][:2]
            yield row.geometry.x, row.geometry.y, {
                "unit_id": row.unit_id, "name": row.name,
                "matched_service_ids": sorted(wanted.intersection(unit["services"])),
                "district_id": row.district_id or None, "longitude": lon, "latitude": lat,
            }

    return {
        "snapshot": receipt["snapshot"],
        "source_manifest_sha256": quality["preparation_inputs"]["harvest_sha256"],
        "origin": {"longitude": longitude, "latitude": latitude, "crs": "EPSG:4326"},
        "distance_crs": "EPSG:3067", "radius_m": radius_m, "limit": limit,
        "services": [{"id": i, "name": catalog[i].get("en") or catalog[i].get("fi")} for i in ids],
        "selected_registry_units": len(selected), "selected_point_units": len(usable),
        "excluded_without_point": len(selected) - len(usable),
        **rank((x, y), candidates(), radius_m, limit),
        "limits": "Straight-line distance to registered points only. No routes, opening hours, capacity or access assessment.",
    }
