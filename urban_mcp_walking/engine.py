"""Municipal recipes on OSMnx/NetworkX, with explicit distance accounting."""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
import csv
import hashlib
import importlib.metadata
import io
import json
import math
from pathlib import Path
import re
from threading import RLock

import geopandas as gpd
import networkx as nx
import osmnx as ox
from shapely.geometry import LineString, Point, mapping

from . import data, diagnostics, report

_CACHE_LOCK = RLock()


def token(value, label="run_id"):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", value):
        raise ValueError(f"{label} must be a simple alphanumeric identifier (max 64 characters)")
    return value


def positive(value, label, maximum):
    if not math.isfinite(value) or value <= 0 or value > maximum:
        raise ValueError(f"{label} must be finite, positive and at most {maximum}")


def load(city):
    # A plain lru_cache can execute the same cold miss concurrently. GraphML
    # deserialization is large enough to exhaust the sandbox when multiplied.
    with _CACHE_LOCK:
        return _load_cached(city)


@lru_cache(maxsize=2)
def _load_cached(city):
    base, manifest = data.verify(city)
    graph = ox.load_graphml(base / "network.graphml")
    if len(graph) != manifest["nodes"] or graph.number_of_edges() != manifest["edges"]:
        raise ValueError("Graph count mismatch")
    if str(graph.graph["crs"]).lower() != "epsg:4326" or graph.graph["city"] != city:
        raise ValueError("Graph CRS/city mismatch")
    if any(not math.isfinite(d.get("length", -1)) or d.get("length", -1) <= 0 for _, _, d in graph.edges(data=True)):
        raise ValueError("Every admitted edge needs a finite positive length")
    return graph, base, manifest


def graph_info(city):
    graph, _, manifest = load(city)
    return {"city": city, "nodes": len(graph), "edges": graph.number_of_edges(), "crs": str(graph.graph["crs"]),
            "weak_components": nx.number_weakly_connected_components(graph),
            "edge_attributes": sorted({k for _, _, d in graph.edges(data=True) for k in d}),
            "snapshot_manifest_sha256": data.sha(data.root() / "inputs" / city / "manifest.json"),
            "acquired_at": manifest["retrieved_at"], "model": graph.graph["snapshot_model"]}


def catalog(city, amenity="all", core_only=False):
    if amenity not in {"all", "school", "library"}:
        raise ValueError("amenity must be all, school or library")
    _, base, _ = load(city)
    cfg = data.city_config(city)
    features = gpd.read_file(base / "features.geojson")
    return feature_records(city, features, cfg, data.study_polygon(city), amenity, core_only)


def feature_records(city, features, cfg, boundary, amenity="all", core_only=False):
    """Use the same representative points and core test for each input source."""
    features = features.to_crs(cfg["analysis_crs"])
    core = gpd.GeoSeries([boundary], crs=4326).to_crs(cfg["analysis_crs"]).iloc[0]
    records = []
    # Iterating mixed rows can coerce a missing geometry to floating-point NaN.
    for (_, row), geometry in zip(features.iterrows(), features.geometry.array, strict=True):
        if geometry is None or geometry.is_empty or not geometry.is_valid:
            # Retain rejected records for an explicit quality denominator.
            point = None
        else:
            point = geometry.representative_point()
        inside = bool(point is not None and core.covers(point))
        kind = str(row.get("amenity", "unknown"))
        if (amenity != "all" and kind != amenity) or (core_only and not inside):
            continue
        location = gpd.GeoSeries([point], crs=cfg["analysis_crs"]).to_crs(4326).iloc[0] if point is not None else None
        def text(key, default=""):
            value = row.get(key)
            return str(value) if value is not None and not (isinstance(value, float) and math.isnan(value)) else default
        records.append({"feature_id": text("element") + "/" + text("id"), "name": text("name", "Unnamed mapped object"),
                        "amenity": kind, "access": text("access", "unknown"), "in_core": inside,
                        "geometry_type": geometry.geom_type if geometry is not None else None,
                        "longitude": location.x if location is not None else None, "latitude": location.y if location is not None else None})
    return {"city": city, "count": len(records), "features": sorted(records, key=lambda f: f["feature_id"]),
            "point_method": "Representative point in local projected CRS, then EPSG:4326; not a verified entrance"}


