"""Native oracles plus every exposed operation over a real MCP subprocess."""
from __future__ import annotations

import asyncio
import csv
import gc
import json
import math
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import networkx as nx
import numpy as np
import osmnx as ox
from pydantic import AnyUrl

from pyproj import Transformer

from . import blocks, counts, data, engine


def payload(result):
    value = result.structuredContent
    if value is None:
        value = json.loads(next(c.text for c in result.content if hasattr(c, "text")))
    return value["result"] if isinstance(value, dict) and set(value) == {"result"} else value


def check_report(check, text, before, after, destinations):
    """Reconstruct the displayed OSM school rows directly from the two CSV exports."""
    unknown = {d["feature_id"] for d in destinations if d["access"] == "unknown"}

    def library(row):
        key = row["destination_id"]
        return (key or "—") + (" ?" if key in unknown else "")

    def distance(row):
        return f"{float(row['total_m']):.2f}" if row["total_m"] else "—"

    def state(row):
        if row["status"] != "routed":
            return row["status"].replace("_", " ")
        return "within" if row["within_threshold"] == "True" else "outside"

    expected = []
    for key, a in before.items():
        if after is None:
            expected.append([key, library(a), distance(a), state(a)])
        else:
            b = after[key]
            delta = float(b["total_m"]) - float(a["total_m"]) if a["total_m"] and b["total_m"] else None
            extra = "—" if delta is None else f"{max(0, delta):.2f}"
            expected.append([key, distance(a), distance(b), extra, library(a), library(b), state(a) + " → " + state(b)])
    ledger = text.partition("## School records")[2].split("## Scope and sources")[0]
    actual = [line[2:-2].split(" | ") for line in ledger.splitlines() if line.startswith("| ")][2:]
    check("report school IDs, states, distances and library access agree with CSV and input tags",
          sorted(actual) == sorted(expected) and "no independent field verification" in text
          and f"{len(unknown)} of {len(destinations)} eligible library objects" in text,
          {"school_rows": len(actual), "closure": after is not None, "unknown_access": len(unknown)})


def check_closure_coverage(check, before, after, comparison):
    """Use CSV origin sets as the oracle, including when a closure disconnects a route."""
    schools = comparison["schools"]
    same_origins = before.keys() == after.keys() and sorted(r["origin_id"] for r in schools) == sorted(before)
    check("comparison preserves each origin exactly once", same_origins)
    if not same_origins:
        return
    covered_before = {k for k, r in before.items() if r["within_threshold"] == "True"}
    covered_after = {k for k, r in after.items() if r["within_threshold"] == "True"}
    isolated_before = {k for k, r in before.items() if r["status"] == "unreachable"}
    isolated_after = {k for k, r in after.items() if r["status"] == "unreachable"}
    crossed = {k for k, r in before.items() if r["status"] == after[k]["status"] == "routed"
               and r["within_threshold"] != after[k]["within_threshold"]}
    disconnected = isolated_after - isolated_before
    lost = covered_before - covered_after
    check("closure cannot increase threshold coverage", covered_after <= covered_before)
    still_isolated = [r["origin_id"] for r in schools if r["threshold_transition"] == "unreachable_to_unreachable"]
    check("unchanged unreachable objects remain explicit",
          isolated_before <= isolated_after and sorted(isolated_before) == sorted(still_isolated))
    check("finite threshold crossings match CSV IDs", comparison["crossed_threshold_origin_ids"] == sorted(crossed))
    check("newly unreachable origins match CSV IDs", comparison["newly_unreachable_origin_ids"] == sorted(disconnected))
    # An origin outside the threshold can lose its route without losing coverage.
    check("coverage losses equal finite crossings plus previously covered disconnections",
          comparison["left_threshold_coverage_origin_ids"] == sorted(lost)
          and lost == crossed | (covered_before & disconnected)
          and comparison["within_before"] == len(covered_before)
          and comparison["within_after"] == len(covered_after)
          and comparison["within_before"] - comparison["within_after"] == len(lost))


# These exact IDs and effects are observations of the November snapshots only.
REFERENCE_CASES = {
    "helsinki": {"crossings": ["node/8862204483", "node/8862204485", "way/1038696462",
                                "way/38192458", "way/592362656"],
                 "affected": 11, "route_origin": "node/1017984829"},
    "amsterdam": {"crossings": [], "affected": 5, "route_origin": "node/2741066971"},
}


