"""Check the six pinned Hello SUMO inputs without running a simulator."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.request import urlopen
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "cases/sumo-reference-hello"
CACHE = ROOT / ".urban-mcp/cases/sumo-reference-hello/inputs"
REPOSITORY = "https://github.com/eclipse-sumo/sumo"
BINDING = {"configuration": "hello.sumocfg", "network": "hello.net.xml", "demand": "hello.rou.xml"}
FILES = {*BINDING.values(), "hello.settings.xml", "hello.nod.xml", "hello.edg.xml"}


def check_asset(data, asset):
    if len(data) != asset["bytes"] or hashlib.sha256(data).hexdigest() != asset["sha256"]:
        raise ValueError(f"Asset integrity mismatch: {asset['file']}")


def check_manifest(case):
    revision = case["source_commit"]
    if (case["source_repository"] != REPOSITORY or not re.fullmatch("[0-9a-f]{40}", revision)
            or case["data_class"] != "upstream_synthetic_example" or case["input_binding"] != BINDING):
        raise ValueError("Unexpected Hello source, data class or file binding")
    assets = case["assets"]
    if len(assets) != len(FILES) or {item["file"] for item in assets} != FILES:
        raise ValueError("Expected exactly six distinct Hello files")
    base = f"https://raw.githubusercontent.com/eclipse-sumo/sumo/{revision}/tests/complex/tutorial/hello/data/"
    for asset in assets:
        if (asset["url"] != base + asset["file"] or asset["source_id"] != "upstream-fixture"
                or asset.get("license") != "EPL-2.0" or asset["license_status"] != "reviewed_for_declared_use"):
            raise ValueError(f"Unexpected origin or rights for {asset['file']}")
        if (type(asset["bytes"]) is not int or not 0 < asset["bytes"] <= 1_048_576
                or not re.fullmatch("[0-9a-f]{40}", asset.get("git_blob_sha", ""))):
            raise ValueError(f"Invalid size or Git object ID for {asset['file']}")
    review = case["license_review"]
    for key, path in (("scope", "tests/README_Tests.md"), ("terms", "LICENSE"), ("notice", "NOTICE.md")):
        if review.get(key) != f"{REPOSITORY}/blob/{revision}/{path}":
            raise ValueError("License review must cite the pinned SUMO revision")
    if not review.get("use") or not review.get("attribution"):
        raise ValueError("Missing declared use or attribution")


def read_asset(folder, asset, fetch):
    path = folder / asset["file"]
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Expected a regular input file: {path.name}")
    if path.is_file():
        with path.open("rb") as stream:
            data = stream.read(asset["bytes"] + 1)
    elif fetch:
        with urlopen(asset["url"], timeout=20) as response:
            data = response.read(asset["bytes"] + 1)
    else:
        raise ValueError(f"Missing cached input: {path.name}")
    check_asset(data, asset)
    # Git hashes the object header and contents together. SHA-256 above covers just the bytes.
    header = f"blob {len(data)}\0".encode("ascii")
    if hashlib.sha1(header + data, usedforsecurity=False).hexdigest() != asset["git_blob_sha"]:
        raise ValueError(f"Git blob mismatch: {path.name}")
    return data


def one(root, path):
    matches = root.findall(path)
    if len(matches) != 1:
        raise ValueError(f"Expected one {path} in {root.tag}")
    return matches[0]


def check_sumo_references(folder):
    """Inspect local XML only. Use review() to verify identities as well."""
    return inspect_xml({name: (folder / name).read_bytes() for name in FILES})


def inspect_xml(files):
    """Check this specific prebuilt network and its construction inputs."""
    config, network, routes, settings, nodes, edges = (
        ET.fromstring(files[name]) for name in ("hello.sumocfg", "hello.net.xml", "hello.rou.xml",
                                               "hello.settings.xml", "hello.nod.xml", "hello.edg.xml")
    )
    if [doc.tag for doc in (config, network, routes, settings, nodes, edges)] != [
            "sumoConfiguration", "net", "routes", "viewsettings", "nodes", "edges"]:
        raise ValueError("Unexpected Hello XML root")
    references = {"input/net-file": BINDING["network"], "input/route-files": BINDING["demand"],
                  "gui_only/gui-settings-file": "hello.settings.xml"}
    for path, filename in references.items():
        if one(config, path).get("value") != filename:
            raise ValueError(f"Unexpected relative file for {path}")
    if sorted(child.tag for child in one(config, "input")) != ["net-file", "route-files"]:
        raise ValueError("Unexpected configuration input")

    def index(items, label):
        result = {item.get("id"): item for item in items}
        if not result or len(result) != len(items) or not all(result):
            raise ValueError(f"Missing or duplicate {label} ID")
        return result

    points = index(nodes.findall("node"), "node")
    junctions = index(network.findall("junction"), "junction")
    plain = index(edges.findall("edge"), "edge")
    external = index([e for e in network.findall("edge") if e.get("function") != "internal"], "network edge")
    if points.keys() != junctions.keys() or plain.keys() != external.keys():
        raise ValueError("Construction and network IDs differ")
    for key, edge in external.items():
        for end in ("from", "to"):
            if edge.get(end) not in points or edge.get(end) != plain[key].get(end):
                raise ValueError(f"Unknown or inconsistent {end} node for {key}")

    route = one(routes, "route")
    sequence = route.get("edges", "").split()
    if len(sequence) != 2 or set(sequence) != external.keys():
        raise ValueError("Expected the two external edges on the Hello route")
    start, end = sequence
    connections = {(item.get("from"), item.get("to")) for item in network.findall("connection")}
    if external[start].get("to") != external[end].get("from") or (start, end) not in connections:
        raise ValueError("No directed connection for the Hello route")
    vehicle, kind = one(routes, "vehicle"), one(routes, "vType")
    if (not vehicle.get("id") or not route.get("id") or not kind.get("id")
            or vehicle.get("route") != route.get("id") or vehicle.get("type") != kind.get("id")):
        raise ValueError("Invalid vehicle, route or vehicle type reference")
    begin, finish = (int(one(config, "time/" + tag).attrib["value"]) for tag in ("begin", "end"))
    departure = int(vehicle.attrib["depart"])
    if not begin <= departure < finish:
        raise ValueError("Departure outside the configured time window")
    return {
        "relative_files": references, "network_version": network.attrib["version"],
        "location": one(network, "location").attrib, "node_ids": sorted(points),
        "route": route.attrib["id"], "external_edges": sequence,
        "vehicle": vehicle.attrib["id"], "vehicle_type": kind.attrib["id"],
        "depart_s": departure, "begin_s": begin, "end_s": finish,
    }


def review(case, folder, fetch=False):
    check_manifest(case)
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise ValueError("Expected a local input directory")
    if case["asset_evidence"] != "evidence/asset-review.json":
        raise ValueError("Unexpected Hello evidence path")
    expected = json.loads((CASE / case["asset_evidence"]).read_bytes())
    identities = [{key: asset[key] for key in ("file", "bytes", "sha256", "git_blob_sha", "license")}
                  for asset in case["assets"]]
    if (expected["source_commit"] != case["source_commit"] or expected["files"] != identities
            or expected["license_review"] != case["license_review"]):
        raise ValueError("Asset identities differ from the reviewed Hello evidence")
    files = {item["file"]: read_asset(folder, item, fetch) for item in case["assets"]}
    facts = inspect_xml(files)
    receipt = {
        "status": "reference_assets_verified", "case": case["id"], "source_commit": case["source_commit"],
        "data_class": case["data_class"], "assets": len(files),
        "files": identities,
        "license_review": case["license_review"], "input_checks": facts,
        "checks": ["pinned byte length and SHA-256", "Git blob IDs", "source and license references",
                   "native relative references", "construction endpoints", "route and vehicle references"],
        # Reproduce the historical input-only receipt. Plan mode lists current blockers.
        "blockers": expected["blockers"],
        "execution_ready": False, "engine_executed": False,
    }
    if receipt != expected:
        raise ValueError("Preflight differs from the reviewed Hello evidence")
    if fetch:
        folder.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            if not (folder / name).exists():
                with (folder / name).open("xb") as target:
                    target.write(content)
        for item in case["assets"]:
            read_asset(folder, item, fetch=False)
    return receipt


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch-for-review", action="store_true", help="Fetch missing public inputs and verify the cache")
    mode.add_argument("--check-local", action="store_true", help="Verify cached inputs without network access or writes")
    args = parser.parse_args()
    case = json.loads((CASE / "case.json").read_bytes())
    if not (args.fetch_for_review or args.check_local):
        print(json.dumps({"mode": "plan_only", "assets": case["assets"], "execution_ready": False,
                          "blockers": case["blockers"]}, indent=2))
        return 0
    receipt = review(case, CACHE, fetch=args.fetch_for_review)
    text = json.dumps(receipt, indent=2)
    if args.fetch_for_review:
        (CACHE.parent / "data-review-receipt.json").write_bytes((text + "\n").encode("utf-8"))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