def snap(city, longitude, latitude):
    if not math.isfinite(longitude) or not math.isfinite(latitude) or not -180 <= longitude <= 180 or not -90 <= latitude <= 90:
        raise ValueError("longitude/latitude must be finite WGS84 coordinates")
    graph, _, _ = load(city)
    # Refuse remote locations instead of snapping arbitrary coordinates across the planet.
    if not data.study_polygon(city, buffered=True).covers(Point(longitude, latitude)):
        raise ValueError("coordinate is outside the buffered study area")
    node, distance = ox.distance.nearest_nodes(graph, X=longitude, Y=latitude, return_dist=True)
    limit = data.recipe()["max_snap_m"]
    return {"node": int(node), "distance_m": float(distance), "accepted": bool(distance <= limit), "max_snap_m": limit,
            "longitude": float(graph.nodes[node]["x"]), "latitude": float(graph.nodes[node]["y"])}


def prepare(city):
    with _CACHE_LOCK:
        return _prepare_cached(city)


@lru_cache(maxsize=2)
def _prepare_cached(city):
    features = catalog(city)["features"]
    buffered = data.study_polygon(city, buffered=True)
    graph, _, _ = load(city)
    origins, destinations, quality = connect_features(graph, features, buffered, data.recipe()["max_snap_m"])
    if not origins or not destinations:
        raise ValueError("The case needs nonempty core school objects and accepted library destinations")
    return origins, destinations, quality


def connect_features(graph, features, buffered, max_snap_m):
    """Attach connectors and retain rejection counts even for an empty selection."""
    counts = Counter(f["amenity"] for f in features)
    eligible = [f for f in features if f["longitude"] is not None and buffered.covers(Point(f["longitude"], f["latitude"]))]
    for feature in features:
        feature["snap"] = None
    if eligible:
        nodes, distances = ox.distance.nearest_nodes(graph, X=[f["longitude"] for f in eligible], Y=[f["latitude"] for f in eligible], return_dist=True)
        for feature, node, distance in zip(eligible, nodes, distances):
            feature["snap"] = {"node": int(node), "distance_m": float(distance), "accepted": bool(distance <= max_snap_m),
                               "max_snap_m": max_snap_m, "longitude": float(graph.nodes[node]["x"]), "latitude": float(graph.nodes[node]["y"])}
    origins = [f for f in features if f["amenity"] == "school" and f["in_core"]]
    destinations = [f for f in features if f["amenity"] == "library" and f["access"] not in {"no", "private"}]
    accepted_destinations = [f for f in destinations if f["snap"] and f["snap"]["accepted"]]
    return origins, accepted_destinations, {"mapped_features_by_amenity": dict(counts), "core_school_objects": len(origins),
            "buffer_library_objects": len(destinations), "accepted_library_objects": len(accepted_destinations),
            "library_objects_rejected_for_access": sum(f["amenity"] == "library" and f["access"] in {"no", "private"} for f in features),
            "school_objects_rejected_for_snap": sum(not f["snap"] or not f["snap"]["accepted"] for f in origins),
            "library_objects_rejected_for_snap": len(destinations) - len(accepted_destinations),
            "invalid_geometries": sum(f["longitude"] is None for f in features),
            "representative_points_outside_buffer": sum(f["longitude"] is not None and not buffered.covers(Point(f["longitude"], f["latitude"])) for f in features),
            "unknown_library_access": sum(f["access"] == "unknown" for f in accepted_destinations)}


def close_links(graph, closures):
    if len(closures) > 10:
        raise ValueError("At most ten link closures per scenario")
    result = graph.copy() if closures else graph
    removed = []
    for link in closures:
        if set(link) != {"u", "v"} or not isinstance(link["u"], int) or not isinstance(link["v"], int):
            raise ValueError("Each closure needs integer u and v node IDs")
        u, v = link["u"], link["v"]
        edges = [(a, b, k) for a, b in {(u, v), (v, u)} if graph.has_edge(a, b) for k in graph[a][b]]
        if not edges:
            raise ValueError("closure link does not exist in the input graph")
        for edge in edges:
            if result.has_edge(*edge):
                result.remove_edge(*edge)
                removed.append(list(edge))
    return result, removed


def keyed_route(graph, nodes):
    edges = []
    for u, v in zip(nodes[:-1], nodes[1:]):
        key = min(graph[u][v], key=lambda k: (graph[u][v][k]["length"], k))
        edge = graph[u][v][key]
        edges.append({"u": int(u), "v": int(v), "key": int(key), "length_m": float(edge["length"])})
    return edges