def closure_diagnostic_origin(city, baseline_rows, baseline_routes, link):
    """Select a baseline user of the physical link, keeping published subjects fixed."""
    pair = {link["u"], link["v"]}
    users = {origin for origin, edges in baseline_routes.items()
             if any({edge["u"], edge["v"]} == pair for edge in edges)}
    if not users:
        raise ValueError("No baseline route uses the selected closure link")
    if city in REFERENCE_CASES:
        origin = REFERENCE_CASES[city]["route_origin"]
        if origin not in users:
            raise ValueError("The pinned diagnostic origin does not use the selected closure link")
    else:
        origin = min(users)
    row = baseline_rows.get(origin)
    if not row or row["status"] != "routed" or not row.get("destination_id"):
        raise ValueError("The diagnostic origin has no routed baseline destination")
    return origin


def check_reference_closure(check, city, comparison, result_dir):
    reference = REFERENCE_CASES[city]
    check("pinned two-city threshold-identity regression",
          comparison["crossed_threshold_origin_ids"] == reference["crossings"], reference["crossings"])
    check("pinned affected and disconnected counts", comparison["affected_count"] == reference["affected"]
          and comparison["transition_counts"].get("unreachable_to_unreachable") == 2
          and not comparison["newly_unreachable_origin_ids"])
    if city == "helsinki":
        indexed = {r["origin_id"]: r for r in comparison["schools"]}
        check("large detour remains within while smaller detour crosses", not indexed["way/37295003"]["crossed_threshold"] and indexed["way/592362656"]["crossed_threshold"] and indexed["way/37295003"]["extra_distance_m"] > indexed["way/592362656"]["extra_distance_m"])
    for label, run_key in [("baseline", "baseline_id"), ("closure", "scenario_id")]:
        check(f"{label} CSV is unchanged from the first admitted experiment",
              data.sha(result_dir / comparison[run_key] / "accessibility.csv") ==
              data.sha(data.CASE / "evidence" / city / f"{label}.csv"))


def graphml_round_trip(graph, path, receipt):
    """Bind the exported file to its MCP receipt and compare without full edge sets."""
    if (receipt.get("name") != path.name or receipt.get("bytes") != path.stat().st_size
            or receipt.get("sha256") != data.sha(path)):
        raise ValueError("GraphML export differs from the MCP receipt")
    reloaded = ox.load_graphml(path)
    # Equal counts and inclusion cover isolated nodes and extra parallel edges.
    return (len(reloaded) == len(graph) and all(node in reloaded for node in graph)
            and reloaded.number_of_edges() == graph.number_of_edges()
            and all(reloaded.has_edge(u, v, key) and reloaded[u][v][key].get("length") == attrs["length"]
                    for u, v, key, attrs in graph.edges(keys=True, data=True)))


def check_count_sites(plan, rows, paths, graph):
    """Reconstruct marginal coverage from the native accessibility CSV and keyed paths."""
    eligible = {key for key, row in rows.items() if row["within_threshold"] == "True"}
    pairs = {}
    for key in eligible:
        for edge in paths[key]:
            pair = tuple(sorted((edge["u"], edge["v"])))
            pairs.setdefault(pair, set()).add(key)
    covered = set()
    if (plan["within_threshold"] != len(eligible) or plan["candidate_links"] != len(pairs)
            or plan["within_without_edges"] != sum(not paths[key] for key in eligible)
            or len(plan["sites"]) > plan["site_budget"]):
        return False
    for site in plan["sites"]:
        pair = (site["u"], site["v"])
        gain = max(len(keys - covered) for keys in pairs.values())
        best = min(p for p, keys in pairs.items() if len(keys - covered) == gain)
        if not gain or pair != best:
            return False
        members = pairs[pair]
        covered.update(members)
        edges = {(e["u"], e["v"], e["key"]) for key in members for e in paths[key]
                 if {e["u"], e["v"]} == set(pair)}
        if (site["route_count"] != len(members) or site["additional_routes"] != gain
                or site["cumulative_routes"] != len(covered) or site["sample_origin_ids"] != sorted(members)[:10]
                or site["directed_edges"] != [list(e) for e in sorted(edges)]
                or site["endpoints_lon_lat"] != [[graph.nodes[n]["x"], graph.nodes[n]["y"]] for n in pair]):
            return False
    available = {k for k in eligible if paths[k]}
    return (plan["covered_routes"] == len(covered) and plan["uncovered_edge_routes"] == len(available - covered)
            and (len(plan["sites"]) == plan["site_budget"] or covered == available))


