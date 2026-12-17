"""Trace Helsinki service categories to the pinned archive and count usable units."""
from __future__ import annotations

from collections import Counter
import json
import re

from urban_mcp_case import sources


RECORD = "https://avoindata.suomi.fi/data/en_GB/dataset/paakaupunkiseudun-palvelukartan-rest-rajapinta"
API = "https://api.hel.fi/servicemap/v2/"


def trace_asset(lock, receipt, archive, manifest):
    """Require both the reviewed archive and its verified active receipt."""
    if not isinstance(lock, dict) or not all(
        isinstance(lock.get(key), str) and lock[key].strip()
        for key in ("snapshot", "url", "sha256", "manifest_sha256", "acquired_at", "data_license")
    ) or type(lock.get("bytes")) is not int or lock["bytes"] <= 0:
        raise ValueError("Catalogue metadata alone is insufficient. Supply the licensed snapshot lock")
    if (not lock["url"].startswith("https://github.com/polisplexity/urban-mcp/releases/download/")
            or not lock["url"].endswith(".zip")
            or not all(re.fullmatch("[0-9a-f]{64}", lock[k]) for k in ("sha256", "manifest_sha256"))):
        raise ValueError("Expected the versioned Helsinki ZIP and two SHA-256 digests")
    if (lock["snapshot"] != receipt["snapshot"] or lock["acquired_at"] != receipt["acquired_at"]
            or lock["manifest_sha256"] != sources.digest(manifest)):
        raise ValueError("Use the locked Helsinki snapshot in a separate workspace for discovery")
    if (not archive.is_file() or archive.stat().st_size != lock["bytes"]
            or sources.digest(archive) != lock["sha256"]):
        raise ValueError("Missing or changed snapshot.zip. Restore the pinned archive before discovery")
    spec = sources.recipe()
    if lock["data_license"] != "CC-BY-4.0" or any(
            item["license"] != lock["data_license"] for item in spec["licenses"]):
        raise ValueError("Review the archive license against both publishers before discovery")
    queries = {}
    for name in ("services", "units", "districts"):
        collection = receipt["sources"][name]
        url = collection["pages"][0]["url"]
        if url != spec["sources"][name] or not url.startswith(API):
            raise ValueError("Catalogue endpoint and harvested query disagree")
        queries[name] = {"url": url, "pages": len(collection["pages"]), "records": collection["obtained"]}
    return {
        "catalogue_record": RECORD, "api": API, "municipality": "Helsinki",
        "queries": queries, "archive": lock, "credits": spec["licenses"],
    }


def summarize(services, units, points, rejected_ids):
    """Join exact category membership to accepted points and district assignments."""
    known = {s["id"] for s in services}
    raw_ids = {u["id"] for u in units}
    if (len(raw_ids) != len(units) or len(known) != len(services)
            or raw_ids != points.keys() | rejected_ids or points.keys() & rejected_ids):
        raise ValueError("Source IDs and prepared point coverage disagree")
    counts, located, assigned = Counter(), Counter(), Counter()
    districts = {key: set() for key in known}
    for unit in units:
        ids = set(unit.get("services", []))
        if not ids <= known:
            raise ValueError("Unit refers to an unknown service category")
        counts.update(ids)
        if unit["id"] in points:
            located.update(ids)
            district = points[unit["id"]]
            if district:
                assigned.update(ids)
                for key in ids:
                    districts[key].add(district)

    rows = []
    for service in sorted(services, key=lambda s: s["id"]):
        key = service["id"]
        published = service.get("unit_count", {}).get("municipality", {}).get("helsinki")
        if published is not None and (type(published) is not int or published < 0):
            raise ValueError("Expected a nonnegative integer for the published Helsinki count")
        rows.append({
            "service_id": key, "names": service["name"],
            "catalogue_count": published, "registry_units": counts[key],
            "point_units": located[key], "assigned_units": assigned[key],
            "districts_with_points": len(districts[key]),
            "count_disagreement": None if published is None else published != counts[key],
        })
    return rows


def discover(search="", offset=0, limit=20):
    """Page by ascending exact ID. A missing publisher count stays unknown."""
    if type(search) is not str or len(search) > 100:
        raise ValueError("search must be a string of at most 100 characters")
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Use a nonnegative offset and a limit from 1 to 100")

    from urban_mcp_case import analysis

    source, receipt = sources.active_folder()
    lock_file = sources.CASE / "snapshot.lock.json"
    if not lock_file.is_file():
        raise ValueError("Catalogue metadata alone is insufficient. Supply the licensed snapshot lock")
    provenance = trace_asset(json.loads(lock_file.read_bytes()), receipt,
                             sources.data_root() / "snapshot.zip", source / "harvest.json")
    folder, _ = analysis._verified_preparation(source, receipt)
    features = json.loads((folder / "units.geojson").read_bytes())["features"]
    points = {p["properties"]["unit_id"]: p["properties"]["district_id"] for p in features}
    if len(points) != len(features):
        raise ValueError("Duplicate prepared point ID")
    rejected = json.loads((folder / "rejected.json").read_bytes())
    rows = summarize(json.loads((folder / "services.json").read_bytes()),
                     sources.rows_for(source, receipt, "units"), points, {r["unit_id"] for r in rejected})
    term = search.strip().casefold()
    if term.isdecimal():
        matches = [r for r in rows if term == str(r["service_id"])]
    else:
        matches = [r for r in rows if any(term in name.casefold() for name in r["names"].values())]
    end = offset + limit
    return {
        "source": provenance, "search": search, "total_matches": len(matches),
        "offset": offset, "next_offset": end if end < len(matches) else None,
        "results": matches[offset:end],
        "limits": ("Exact service memberships only. A missing catalogue count is unknown. "
                   "Units may have several services. Do not sum categories or infer capacity or access."),
    }