def solve(city, graph, origins, destinations, threshold_m, speed_kph):
    # Add destination connector costs to a virtual sink. This includes both
    # endpoint offsets in nearest-library selection instead of choosing by
    # network distance and adding offsets only after selection.
    sink = "urban-mcp-library-sink"
    augmented = graph.copy()
    by_node = {}
    for destination in destinations:
        node = destination["snap"]["node"]
        if node not in by_node or (destination["snap"]["distance_m"], destination["feature_id"]) < (by_node[node]["snap"]["distance_m"], by_node[node]["feature_id"]):
            by_node[node] = destination
    for node, destination in by_node.items():
        augmented.add_edge(node, sink, length=destination["snap"]["distance_m"])
    distances, paths = nx.single_source_dijkstra(augmented.reverse(copy=False), sink, weight="length")
    rows, routes = [], []
    for origin in origins:
        row = {"origin_id": origin["feature_id"], "origin_name": origin["name"], "status": "snap_rejected",
               "destination_id": None, "destination_name": None, "network_m": None, "origin_snap_m": origin["snap"]["distance_m"] if origin["snap"] else None,
               "destination_snap_m": None, "total_m": None, "estimated_minutes": None, "within_threshold": False}
        origin_snap = origin["snap"]
        if origin_snap and origin_snap["accepted"]:
            node = origin_snap["node"]
            row["status"] = "unreachable"
            if node in distances:
                nodes = list(reversed(paths[node]))[:-1]
                destination = by_node[nodes[-1]]
                edges = keyed_route(graph, nodes)
                length = sum(e["length_m"] for e in edges)
                total = length + origin_snap["distance_m"] + destination["snap"]["distance_m"]
                if not math.isclose(total, distances[node] + origin_snap["distance_m"], abs_tol=1e-6, rel_tol=0):
                    raise ValueError("Route edge accounting disagrees with the shortest-path solver")
                row.update(status="routed", destination_id=destination["feature_id"], destination_name=destination["name"],
                           network_m=length, destination_snap_m=destination["snap"]["distance_m"], total_m=total,
                           estimated_minutes=total / (speed_kph * 1000 / 60), within_threshold=total <= threshold_m)
                coordinates = [[graph.nodes[n]["x"], graph.nodes[n]["y"]] for n in nodes]
                # Zero-edge routes remain explicit point geometries.
                geometry = LineString(coordinates) if len(coordinates) > 1 else Point(coordinates[0])
                routes.append({"type": "Feature", "geometry": mapping(geometry), "properties": {"origin_id": origin["feature_id"],
                               "destination_id": destination["feature_id"], "network_m": length, "nodes": [int(n) for n in nodes], "edges": edges}})
        rows.append(row)
    return rows, routes


def scenario_limits(recipe, threshold_m, speed_kph):
    # The pinned input recipe describes its default scenario and must stay intact.
    distance = f"{recipe['threshold_m']:g} m"
    speed = f"{recipe['walking_speed_kph']:g} km/h"
    return [line.replace(distance, f"{threshold_m:g} m").replace(speed, f"{speed_kph:g} km/h")
            for line in recipe["limits"]]


def scenario_label(summary):
    label = "Hypothetical closure" if summary["closures"] else "Baseline"
    return f"{label} · {summary['threshold_m']:g} m inclusive · assumed {summary['walking_speed_kph']:g} km/h"


def link_labels(summary):
    return [f"{link['u']} ↔ {link['v']}" for link in summary["closures"]]


def analyze(city, run_id, threshold_m=1200.0, speed_kph=4.8, closures=None):
    token(run_id)
    recipe = data.recipe()
    positive(threshold_m, "threshold_m", recipe["network_buffer_m"] - recipe["max_snap_m"])
    positive(speed_kph, "speed_kph", 10)
    graph, _, manifest = load(city)
    source = {k: manifest[k] for k in ("attribution", "license", "license_url")}
    source["manifest_sha256"] = data.sha(data.root() / "inputs" / city / "manifest.json")
    return run_study(city, run_id, graph, prepare(city), closures or [], threshold_m, speed_kph,
                     recipe=recipe, name=data.city_config(city)["name"], graph_details=graph_info(city),
                     source=source, out=data.root() / "results" / city / run_id)


