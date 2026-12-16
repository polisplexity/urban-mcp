"""Trace modeled school routes to library access tags in the November snapshots."""
import argparse
from collections import Counter
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sys
from urllib.parse import unquote_plus, urlsplit


CASE = Path(__file__).resolve().parents[1] / "cases/two-city-walking"
REFERENCE = CASE / "evidence/issue-39"
TABLES = CASE / "evidence/library-review-20261216"
ATTRIBUTION = "© OpenStreetMap contributors, ODbL-1.0"
COUNTS = ("baseline_routes", "baseline_within_1200m", "closure_routes", "closure_within_1200m",
          "switched_away", "lost_coverage_from_baseline")
IDENTITY = ("library_id", "mapped_name", "access_tag", "opening_hours_tag", "wheelchair_tag")
FIELDS = (*IDENTITY, *COUNTS, "source")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def checked_bytes(path, digest):
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == digest, f"Hash mismatch for {path.name}")
    return raw


def observations(inputs, manifest):
    """Recover response timestamps separately from request retrieval times."""
    files = manifest["files"]
    ledger = checked_bytes(inputs / "raw/requests.json", files["raw/requests.json"]["sha256"])
    sources, objects = {}, {}
    for request in json.loads(ledger):
        if request["method"] != "POST" or request["status"] != 200:
            continue
        query = unquote_plus(request["request_body"])
        network = "highway" in query
        amenities = all(word in query for word in ("amenity", "school", "library"))
        require(network != amenities, "Unrecognized query in the locked snapshot")
        role = "network" if network else "facilities"
        name = request["response_file"]
        require(role not in sources and re.fullmatch(r"[0-9]{3}\.response", name),
                "Repeated query role or unexpected response name")
        entry = files["raw/" + name]
        raw = checked_bytes(inputs / "raw" / name, entry["sha256"])
        require(entry["sha256"] == request["sha256"] and len(raw) == request["bytes"] == entry["bytes"],
                "Response differs from request ledger")
        response = json.loads(raw)
        stamp = response["osm3s"]["timestamp_osm_base"]
        require(stamp and stamp == request["osm3s"]["timestamp_osm_base"] and not response.get("remark"),
                "Incomplete response or inconsistent OSM timestamp")
        sources[role] = {"file": name, "sha256": entry["sha256"], "host": urlsplit(request["url"]).hostname,
                         "retrieved_at": request["retrieved_at"], "timestamp_osm_base": stamp}
        if amenities:
            for item in response["elements"]:
                tags = item.get("tags", {})
                if tags.get("amenity") in ("school", "library"):
                    key = f'{item["type"]}/{item["id"]}'
                    require(key not in objects, "Repeated source object")
                    objects[key] = tags
        del response
    require(set(sources) == {"network", "facilities"}, "Missing successful source response")
    return sources, objects


def facilities(features, objects):
    schools, libraries = set(), {}
    for feature in features:
        p = feature["properties"]
        require(p["element"] in ("node", "way", "relation") and type(p["id"]) is int and p["id"] > 0,
                "Invalid OSM identity")
        key = f'{p["element"]}/{p["id"]}'
        require(key not in schools and key not in libraries, "Repeated OSM identity")
        tags = objects.get(key)
        require(tags and all(p[field] == tags.get(field) for field in ("amenity", "name", "access")),
                "Retained feature differs from the source response")
        if p["amenity"] == "school":
            schools.add(key)
            continue
        require(p["amenity"] == "library", "Unexpected amenity")
        tag = p["access"]
        require(tag in (None, "yes", "no", "private"), "Unreviewed library access tag")
        libraries[key] = {
            "library_id": key, "mapped_name": p["name"], "access_tag": tag or "missing",
            "opening_hours_tag": "present" if tags.get("opening_hours") else "missing",
            "wheelchair_tag": "present" if tags.get("wheelchair") else "missing",
        }
    return schools, libraries


def routes(rows, schools, libraries):
    selected = {}
    for row in rows:
        origin = row["origin_id"]
        require(origin in schools and origin not in selected, "Unknown or repeated school object")
        dest = row["destination_id"]
        if row["status"] == "routed":
            require(dest in libraries and libraries[dest]["access_tag"] in ("yes", "missing"),
                    "Unknown or excluded library destination")
            distance = float(row["total_m"])
            require(math.isfinite(distance) and distance >= 0, "Invalid route distance")
            within = distance <= 1200
        else:
            require(row["status"] == "unreachable" and not dest and not row["total_m"],
                    "Unexpected route status or nonempty unreachable result")
            within = False
        require(row["within_threshold"] == str(within), "Distance and threshold flag disagree")
        selected[origin] = (dest, within)
    return selected