def ring_oracle(ring):
    coords = list(ring.coords)
    x, y = coords[0]
    edges = list(zip(coords, coords[1:]))
    area = abs(math.fsum((a-x)*(d-y) - (b-y)*(c-x) for (a,b),(c,d) in edges)) / 2
    return area, math.fsum(math.dist(a, b) for a, b in edges)


async def check_blocks(city, invoke, check, graph, out):
    inverse = Transformer.from_crs(32614, 4326, always_xy=True)

    def square(lo, hi):
        return [list(inverse.transform(500000+x, 2300000+y))
                for x, y in ((lo, lo), (hi, lo), (hi, hi), (lo, hi), (lo, lo))]

    outer = square(0, 100)
    supplied = {"rings": [outer, square(40, 60)]}
    result = await invoke("block_shape_metrics", supplied)
    check("synthetic courtyard removes area and adds boundary length",
          result["analysis_crs"] == "EPSG:32614" and result["holes"] == 1 and not result["repaired"]
          and result["area_m2"] == 9600 and result["perimeter_m"] == 480
          and abs(result["compactness"] - math.pi / 6) < 1e-8)
    crossing = {"rings": [[outer[i] for i in (0, 2, 3, 1, 0)]]}
    await invoke("block_shape_metrics", crossing, error="Invalid block")
    fixed = await invoke("block_shape_metrics", {**crossing, "repair": True})
    check("explicit repair retains both synthetic triangles",
          fixed["parts"] == 2 and fixed["repaired"] and fixed["area_m2"] == 5000)
    await invoke("block_shape_metrics", {"rings": [outer[:-1]]}, error="closed")
    await invoke("block_shape_metrics", {**supplied, "repair": 1}, error="repair")
    await invoke("walking_block_shapes", {"city": city, "limit": 16}, error="limit")
    remote = await invoke("walking_block_shapes", {"city": city})
    cfg = data.city_config(city)
    faces, totals = blocks.enclosures(graph, cfg, data.recipe()["core_radius_m"])
    check("street enclosure summary matches native computation over the same graph",
          remote == blocks.survey(city) and totals["retained"] > 0 and len(remote["largest"]) == 5)
    project = Transformer.from_crs(4326, cfg["analysis_crs"], always_xy=True)
    x, y = project.transform(*remote["core_lon_lat"])
    errors, features = [], []
    for rank, face in enumerate(faces, 1):
        rings = [face.exterior, *face.interiors]
        oracle = [ring_oracle(ring) for ring in rings]
        area = oracle[0][0] - math.fsum(a for a, _ in oracle[1:])
        length = math.fsum(p for _, p in oracle)
        metrics = blocks.measure(face)
        if (abs(metrics["area_m2"] - area) > .0001 or abs(metrics["perimeter_m"] - length) > .0001
                or abs(metrics["compactness"] - 4 * math.pi * area / length**2) > 1e-7):
            errors.append(rank)
        features.append({**metrics, "rings_m_from_center": [
            [[round(a-x, 2), round(b-y, 2)] for a, b in ring.coords] for ring in rings]})
    check("shoelace and segment sums match each retained enclosure", not errors, errors)
    data.dump(out / "block-map.json", {"survey": remote, "faces": features})
    data.dump(out / "block-shapes.json", {"survey": remote, "synthetic_courtyard": result})