def run_study(city, run_id, graph, prepared, closures, threshold_m, speed_kph, *,
              recipe, name, graph_details, source, out, local=None):
    """Compute and export from explicit prepared inputs, without switching the historical city cache."""
    origins, destinations, quality = prepared
    scenario_graph, removed = close_links(graph, closures)
    rows, routes = solve(city, scenario_graph, origins, destinations, threshold_m, speed_kph)
    del scenario_graph
    change = None
    if closures:
        # A saved baseline may be absent or belong to another version of the study.
        before, original_routes = solve(city, graph, origins, destinations, threshold_m, speed_kph)
        change = diagnostics.compare_records(before, rows, original_routes, routes, closures, threshold_m)
    within = sum(r["within_threshold"] for r in rows)
    counts = Counter(r["status"] for r in rows)
    edges_used = Counter((min(e["u"], e["v"]), max(e["u"], e["v"])) for route in routes for e in route["properties"]["edges"])
    candidate = sorted(edges_used, key=lambda pair: (-edges_used[pair], pair))[0] if edges_used else None
    summary = {"city": city, "run_id": run_id, "question": "Mapped school objects in the central study disk with a modeled library route within an explicit distance threshold",
               "threshold_m": threshold_m, "walking_speed_kph": speed_kph, "core_radius_m": recipe["core_radius_m"],
               "network_buffer_m": recipe["network_buffer_m"], "denominator": "mapped OSM school objects whose representative point is in the study core",
               "origin_count": len(rows), "routed_count": counts["routed"], "within_threshold": within,
               "outside_threshold": counts["routed"] - within, "unreachable": counts["unreachable"], "snap_rejected": counts["snap_rejected"],
               "within_share_of_all_origins": within / len(rows), "quality": quality, "graph": graph_details,
               "closures": closures, "removed_directed_edges": removed,
               "suggested_closure": {"u": candidate[0], "v": candidate[1], "baseline_routes_using_link": edges_used[candidate]} if candidate else None,
               "source": source,
               "implementation_sha256": data.sha(Path(__file__)),
               "diagnostics_sha256": data.sha(Path(diagnostics.__file__)),
               "runtime": {name: importlib.metadata.version(name) for name in ["osmnx", "networkx", "fastmcp", "geopandas", "shapely", "pyproj"]},
               "limits": scenario_limits(recipe, threshold_m, speed_kph),
               "artifacts": ["summary.json", "accessibility.csv", "routes.geojson", "report.md"]}
    geojson = {"type": "FeatureCollection", "attribution": source["attribution"],
               "license": source["license_url"], "features": routes}
    if local is not None:
        identity = {key: local[key] for key in ("case", "kind", "manifest_sha256", "recipe_sha256", "product_qualified")}
        summary.update(identity, study=recipe, denominator="mapped school objects whose representative point is in the study core")
        summary["quality"] = {**quality, "input_connected_school_objects": quality["connected_school_objects"],
                              "connected_school_objects": counts["routed"]}
        summary["limits"] = [local["scope"], *local["warnings"], *summary["limits"]]
        geojson.update(identity)
        for row in rows:
            row.update(identity)
    narrative = report.markdown(name, summary, rows, destinations, scenario_label(summary), link_labels(summary), change)
    if out.exists():
        raise ValueError("run_id already exists; choose a new identifier to preserve evidence")
    out.mkdir(parents=True)
    with (out / "accessibility.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n" if local else "\r\n")
        writer.writeheader()
        writer.writerows(rows)
    data.dump(out / "routes.geojson", geojson)
    (out / "report.md").write_text(narrative, encoding="utf-8", newline="\n")
    if local is not None:
        summary["artifact_sha256"] = {k: data.sha(out / k) for k in summary["artifacts"] if k != "summary.json"}
    # Publish the summary last so readers cannot observe an unfinished run as complete.
    data.dump(out / "summary.json", summary)
    return summary


def artifact(city, run_id, name="summary.json", offset=0, limit=20000):
    data.city_config(city)
    token(run_id)
    if name not in {"summary.json", "accessibility.csv", "routes.geojson", "report.md", "map.png", "network.graphml"}:
        raise ValueError("artifact name is not allowed")
    return read_page(data.root() / "results" / city / run_id / name, offset, limit)