def reconcile(libraries, baseline, closure, comparison):
    require(baseline.keys() == closure.keys() and len(baseline) == comparison["origin_count"],
            "School denominators differ")
    changes = {row["origin_id"]: row for row in comparison["schools"]}
    require(len(changes) == len(comparison["schools"]) and changes.keys() == baseline.keys(),
            "Missing or repeated comparison origin")
    counts = {key: Counter() for key in libraries}
    summary = {}
    for label, side, selected in (("baseline", "before", baseline), ("closure", "after", closure)):
        tags = Counter()
        neither = 0
        for origin, (key, within) in selected.items():
            diagnostic = changes[origin]
            require(diagnostic[f"destination_id_{side}"] == (key or None)
                    and diagnostic[f"within_{side}"] is within,
                    "Destination or coverage differs from the comparison")
            if key:
                counts[key][label + "_routes"] += 1
                if within:
                    counts[key][label + "_within_1200m"] += 1
                    tags[libraries[key]["access_tag"]] += 1
                    if libraries[key]["access_tag"] == libraries[key]["opening_hours_tag"] == "missing":
                        neither += 1
        require(sum(tags.values()) == comparison[f"within_{side}"], "Coverage total differs")
        summary[label] = {"origins": len(selected), "within": sum(tags.values()),
                          "within_missing_tag": tags["missing"], "within_yes_tag": tags["yes"],
                          "within_missing_access_and_hours": neither}
    losses = []
    for origin, (start, was_within) in baseline.items():
        end, now_within = closure[origin]
        require(not now_within or was_within, "Unexpected coverage gain under closure")
        if start and end and start != end:
            counts[start]["switched_away"] += 1
        if was_within and not now_within:
            counts[start]["lost_coverage_from_baseline"] += 1
            losses.append(origin)
    require(sorted(losses) == comparison["left_threshold_coverage_origin_ids"], "Coverage losses differ")
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    for key in sorted(libraries):
        writer.writerow({**libraries[key], **{f: counts[key][f] for f in COUNTS}, "source": ATTRIBUTION})
    return output.getvalue().encode("utf-8"), summary


def review(city, inputs):
    lock = json.loads((CASE / "snapshot.lock.json").read_bytes())[city]
    manifest = json.loads(checked_bytes(inputs / "manifest.json", lock["manifest_sha256"]))
    require(manifest["city"] == city and manifest["license"] == "ODbL-1.0", "Wrong city or license")
    checked_bytes(CASE / "recipe.json", manifest["recipe_sha256"])
    raw = checked_bytes(inputs / "features.geojson", manifest["files"]["features.geojson"]["sha256"])
    features = json.loads(raw)["features"]
    require(len(features) == manifest["features"], "Feature count differs")
    sources, objects = observations(inputs, manifest)
    schools, libraries = facilities(features, objects)
    receipt = json.loads((REFERENCE / "reproduction.json").read_bytes())
    ref = next(item for item in receipt["cities"] if item["city"] == city)
    require(ref["manifest_sha256"] == lock["manifest_sha256"], "Reference snapshot differs")
    paired = []
    for label in ("baseline", "closure"):
        data = checked_bytes(REFERENCE / city / (label + ".csv"), ref[label + "_csv_sha256"])
        paired.append(routes(csv.DictReader(io.StringIO(data.decode("utf-8"))), schools, libraries))
    comparison = json.loads((REFERENCE / city / "native-comparison.json").read_bytes())
    require(comparison["city"] == city and comparison["threshold_m"] == 1200, "Wrong comparison")
    table, totals = reconcile(libraries, *paired, comparison)
    return table, {
        "city": city, "source": ATTRIBUTION, "access_verified_in_field": False,
        "manifest_sha256": lock["manifest_sha256"], "observations": sources,
        "retained_libraries": len(libraries), "csv_sha256": hashlib.sha256(table).hexdigest(),
        **totals,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", choices=("helsinki", "amsterdam"), required=True)
    parser.add_argument("--inputs", type=Path, required=True, help="Restored city folder under inputs/")
    parser.add_argument("--emit", choices=("csv", "json"), help="Emit a fresh result without checking published files")
    args = parser.parse_args()
    try:
        table, totals = review(args.city, args.inputs)
        if args.emit == "csv":
            sys.stdout.buffer.write(table)
        else:
            if not args.emit:
                require(table == (TABLES / (args.city + ".csv")).read_bytes(), "Published library table differs")
                require(totals == json.loads((TABLES / (args.city + ".json")).read_bytes()),
                        "Published source record or totals differ")
            sys.stdout.buffer.write((json.dumps(totals, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    except (ValueError, OSError, KeyError, TypeError, StopIteration, csv.Error) as exc:
        parser.exit(1, f"Cannot reconcile library access: {exc}\n")


if __name__ == "__main__":
    main()
