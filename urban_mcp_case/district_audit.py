"""Audit Helsinki's strict district join against an independent point-in-polygon test."""
from collections import Counter
from fractions import Fraction
import hashlib
from itertools import pairwise
import json


def _xy(value):
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or any(type(n) not in (int, float) for n in value)
            or not (-180 <= value[0] <= 180 and -90 <= value[1] <= 90)):
        raise ValueError("Expected a finite longitude, latitude pair")
    return tuple(value)


def _polygon(rings):
    if not rings:
        raise ValueError("Expected a polygon exterior")
    checked = []
    for ring in rings:
        vertices = [_xy(point) for point in ring]
        if len(vertices) < 4 or vertices[0] != vertices[-1]:
            raise ValueError("Expected a closed ring")
        checked.append(vertices)
    xs, ys = zip(*checked[0])
    return (min(xs), min(ys), max(xs), max(ys)), checked


def compile_districts(geometries):
    """Use the original coordinates of polygons already validated during preparation."""
    districts = {}
    for key, geom in sorted(geometries.items()):
        kind = geom.get("type")
        if kind not in ("Polygon", "MultiPolygon") or not geom.get("coordinates"):
            raise ValueError("Expected Polygon or MultiPolygon boundaries")
        parts = geom["coordinates"]
        districts[key] = [_polygon(part) for part in ([parts] if kind == "Polygon" else parts)]
    return districts


def _ring(x, y, vertices):
    """Horizontal ray with half-open crossings. Return -1 outside, 0 on edge, 1 inside."""
    inside = False
    for (ax, ay), (bx, by) in pairwise(vertices):
        if ay > by:
            ax, ay, bx, by = bx, by, ax, ay
        if y < ay or y > by or (x > ax and x > bx):
            continue
        if ay == by:
            if min(ax, bx) <= x:
                return 0
            continue
        # Exact orientation of the parsed numbers. No buffer, snapping or epsilon.
        if x >= min(ax, bx):
            side = ((Fraction(bx) - Fraction(ax)) * (Fraction(y) - Fraction(ay))
                    - (Fraction(by) - Fraction(ay)) * (Fraction(x) - Fraction(ax)))
            if side == 0:
                return 0
            if side < 0:
                continue
        if y < by:
            inside = not inside
    return 1 if inside else -1


def _part(x, y, box, rings):
    west, south, east, north = box
    if not (west <= x <= east and south <= y <= north):
        return -1
    outer = _ring(x, y, rings[0])
    if outer != 1:
        return outer
    for hole in rings[1:]:
        relation = _ring(x, y, hole)
        if relation >= 0:
            return -relation
    return 1


def locate(point, districts):
    """Return strict interiors and boundary contacts as separate sets of district IDs."""
    x, y = _xy(point)
    interiors, boundaries = [], []
    for key, parts in districts.items():
        relation = max(_part(x, y, box, rings) for box, rings in parts)
        if relation == 1:
            interiors.append(key)
        elif relation == 0:
            boundaries.append(key)
    return interiors, boundaries


def summarize(districts, points):
    """Check each stored assignment before counting. Never break ties by row order."""
    stored, audited, contacts = Counter(), Counter(), Counter()
    classes = Counter()
    seen = set()
    trace = hashlib.sha256()
    examples = []
    for unit_id, point, assigned in sorted(points, key=lambda row: row[0]):
        if unit_id in seen or (assigned and assigned not in districts):
            raise ValueError("Duplicate unit or unknown prepared district")
        seen.add(unit_id)
        interiors, edges = locate(point, districts)
        district = interiors[0] if len(interiors) == 1 else ""
        if district:
            audited[district] += 1
        elif interiors:
            classes["multiple_interiors"] += 1
        elif edges:
            classes["boundary_only"] += 1
        else:
            classes["outside"] += 1
        if assigned:
            stored[assigned] += 1
        contacts.update(edges)
        classes["touches_boundary"] += bool(edges)
        classes["mismatch_count"] += assigned != district
        row = [unit_id, assigned, interiors, edges]
        trace.update((json.dumps(row, separators=(",", ":")) + "\n").encode())
        if not district or edges or assigned != district:
            classes["flagged"] += 1
            if len(examples) < 40:
                examples.append({"unit_id": unit_id, "prepared": assigned or None,
                                 "interior_ids": interiors, "boundary_ids": edges})
    return {
        "selected_point_units": len(seen), "assigned_point_units": sum(audited.values()),
        "outside": classes["outside"], "boundary_only": classes["boundary_only"],
        "multiple_interiors": classes["multiple_interiors"], "touches_boundary": classes["touches_boundary"],
        "mismatch_count": classes["mismatch_count"], "assignments_sha256": trace.hexdigest(),
        "flagged": classes["flagged"], "examples": examples, "examples_truncated": classes["flagged"] > len(examples),
        "districts": [{"district_id": key, "prepared_count": stored[key], "audited_count": audited[key],
                       "boundary_hits": contacts[key]} for key in districts],
    }


def audit(service_ids=None):
    """Read the active source and verified preparation without writing an inventory."""
    from urban_mcp_case import analysis, sources

    source, receipt = sources.active_folder()
    folder, quality = analysis._verified_preparation(source, receipt)
    ids = service_ids or []
    valid = {row["id"] for row in sources.rows_for(source, receipt, "services")}
    if any(type(i) is not int or i not in valid for i in ids) or len(set(ids)) > 100:
        raise ValueError("Choose at most 100 existing numeric IDs from service_catalog")
    chosen = set(ids)
    raw = sources.rows_for(source, receipt, "districts")
    boundaries = compile_districts({str(row["origin_id"]): row["boundary"] for row in raw})
    if len(boundaries) != len(raw) or len(boundaries) != quality["districts"]:
        raise ValueError("Unexpected district identities")
    features = json.loads((folder / "units.geojson").read_bytes())["features"]
    assignments = {f["properties"]["unit_id"]: f["properties"].get("district_id") or "" for f in features}
    rejected = {r["unit_id"] for r in json.loads((folder / "rejected.json").read_bytes())}
    rows = sources.rows_for(source, receipt, "units")
    if (len(assignments) != len(features) or len(assignments) != quality["valid_point_units"]
            or len(rejected) != quality["rejected_units"] or len(rows) != len(assignments) + len(rejected)
            or rejected.intersection(assignments) or {u["id"] for u in rows} != rejected.union(assignments)):
        raise ValueError("Source and prepared unit identities differ")
    points = []
    for unit in rows:
        key = unit["id"]
        if key in rejected or (chosen and chosen.isdisjoint(map(int, unit.get("services", [])))):
            continue
        if unit["location"]["type"] != "Point":
            raise ValueError("Expected an admitted point")
        points.append((key, unit["location"]["coordinates"], assignments[key]))
    return {
        "case": sources.recipe()["id"], "snapshot": receipt["snapshot"], "selected_service_ids": sorted(chosen),
        "assignment_crs": "EPSG:4326", "axis_order": "longitude, latitude",
        "predicate": "unique strict interior", "method": "ray crossing on source coordinates",
        "registry_units": len(rows), "excluded_before_filter": len(rejected),
        "limits": "Boundary contacts are reported separately. No nearest district, service access or capacity inferred.",
        **summarize(boundaries, points),
    }