def read_page(path, offset, limit):
    """Page an already authorized file."""
    name = path.name
    if not isinstance(offset, int) or not isinstance(limit, int) or offset < 0 or not 1 <= limit <= 50000:
        raise ValueError("offset must be nonnegative and limit must be 1..50000")
    if name in {"map.png", "network.graphml"}:
        return {"name": name, "bytes": path.stat().st_size, "sha256": data.sha(path), "note": "Binary/bulk artifact remains in the mounted workspace"}
    content = path.read_text(encoding="utf-8")
    return {"name": name, "text": content[offset:offset+limit], "characters": len(content), "next_offset": offset + limit if len(content) > offset + limit else None,
            "sha256": data.sha(path)}


def validate_summary(summary, city, run_id, schools, side):
    """Reconcile a saved summary with the joined, independently parsed CSV rows."""
    counts = Counter(row[f"status_{side}"] for row in schools)
    within = sum(row[f"within_{side}"] for row in schools)
    expected = {
        "city": city, "run_id": run_id, "origin_count": len(schools),
        "routed_count": counts["routed"], "within_threshold": within,
        "outside_threshold": counts["routed"] - within,
        "unreachable": counts["unreachable"], "snap_rejected": counts["snap_rejected"],
        "within_share_of_all_origins": within / len(schools),
    }
    for key, value in expected.items():
        actual = summary.get(key)
        if type(actual) is not type(value) or actual != value:
            raise ValueError(f"Invalid {side} summary: {key} disagrees with the requested run or its rows")


def compare(city, baseline_id, scenario_id):
    data.city_config(city)
    root = data.root() / "results" / city
    return compare_runs(city, root / token(baseline_id), root / token(scenario_id))


