"""Reproduce the published Celaya corridor and, with its graph, reroute one edge."""

import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path

from pyproj import Transformer


ASSET_SHA256 = "9b851c1f6db2cb6c8315f7175e339c709aa4d8f7b2a718e3fded1b5187ef42b0"
ORIGINS = {"Central de Autobuses": 2374444171, "Madero × Obregón": 1974202530}
DESTINATION = 1973969810
CLOSURE = (1973969800, 1974203718)
WALKABLE = {
    "residential", "tertiary", "secondary", "primary", "pedestrian", "footway",
    "unclassified", "living_street", "path",
}
FOOT_ACCESS = {"yes", "designated", "permissive", "official"}
PROJECT = Transformer.from_crs(4326, 32614, always_xy=True).transform


def require(condition, message):
    if not condition:
        raise ValueError(message)


def crosses_edge(path, edge):
    forward, reverse = tuple(edge), tuple(reversed(edge))
    return any(pair in (forward, reverse) for pair in zip(path, path[1:]))


def load_graph(path):
    import networkx as nx

    raw = path.read_bytes()
    if raw.startswith(b"\x1f\x8b"):
        raw = gzip.decompress(raw)
    source = json.loads(raw)
    coords = {}
    projected = {}
    graph = nx.Graph()
    for way in source["elements"]:
        nodes = way["nodes"]
        for node, point in zip(nodes, way["geometry"], strict=True):
            coordinate = [point["lon"], point["lat"]]
            require(node not in coords or coords[node] == coordinate, f"Conflicting node {node}")
            coords[node] = coordinate
            projected[node] = PROJECT(*coordinate)
        tags = way["tags"]
        if (
            tags.get("railway") == "rail"
            or tags.get("highway") not in WALKABLE
            or tags.get("foot", tags.get("access", "yes")) not in FOOT_ACCESS
            or tags.get("area") == "yes"
            or tags.get("sidewalk") == "no"
            or tags.get("name", "").lower().startswith(("privada", "cerrada"))
        ):
            continue
        for a, b in zip(nodes, nodes[1:]):
            graph.add_edge(a, b, meters=math.dist(projected[a], projected[b]))
    return graph, coords


def verify_graph(network_path, routes, closure):
    import networkx as nx

    graph, coords = load_graph(network_path)
    require([coords[node] for node in CLOSURE] == closure, "Different closure coordinates")
    closed = graph.copy()
    closed.remove_edge(*CLOSURE)
    require(closed.number_of_edges() == graph.number_of_edges() - 1, "Expected one removed edge")
    for origin, pair in zip(ORIGINS.values(), routes, strict=True):
        for network, route in zip((graph, closed), pair, strict=True):
            path = nx.shortest_path(network, origin, DESTINATION, weight="meters")
            meters = nx.path_weight(network, path, weight="meters")
            require(round(meters, 2) == route["m"], f"Different shortest distance from {origin}")
            require([coords[node] for node in path] == route["coords"], f"Different path from {origin}")
    return {"nodes": len(graph), "edges": graph.number_of_edges(), "removed_edges": 1}


def check(asset_path, network_path=None):
    data = asset_path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == ASSET_SHA256, "Unexpected public data.js SHA-256")
    asset = json.loads(data.decode("utf-8").strip().removeprefix("const celaya=").removesuffix(";"))
    closure = asset["closed"]
    routes = asset["routes"]
    destination = [-100.8129799, 20.5318432]
    rows = {}
    for name, pair in zip(ORIGINS, routes, strict=True):
        base, detour = pair
        require(base["coords"][0] == detour["coords"][0], f"Different origins for {name}")
        for route, edge_expected in ((base, True), (detour, False)):
            coords = route["coords"]
            require(coords[-1] == destination, f"Different destination for {name}")
            projected = [PROJECT(*point) for point in coords]
            length = sum(math.dist(a, b) for a, b in zip(projected, projected[1:]))
            require(round(length, 2) == route["m"], f"Projected length differs for {name}")
            require(crosses_edge(coords, closure) == edge_expected, f"Unexpected closure use for {name}")
        base_m, detour_m = base["m"], detour["m"]
        require(detour_m > base_m, f"Expected a longer detour for {name}")
        rows[name] = {
            "baseline_m": base_m, "detour_m": detour_m, "added_m": round(detour_m - base_m, 2),
            "baseline_min": round(base_m * 0.015, 1), "detour_min": round(detour_m * 0.015, 1),
            "added_min": round((detour_m - base_m) * 0.015, 1),
        }
    return {
        "credit": asset["credit"],
        "speed_km_h": 4,
        "closure_m": round(math.dist(*(PROJECT(*p) for p in closure)), 2),
        "routes": rows,
        "rerouting": verify_graph(network_path, routes, closure) if network_path else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_js", type=Path)
    parser.add_argument("--network", type=Path, help="Overpass JSON or gzip-compressed JSON")
    args = parser.parse_args()
    print(json.dumps(check(args.data_js, args.network), indent=2, ensure_ascii=False))