async def run(city):
    prefix = "check-" + uuid4().hex[:8]
    evidence = {"city": city, "transport": "MCP SDK stdio subprocess", "checks": [], "tools_exercised": [], "failures": []}
    out = data.root() / "evidence" / city
    out.mkdir(parents=True, exist_ok=True)

    def check(name, condition, detail=None):
        passed = bool(condition)
        evidence["checks"].append({"name": name, "passed": passed, "detail": detail})
        if not passed:
            evidence["failures"].append(name)
        print(json.dumps({"check": name, "passed": passed}), flush=True)

    graph, base, manifest = engine.load(city)
    info = engine.graph_info(city)
    check("nonempty graph with disconnected components retained", len(graph) > 100 and graph.number_of_edges() > 100 and info["weak_components"] > 0, info)
    native = engine.analyze(city, prefix + "-native")
    origins, destinations, quality = engine.prepare(city)
    rows = list(csv.DictReader((data.root() / "results" / city / native["run_id"] / "accessibility.csv").open(encoding="utf-8")))
    check("nonempty municipal denominator and exact row accounting", len(rows) == native["origin_count"] > 0 and native["origin_count"] == native["routed_count"] + native["unreachable"] + native["snap_rejected"])
    oracle_errors = []
    for origin, row in zip(origins, rows):
        if not origin["snap"] or not origin["snap"]["accepted"]:
            if row["status"] != "snap_rejected":
                oracle_errors.append(origin["feature_id"])
            continue
        # Independent direction and algorithm: forward per-origin Dijkstra,
        # enumerate every library connector, no virtual sink/reversed graph.
        distances = nx.single_source_dijkstra_path_length(graph, origin["snap"]["node"], weight="length")
        costs = [distances[d["snap"]["node"]] + d["snap"]["distance_m"] + origin["snap"]["distance_m"] for d in destinations if d["snap"]["node"] in distances]
        if not costs:
            correct = row["status"] == "unreachable"
        else:
            correct = row["status"] == "routed" and math.isclose(min(costs), float(row["total_m"]), abs_tol=1e-6, rel_tol=0) and (row["within_threshold"] == "True") == (min(costs) <= native["threshold_m"])
        if not correct:
            oracle_errors.append(origin["feature_id"])
    check("every municipal row matches independent forward-Dijkstra/library enumeration", not oracle_errors, {"origins_checked": len(rows), "mismatches": oracle_errors})
    closure = native["suggested_closure"]
    if closure is None:
        raise ValueError("No nonzero route available for the closure experiment")
    link = {key: closure[key] for key in ["u", "v"]}
    changed, removed = engine.close_links(graph, [link])
    check("closure removes every parallel edge in both directions and preserves input", len(removed) >= 1 and not changed.has_edge(link["u"], link["v"]) and not changed.has_edge(link["v"], link["u"]) and graph.has_edge(link["u"], link["v"]))
    del changed  # Release the full graph copy before the scenario and stdio server load theirs.
    native_scenario = engine.analyze(city, prefix + "-native-scenario", closures=[link])
    native_comparison = engine.compare(city, native["run_id"], native_scenario["run_id"])
    result_dir = data.root() / "results" / city
    with (result_dir / native_scenario["run_id"] / "accessibility.csv").open(encoding="utf-8", newline="") as stream:
        scenario_rows = {r["origin_id"]: r for r in csv.DictReader(stream)}
    baseline_rows = {r["origin_id"]: r for r in rows}
    route_sets = []
    for run_id in [native["run_id"], native_scenario["run_id"]]:
        collection = json.loads((result_dir / run_id / "routes.geojson").read_text(encoding="utf-8"))["features"]
        route_sets.append({f["properties"]["origin_id"]: f["properties"]["edges"] for f in collection})
    row_errors = []
    for school in native_comparison["schools"]:
        key = school["origin_id"]
        a, b = baseline_rows[key], scenario_rows[key]
        uses_before = any({e["u"], e["v"]} == {link["u"], link["v"]} for e in route_sets[0].get(key, []))
        uses_after = any({e["u"], e["v"]} == {link["u"], link["v"]} for e in route_sets[1].get(key, []))
        state = lambda r: ("within" if r["within_threshold"] == "True" else "outside") if r["status"] == "routed" else r["status"]
        expected = {"origin_name": a["origin_name"], "status_before": a["status"], "status_after": b["status"],
                    "destination_id_before": a["destination_id"] or None, "destination_id_after": b["destination_id"] or None,
                    "total_m_before": float(a["total_m"]) if a["total_m"] else None, "total_m_after": float(b["total_m"]) if b["total_m"] else None,
                    "within_before": a["within_threshold"] == "True", "within_after": b["within_threshold"] == "True",
                    "crossed_threshold": a["status"] == b["status"] == "routed" and a["within_threshold"] != b["within_threshold"],
                    "left_threshold_coverage": a["within_threshold"] == "True" and b["within_threshold"] == "False",
                    "gained_threshold_coverage": a["within_threshold"] == "False" and b["within_threshold"] == "True",
                    "lost_reachability": a["status"] == "routed" and b["status"] == "unreachable",
                    "threshold_transition": state(a) + "_to_" + state(b), "baseline_route_uses_closed_link": uses_before,
                    "scenario_route_uses_closed_link": uses_after, "destination_changed": a["destination_id"] != b["destination_id"]}
        if any(school[k] != v for k, v in expected.items()):
            row_errors.append(key)
    check("every explicit school state and membership matches independent CSV/keyed-route join", not row_errors and len(native_comparison["schools"]) == len(rows), row_errors)
    check_closure_coverage(check, baseline_rows, scenario_rows, native_comparison)
    check("every scenario path avoids the declared closure", not native_comparison["scenario_routes_using_closed_link_origin_ids"])
    if city in REFERENCE_CASES:
        check_reference_closure(check, city, native_comparison, result_dir)

    # A deliberately synthetic regression separates keyed-edge accounting from
    # the city evidence: key 0 is longer and key 7 is the shortest parallel edge.
    tiny = nx.MultiDiGraph()
    tiny.add_edge(1, 2, key=0, length=90.0)
    tiny.add_edge(1, 2, key=7, length=10.0)
    keyed = engine.keyed_route(tiny, [1, 2])
    check("synthetic regression: actual minimum parallel-edge key is used", keyed == [{"u": 1, "v": 2, "key": 7, "length_m": 10.0}])

    plan = counts.count_sites(city)
    check("field candidates agree with independent native CSV and keyed-edge coverage",
          check_count_sites(plan, baseline_rows, route_sets[0], graph))
    params = StdioServerParameters(command=sys.executable, args=["-m", "urban_mcp_walking", "serve"], env=dict(os.environ))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as client:
            initialized = await client.initialize()
            evidence["protocol_version"] = initialized.protocolVersion
            tools = (await client.list_tools()).tools
            data.dump(out / "mcp-tools.json", [t.model_dump(mode="json") for t in tools])
            tool_names = {t.name for t in tools}
            check("both block tools declare read-only access",
                  {t.name for t in tools if t.annotations and t.annotations.readOnlyHint}
                  >= {"block_shape_metrics", "walking_block_shapes"})

            async def invoke(name, arguments=None, error=None):
                started = time.monotonic()
                response = await client.call_tool(name, arguments or {})
                evidence["tools_exercised"].append(name)
                message = " ".join(getattr(c, "text", "") for c in response.content)
                check(name + (" / expected rejection" if error else " / success"), response.isError and error in message if error else not response.isError,
                      {"seconds": round(time.monotonic() - started, 3), "error": message if response.isError else None})
                if response.isError:
                    if not error:
                        raise RuntimeError(message)
                    return None
                return payload(response)

            await invoke("walking_status")
            await invoke("harvest_walking_data", {"city": city, "mode": "snapshot"})
            cold_graph, cold_schools, cold_libraries = await asyncio.wait_for(asyncio.gather(
                invoke("walking_graph_info", {"city": city}),
                invoke("walking_feature_catalog", {"city": city, "amenity": "school", "core_only": True}),
                invoke("walking_feature_catalog", {"city": city, "amenity": "library"})), timeout=90)
            check("parallel cold-start inspections share one graph without resource exhaustion", cold_graph == info and cold_schools["count"] == len(origins) and cold_libraries["count"] > 0)
            remote_info = await invoke("walking_graph_info", {"city": city})
            check("native/MCP graph identity", remote_info == info)
            catalog = await invoke("walking_feature_catalog", {"city": city, "amenity": "school", "core_only": True})
            check("native/MCP feature identity", catalog == engine.catalog(city, "school", True))
            selected = next(o for o in origins if o["snap"] and o["snap"]["accepted"])
            position = {"city": city, "longitude": selected["longitude"], "latitude": selected["latitude"]}
            snapped = await invoke("walking_snap", position)
            check("native/MCP snap distance and node identity", snapped == selected["snap"])
            ys = np.array([d["y"] for _, d in graph.nodes(data=True)])
            xs = np.array([d["x"] for _, d in graph.nodes(data=True)])
            brute = ox.distance.great_circle(selected["latitude"], selected["longitude"], ys, xs)
            check("nearest-node result agrees with brute-force great-circle distances", math.isclose(float(brute.min()), snapped["distance_m"], abs_tol=1e-6, rel_tol=0))
            node = await invoke("walking_node", {"city": city, "node_id": snapped["node"]})
            check("node lookup is original graph data", node["attributes"] == dict(graph.nodes[snapped["node"]]))
            edge = await invoke("walking_edge", {"city": city, "u": link["u"], "v": link["v"], "key": min(graph[link["u"]][link["v"]])})
            check("edge lookup retains original length", edge["attributes"]["length"] == graph[edge["u"]][edge["v"]][edge["key"]]["length"])
            baseline = await invoke("walking_accessibility", {"city": city, "run_id": prefix + "-mcp"})
            def semantic(result):
                return {k: v for k, v in result.items() if k != "run_id"}
            check("native/MCP baseline summaries identical", semantic(baseline) == semantic(native))
            await check_blocks(city, invoke, check, graph, out)
            remote = await invoke("walking_count_sites", {"city": city})
            check("native and MCP field candidates identical", remote == plan)
            await invoke("walking_count_sites", {"city": city, "site_budget": 11}, error="site_budget")
            example = {"station": "demo-east", "source_kind": "synthetic", "start_utc": "2026-01-01T08:00Z",
                       "interval_minutes": 15, "counts_by_interval": [12, 0, None, 6]}
            measured = await invoke("walking_passage_summary", example)
            check("synthetic passages exclude downtime and preserve observed zeros",
                  measured == counts.passage_summary("demo-east", example["start_utc"], 15, [12, 0, None, 6], "synthetic")
                  and measured["recorded_passages"] == 18 and measured["observed_minutes"] == 45
                  and measured["passages_per_observed_hour"] == 24 and measured["full_window_passages"] is None)
            await invoke("walking_passage_summary", {**example, "counts_by_interval": [-1]}, error="integer")
            await invoke("walking_passage_summary", {**example, "counts_by_interval": [True]}, error="integer")
            await invoke("walking_passage_summary", {**example, "start_utc": "08:00"}, error="UTC")
            data.dump(out / "count-sites.json", {"modeled_sites": remote, "synthetic_request": example,
                                                "synthetic_response": measured, "agent_tested": False})
            csv_remote = await invoke("walking_read_artifact", {"city": city, "run_id": baseline["run_id"], "name": "accessibility.csv", "limit": 50000})
            check("native/MCP accessibility CSV exactly identical", csv_remote["sha256"] == data.sha(data.root() / "results" / city / native["run_id"] / "accessibility.csv") and csv_remote["next_offset"] is None)
            routes_remote = await invoke("walking_read_artifact", {"city": city, "run_id": baseline["run_id"], "name": "routes.geojson", "limit": 100})
            check("route export pagination is bounded and agrees with native bytes", len(routes_remote["text"]) == 100 and routes_remote["next_offset"] == 100 and routes_remote["sha256"] == data.sha(data.root() / "results" / city / native["run_id"] / "routes.geojson"))
            scenario = await invoke("walking_accessibility", {"city": city, "run_id": prefix + "-mcp-scenario", "closures": [link]})
            check("native/MCP closure summaries identical", semantic(scenario) == semantic(native_scenario))
            for source, observed in [(native, baseline), (native_scenario, scenario)]:
                report = await invoke("walking_read_artifact", {"city": city, "run_id": observed["run_id"], "name": "report.md"})
                original = (result_dir / source["run_id"] / "report.md").read_text(encoding="utf-8")
                pages = [report["text"]]
                while report["next_offset"] is not None:
                    report = await invoke("walking_read_artifact", {"city": city, "run_id": observed["run_id"],
                                          "name": "report.md", "offset": report["next_offset"]})
                    pages.append(report["text"])
                complete = "".join(pages)
                check("native/MCP reports identify the scenario", complete == original
                      and engine.scenario_label(source) in original
                      and all(label in original for label in engine.link_labels(source)))
                check_report(check, complete, baseline_rows, scenario_rows if source["closures"] else None, destinations)
            custom = await invoke("walking_accessibility", {"city": city, "run_id": prefix + "-custom",
                                                             "threshold_m": 800, "speed_kph": 3})
            report = await invoke("walking_read_artifact", {"city": city, "run_id": custom["run_id"], "name": "report.md"})
            check("custom distance and speed replace defaults", "800 m" in report["text"] and "3 km/h" in report["text"]
                  and "1200 m" not in report["text"] and "4.8 km/h" not in report["text"])
            await invoke("walking_render_map", {"city": city, "run_id": scenario["run_id"]})
            comparison = await invoke("walking_compare", {"city": city, "baseline_id": baseline["run_id"], "scenario_id": scenario["run_id"]})
            check("native/MCP detour lists identical", comparison["affected_origins"] == native_comparison["affected_origins"])
            check("native/MCP complete school/route diagnostics identical", {k: v for k, v in comparison.items() if k not in {"baseline_id", "scenario_id"}} == {k: v for k, v in native_comparison.items() if k not in {"baseline_id", "scenario_id"}})
            # A consistent-looking aggregate can still disagree with every source file.
            # Keep the real run intact and test the protocol against a disposable copy.
            with TemporaryDirectory(dir=result_dir, prefix="bad-summary-") as temporary:
                altered = Path(temporary)
                for name in ("accessibility.csv", "routes.geojson"):
                    shutil.copyfile(result_dir / scenario["run_id"] / name, altered / name)
                false_count = 0 if scenario["within_threshold"] else 1
                data.dump(altered / "summary.json", dict(scenario, run_id=altered.name,
                          within_threshold=false_count, outside_threshold=scenario["routed_count"] - false_count,
                          within_share_of_all_origins=false_count / scenario["origin_count"]))
                await invoke("walking_compare", {"city": city, "baseline_id": baseline["run_id"],
                             "scenario_id": altered.name}, error="after summary: within_threshold")
                await invoke("walking_render_map", {"city": city, "run_id": altered.name}, error="after summary: within_threshold")
                check("contradictory summary produces no map", not (altered / "map.png").exists())
            routed_row = next(r for r in rows if r["status"] == "routed" and float(r["network_m"]) > 0)
            alternatives = await invoke("walking_route", {"city": city, "origin_id": routed_row["origin_id"], "destination_id": routed_row["destination_id"], "k": 2})
            costs = [p["network_m"] for p in alternatives["paths"]]
            check("alternative paths have nondecreasing correct keyed costs",
                  (len(costs) == 2 if city in REFERENCE_CASES else 1 <= len(costs) <= 2)
                  and costs == sorted(costs)
                  and all(math.isclose(p["network_m"], sum(e["length_m"] for e in p["edges"]), abs_tol=1e-6, rel_tol=0)
                          for p in alternatives["paths"]))
            check("single-route total matches municipal CSV", math.isclose(alternatives["paths"][0]["total_m"], float(routed_row["total_m"]), abs_tol=1e-6, rel_tol=0))
            diagnostic_origin = closure_diagnostic_origin(city, baseline_rows, route_sets[0], link)
            diagnostic_args = {"city": city, "origin_id": diagnostic_origin, "destination_id": baseline_rows[diagnostic_origin]["destination_id"], "k": 2, "closed_links": [link]}
            diagnostic_routes = await invoke("walking_route", diagnostic_args)
            native_routes = engine.route(**diagnostic_args)
            check("native/MCP route ranks, membership and overlap identical", diagnostic_routes == native_routes)
            membership_ok = True
            for path in diagnostic_routes["paths"]:
                used = [e for e in path["edges"] if {e["u"], e["v"]} == {link["u"], link["v"]}]
                membership_ok = membership_ok and path["uses_closed_link"] == bool(used) and path["closed_edges_used"] == used and path["avoids_all_declared_closed_links"] == (not used)
            check("closed-link annotations agree with exact keyed edges", membership_ok)
            if city in REFERENCE_CASES:
                check("both regression alternatives use the closed link", len(diagnostic_routes["paths"]) == 2 and all(p["uses_closed_link"] for p in diagnostic_routes["paths"]) and diagnostic_routes["path_ranks_avoiding_declared_closed_links"] == [])
                p, q = diagnostic_routes["paths"]
                shared = {(e["u"], e["v"], e["key"]) for e in p["edges"]} & {(e["u"], e["v"], e["key"]) for e in q["edges"]}
                check("overlap counts are backed by independently intersected keyed edges", diagnostic_routes["path_overlap"][0]["shared_directed_keyed_edge_count"] == len(shared) > 0 and not diagnostic_routes["path_overlap"][0]["physical_link_disjoint"])
            reversed_links = await invoke("walking_route", {**diagnostic_args, "closed_links": [{"u": link["v"], "v": link["u"]}]})
            check("reversing closure-pair orientation preserves diagnostics", reversed_links == diagnostic_routes)
            iso = await invoke("walking_isochrone", position)
            forward = nx.single_source_dijkstra_path_length(graph, snapped["node"], cutoff=1200 - snapped["distance_m"], weight="length")
            check("isochrone node count and sample match native cutoff including snap", iso["reachable_nodes"] == len(forward) > 0 and iso["sample_node_ids"] == sorted(forward)[:20] and iso["max_total_m"] <= 1200)
            stats = await invoke("walking_network_stats", {"city": city})
            check("network statistics match native with positive finite entropy", stats == engine.network_stats(city) and math.isfinite(stats["orientation_entropy_nats"]) and stats["orientation_entropy_nats"] > 0)
            # The verifier owns this process. Release its idle graph before the
            # server copies and serializes the same network under the shared 3 GiB cap.
            with engine._CACHE_LOCK:
                engine._load_cached.cache_clear()
            del graph
            gc.collect()
            exported = await invoke("walking_export_graph", {"city": city, "run_id": baseline["run_id"]})
            image = await invoke("walking_render_map", {"city": city, "run_id": baseline["run_id"]})
            path = data.root() / "results" / city / baseline["run_id"] / "map.png"
            check("map is a nonempty PNG with reproducible receipt", path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n") and image["sha256"] == data.sha(path) and image["bytes"] > 10000)
            for uri in ["walking://case", f"walking://{city}/manifest", f"walking://{city}/graph"]:
                resource = await client.read_resource(AnyUrl(uri))
                check("resource " + uri, bool(resource.contents) and bool(json.loads(resource.contents[0].text)))
            prompts = (await client.list_prompts()).prompts
            prompt = await client.get_prompt("municipal_walking_review", {"city": city})
            check("municipal prompt is discoverable and explicit about denominator", len(prompts) == 1 and "never population or pupils" in prompt.messages[0].content.text)
            # Each negative check asserts the actual validation reason.
            await invoke("walking_graph_info", {"city": "unknown"}, error="city must be")
            await invoke("harvest_walking_data", {"city": city, "mode": "bad"}, error="mode must be")
            await invoke("walking_accessibility", {"city": city, "run_id": "../escape"}, error="run_id must be")
            await invoke("walking_accessibility", {"city": city, "run_id": prefix + "-invalid", "threshold_m": -1}, error="threshold_m must be")
            await invoke("walking_accessibility", {"city": city, "run_id": prefix + "-invalid", "speed_kph": 0}, error="speed_kph must be")
            await invoke("walking_accessibility", {"city": city, "run_id": prefix + "-invalid", "closures": [{"u": -1, "v": -2}]}, error="closure link does not exist")
            await invoke("walking_accessibility", {"city": city, "run_id": baseline["run_id"]}, error="run_id already exists")
            await invoke("walking_snap", {"city": city, "longitude": 0, "latitude": 0}, error="outside the buffered study area")
            await invoke("walking_feature_catalog", {"city": city, "amenity": "hospital"}, error="amenity must be")
            await invoke("walking_route", {"city": city, "origin_id": "missing", "destination_id": "missing"}, error="Unknown feature_id")
            await invoke("walking_route", {"city": city, "origin_id": "missing", "destination_id": "missing", "k": 20}, error="k must be")
            await invoke("walking_node", {"city": city, "node_id": -1}, error="node_id does not exist")
            await invoke("walking_edge", {"city": city, "u": -1, "v": -2}, error="edge does not exist")
            await invoke("walking_read_artifact", {"city": city, "run_id": baseline["run_id"], "name": "../../manifest.json"}, error="artifact name is not allowed")
            await invoke("walking_read_artifact", {"city": city, "run_id": baseline["run_id"], "limit": 100000}, error="limit must be")
            await invoke("walking_compare", {"city": city, "baseline_id": baseline["run_id"], "scenario_id": baseline["run_id"]}, error="declared closure scenario")
            await invoke("walking_route", {**diagnostic_args, "closed_links": [{"u": -1, "v": -2}]}, error="closed link does not exist")
            await invoke("walking_route", {**diagnostic_args, "closed_links": [link] * 11}, error="at most ten")
            check("all exposed tools exercised", set(evidence["tools_exercised"]) == tool_names, {"advertised": sorted(tool_names), "exercised": sorted(set(evidence["tools_exercised"]))})
    # Wait for stdio shutdown so the server's graph cache is gone before XML parsing.
    graph, _, reverified = engine.load(city)
    check("native graph reloaded from the same verified source after export", reverified == manifest)
    check("GraphML round trip preserves nodes, keyed edges and lengths",
          graphml_round_trip(graph, result_dir / baseline["run_id"] / "network.graphml", exported))
    evidence.update(native_baseline=native["run_id"], native_scenario=native_scenario["run_id"], mcp_baseline=baseline["run_id"], mcp_scenario=scenario["run_id"], input_manifest_sha256=data.sha(base / "manifest.json"),
                    implementation_sha256=data.sha(Path(engine.__file__)), source_attribution=manifest["attribution"], checks_passed=sum(c["passed"] for c in evidence["checks"]))
    data.dump(out / "native.json", native)
    data.dump(out / "native-comparison.json", native_comparison)
    data.dump(out / "native-route-diagnostics.json", {"request": diagnostic_args, "result": native_routes})
    data.dump(out / "mcp.json", evidence)
    if evidence["failures"]:
        raise AssertionError(evidence["failures"])
    return {"city": city, "checks_passed": evidence["checks_passed"], "tools_exercised": len(set(evidence["tools_exercised"])), "evidence": str(out)}