def compare_runs(city, baseline_folder, scenario_folder):
    """Compare authorized run folders in full, independently of presentation page size."""
    baseline_id, scenario_id = baseline_folder.name, scenario_folder.name
    baseline, scenario = (json.loads((folder / "summary.json").read_text(encoding="utf-8"))
                          for folder in (baseline_folder, scenario_folder))
    if baseline["closures"] or not scenario["closures"]:
        raise ValueError("Compare an unmodified baseline with a declared closure scenario")
    if any(baseline.get(key) != scenario.get(key) for key in ["threshold_m", "walking_speed_kph", "source", "implementation_sha256", "diagnostics_sha256", "runtime"]):
        raise ValueError("Scenario inputs, method, speed and threshold must match baseline")
    def read(folder):
        # Internal allowlisted artifacts are read in full. MCP presentation
        # paging must not silently truncate the comparison's denominator.
        with (folder / "accessibility.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        routes = json.loads((folder / "routes.geojson").read_text(encoding="utf-8"))["features"]
        return rows, routes
    before, before_routes = read(baseline_folder)
    after, after_routes = read(scenario_folder)
    details = diagnostics.compare_records(before, after, before_routes, after_routes, scenario["closures"], baseline["threshold_m"])
    validate_summary(baseline, city, baseline_id, details["schools"], "before")
    validate_summary(scenario, city, scenario_id, details["schools"], "after")
    return {"city": city, "baseline_id": baseline_id, "scenario_id": scenario_id,
            "within_before": baseline["within_threshold"], "within_after": scenario["within_threshold"],
            **details, "removed_directed_edges": scenario["removed_directed_edges"],
            "interpretation": "Hypothetical removal of both directions and every parallel edge for each node pair; not an observed closure"}


def route(city, origin_id, destination_id, k=1, closed_links=None):
    if not 1 <= k <= 3:
        raise ValueError("k must be 1..3")
    graph, _, _ = load(city)
    links = diagnostics.normalize_links([] if closed_links is None else closed_links)
    if any(not graph.has_edge(link["u"], link["v"]) and not graph.has_edge(link["v"], link["u"]) for link in links):
        raise ValueError("closed link does not exist in the input graph")
    features = {f["feature_id"]: f for f in catalog(city)["features"]}
    if origin_id not in features or destination_id not in features:
        raise ValueError("Unknown feature_id; inspect the feature catalog")
    a, b = features[origin_id], features[destination_id]
    start, end = snap(city, a["longitude"], a["latitude"]), snap(city, b["longitude"], b["latitude"])
    if not start["accepted"] or not end["accepted"]:
        raise ValueError("Route endpoint exceeds max_snap_m")
    try:
        paths = list(ox.routing.k_shortest_paths(graph, start["node"], end["node"], k, weight="length")) if k > 1 else [nx.shortest_path(graph, start["node"], end["node"], weight="length")]
    except nx.NetworkXNoPath:
        return {"city": city, "status": "unreachable", **diagnostics.annotate_paths([], links)}
    results = []
    for nodes in paths:
        edges = keyed_route(graph, nodes)
        network = sum(e["length_m"] for e in edges)
        results.append({"nodes": [int(n) for n in nodes], "edges": edges, "network_m": network,
                        "origin_snap_m": start["distance_m"], "destination_snap_m": end["distance_m"], "total_m": network + start["distance_m"] + end["distance_m"]})
    return {"city": city, "status": "routed", **diagnostics.annotate_paths(results, links)}


def network_stats(city):
    graph, _, _ = load(city)
    bearing = ox.bearing.add_edge_bearings(graph.copy())
    return {"city": city, "nodes": len(graph), "directed_edges": graph.number_of_edges(),
            "weak_components": nx.number_weakly_connected_components(graph),
            "largest_weak_component_nodes": len(max(nx.weakly_connected_components(graph), key=len)),
            "orientation_entropy_nats": float(ox.bearing.orientation_entropy(bearing)),
            "directed_length_sum_m": sum(d["length"] for _, _, d in graph.edges(data=True)),
            "caution": "Unsimplified graph; nodes include shape points. Directed length counts reciprocal walking edges. These are not unique street lengths or intersection counts."}


def isochrone(city, longitude, latitude, budget_m=1200.0, sample_limit=20):
    positive(budget_m, "budget_m", 1800)
    if not 1 <= sample_limit <= 100:
        raise ValueError("sample_limit must be 1..100")
    graph, _, _ = load(city)
    nearest = snap(city, longitude, latitude)
    if not nearest["accepted"]:
        raise ValueError("Origin exceeds max_snap_m")
    remaining = budget_m - nearest["distance_m"]
    distances = nx.single_source_dijkstra_path_length(graph, nearest["node"], cutoff=remaining, weight="length") if remaining >= 0 else {}
    return {"city": city, "budget_m": budget_m, "origin_snap_m": nearest["distance_m"], "reachable_nodes": len(distances),
            "max_total_m": max(distances.values()) + nearest["distance_m"] if distances else None,
            "sample_node_ids": sorted(int(n) for n in distances)[:sample_limit],
            "interpretation": "Reachable graph nodes after subtracting the origin connector. Not a coverage polygon, resident estimate or continuous-edge isochrone."}


def export_graph(city, run_id):
    token(run_id)
    graph, _, _ = load(city)
    out = data.root() / "results" / city / run_id
    out.mkdir(parents=True, exist_ok=True)
    path = out / "network.graphml"
    if path.exists():
        raise ValueError("Graph export already exists")
    ox.save_graphml(graph, path)
    return artifact(city, run_id, "network.graphml")


def render(city, run_id):
    token(run_id)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.lines import Line2D
    graph, base, _ = load(city)
    folder = data.root() / "results" / city / run_id
    path = folder / "map.png"
    if path.exists():
        raise ValueError("Map already exists")
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    if summary["source"]["manifest_sha256"] != data.sha(base / "manifest.json"):
        raise ValueError("Map inputs differ from the run manifest")
    route_features = json.loads((folder / "routes.geojson").read_text(encoding="utf-8"))["features"]
    with (folder / "accessibility.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    states = diagnostics.compare_records(rows, rows, route_features, route_features,
                                         summary["closures"], summary["threshold_m"])["schools"]
    validate_summary(summary, city, run_id, states, "after")
    origins, destinations, _ = prepare(city)
    if {s["origin_id"] for s in states} != {f["feature_id"] for f in origins}:
        raise ValueError("Map origins differ from the run")
    status = {s["origin_id"]: ("within" if s["within_after"] else "outside")
              if s["status_after"] == "routed" else s["status_after"] for s in states}
    cfg = data.city_config(city)
    nodes = gpd.GeoDataFrame({"node": list(graph.nodes)}, geometry=[Point(d["x"], d["y"]) for _, d in graph.nodes(data=True)], crs=4326).to_crs(cfg["analysis_crs"])
    xy = {int(row.node): (row.geometry.x, row.geometry.y) for row in nodes.itertuples()}
    fig, ax = plt.subplots(figsize=(10, 12))
    fig.subplots_adjust(left=0.11, right=0.97, bottom=0.23, top=0.92)
    ax.add_collection(LineCollection([[xy[u], xy[v]] for u, v in graph.edges()], colors="#d3d9de", linewidths=0.35))
    for feature in route_features:
        points = [xy[n] for n in feature["properties"]["nodes"]]
        if len(points) > 1:
            ax.plot(*zip(*points), color="#3c797c", linewidth=1.35, alpha=0.85)
    core = gpd.GeoSeries([data.study_polygon(city)], crs=4326).to_crs(cfg["analysis_crs"])
    core.boundary.plot(ax=ax, color="#706556", linewidth=1.25, linestyle="--")
    handles = []
    for key, label, color, marker in [("within", "Within limit", "#006658", "o"),
                                       ("outside", "Beyond limit", "#c96300", "D"),
                                       ("unreachable", "No route", "#712374", "X"),
                                       ("snap_rejected", "Connector rejected", "#555555", "s"),
                                       ("library", "Eligible libraries", "#193f87", "^")]:
        features = destinations if key == "library" else [f for f in origins if status[f["feature_id"]] == key]
        if not features:
            continue
        points = gpd.GeoSeries([Point(f["longitude"], f["latitude"]) for f in features], crs=4326).to_crs(cfg["analysis_crs"])
        ax.scatter(points.x, points.y, color=color, edgecolors="white", linewidths=0.65, marker=marker,
                   s=40 if key == "within" else 64, zorder=4 if key == "library" else 5)
        handles.append(Line2D([], [], color=color, marker=marker, linestyle="", markersize=7,
                              label=f"{label} ({len(features)})"))
    handles.extend([Line2D([], [], color="#3c797c", label="Modeled route"),
                    Line2D([], [], color="#706556", linestyle="--", label="Study core")])
    if summary["closures"]:
        segments = [[xy[link["u"]], xy[link["v"]]] for link in summary["closures"]]
        ax.add_collection(LineCollection(segments, colors="#ba1941", linewidths=3, zorder=5))
        # A short unsimplified edge can be smaller than a pixel at city scale.
        for start, end in segments:
            center = [(a + b) / 2 for a, b in zip(start, end)]
            ax.scatter(*center, s=230, facecolors="none", edgecolors="#ba1941", linewidths=2, zorder=6)
        handles.append(Line2D([], [], color="#ba1941", marker="o", markerfacecolor="none",
                              markeredgewidth=2, linewidth=2, label="Hypothetical closure"))
    ax.autoscale()
    ax.set_aspect("equal")
    links = link_labels(summary)
    ax.ticklabel_format(style="plain", useOffset=False)
    ax.tick_params(labelsize=9, colors="#445769")
    for spine in ax.spines.values():
        spine.set_color("#adb9be")
    ax.set_title(f"{cfg['name']} · Walking from schools to libraries", loc="left", color="#19334b",
                 fontsize=17, fontweight="bold", pad=43)
    ax.text(0, 1.039, scenario_label(summary), transform=ax.transAxes, fontsize=11, color="#19334b")
    ax.text(0, 1.012, f"{summary['within_threshold']} of {summary['origin_count']} mapped school objects within the limit"
            f"   /   Study radius {summary['core_radius_m']:g} m", transform=ax.transAxes, fontsize=10)
    ax.set_xlabel("Easting (m) · " + cfg["analysis_crs"])
    ax.set_ylabel("Northing (m)")
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.078), ncol=3,
              frameon=False, fontsize=9, borderaxespad=0)
    footer = ["Closed node pairs · " + "  /  ".join(links[i:i + 2]) for i in range(0, len(links), 2)]
    footer.extend([f"Public access unknown for {summary['quality']['unknown_library_access']} of {len(destinations)} eligible libraries."
                   " Points may overlap.",
                   "Connectors, entrances and wheelchair access have not been verified in the field.",
                   "© OpenStreetMap contributors · ODbL-1.0 · openstreetmap.org/copyright"])
    ax.text(0, -0.19, "\n".join(footer), transform=ax.transAxes, va="top", fontsize=9,
            linespacing=1.45, color="#344b5e")
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)
    return artifact(city, run_id, "map.png")
