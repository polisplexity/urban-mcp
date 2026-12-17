"""Separate route-based site selection from supplied pedestrian counts."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import re


def select_sites(rows, routes, budget):
    """Greedily cover additional within-threshold origins. Group both directions and keys."""
    if type(budget) is not int or not 1 <= budget <= 10:
        raise ValueError("site_budget must be an integer from 1 to 10")
    eligible = {r["origin_id"] for r in rows if r["within_threshold"]}
    uses = defaultdict(lambda: defaultdict(set))
    routed = set()
    for route in routes:
        p = route["properties"]
        origin = p["origin_id"]
        if origin in routed:
            raise ValueError("Duplicate route origin")
        routed.add(origin)
        if origin not in eligible:
            continue
        for edge in p["edges"]:
            u, v = edge["u"], edge["v"]
            uses[min(u, v), max(u, v)][origin].add((u, v, edge["key"]))
    if (len({r["origin_id"] for r in rows}) != len(rows)
            or routed != {r["origin_id"] for r in rows if r["status"] == "routed"}
            or not eligible <= routed):
        raise ValueError("Route and origin identities disagree")
    available = {origin for members in uses.values() for origin in members}
    remaining = available.copy()
    sites = []
    while remaining and len(sites) < budget:
        pair = min(uses, key=lambda k: (-len(remaining.intersection(uses[k])), k))
        members = uses[pair]
        new = remaining.intersection(members)
        remaining -= new
        sites.append({
            "u": pair[0], "v": pair[1], "route_count": len(members), "additional_routes": len(new),
            "cumulative_routes": len(available) - len(remaining),
            "directed_edges": [list(e) for e in sorted(set().union(*members.values()))],
            "sample_origin_ids": sorted(members)[:10],
        })
    states = Counter(r["status"] for r in rows)
    return {
        "site_budget": budget, "school_objects": len(rows), "snap_rejected": states["snap_rejected"],
        "unreachable": states["unreachable"], "over_threshold": len(routed) - len(eligible),
        "within_threshold": len(eligible), "within_without_edges": len(eligible - available),
        "candidate_links": len(uses), "covered_routes": len(available) - len(remaining),
        "uncovered_edge_routes": len(remaining), "sites": sites,
    }


def count_sites(city, site_budget=3):
    """Use the existing solver and checked, immutable historical inputs."""
    from . import data, engine

    if type(site_budget) is not int or not 1 <= site_budget <= 10:
        raise ValueError("site_budget must be an integer from 1 to 10")
    folder, receipt = data.verify(city)
    graph, _, loaded = engine.load(city)
    if receipt != loaded:
        raise ValueError("Input changed after graph loading. Restart the server.")
    origins, destinations, _ = engine.prepare(city)
    recipe = data.recipe()
    rows, routes = engine.solve(city, graph, origins, destinations, recipe["threshold_m"], recipe["walking_speed_kph"])
    plan = select_sites(rows, routes, site_budget)
    for site in plan["sites"]:
        site["endpoints_lon_lat"] = [[graph.nodes[n]["x"], graph.nodes[n]["y"]] for n in (site["u"], site["v"])]
    return {
        "city": city, "manifest_sha256": data.sha(folder / "manifest.json"), "acquired_at": receipt["retrieved_at"],
        "license": receipt["license"], "license_url": receipt["license_url"], "attribution": receipt["attribution"],
        "crs": "EPSG:4326", "threshold_m": recipe["threshold_m"], "scenario": "open network",
        "method": "greedy additional school-object routes, ties by ascending unordered node pair",
        "limits": "Modeled routes only. Inspect both endpoints and parallel paths before defining a count line. "
                  "No pedestrian volumes, demand or calibration. Access and connectors are unverified.",
        **plan,
    }


def passage_summary(station, start_utc, interval_minutes, counts, source_kind):
    """Summarize one line and direction on a regular UTC grid, preserving gaps."""
    if not isinstance(station, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", station):
        raise ValueError("Use one short station code for one measurement line and direction")
    if source_kind not in ("synthetic", "operator_supplied"):
        raise ValueError("Declare synthetic or operator_supplied counts")
    if type(interval_minutes) is not int or interval_minutes not in (1, 5, 10, 15, 30, 60):
        raise ValueError("Unsupported interval in minutes")
    if not isinstance(counts, list) or not 1 <= len(counts) <= 1440 or len(counts) * interval_minutes > 1440:
        raise ValueError("Supply a nonempty window of at most 24 hours")
    if any(n is not None and (type(n) is not int or not 0 <= n <= 1_000_000) for n in counts):
        raise ValueError("Each interval needs an integer from 0 to 1000000 or null for missing")
    try:
        start = datetime.strptime(start_utc, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
        end = start + timedelta(minutes=len(counts) * interval_minutes)
        if start.isoformat(timespec="minutes").replace("+00:00", "Z") != start_utc:
            raise ValueError
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError("Use a valid UTC window starting YYYY-MM-DDTHH:MMZ") from exc
    observed = [n for n in counts if n is not None]
    minutes = len(observed) * interval_minutes
    return {
        "station": station, "source_kind": source_kind, "start_utc": start_utc,
        "end_exclusive_utc": end.isoformat(timespec="minutes").replace("+00:00", "Z"),
        "interval_minutes": interval_minutes, "intervals": len(counts), "missing_intervals": len(counts) - len(observed),
        "observed_minutes": minutes, "zero_intervals": observed.count(0),
        "recorded_passages": sum(observed) if observed else None,
        "passages_per_observed_hour": sum(observed) * 60 / minutes if minutes else None,
        "full_window_passages": sum(observed) if len(observed) == len(counts) else None,
        "limits": "Supplied counts for one line and direction. No gap filling, unique-person count, "
                  "school affiliation, site verification or forecast.",
    }
