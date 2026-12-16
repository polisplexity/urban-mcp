"""Bounded, versioned acquisition of the admitted Helsinki recipe."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import uuid
import zipfile

CASE = Path(__file__).resolve().parents[1] / "cases/helsinki-service-inventory"
MAX_RESPONSE = 12_000_000


def recipe():
    return json.loads((CASE / "recipe.json").read_text(encoding="utf-8"))


def data_root():
    return Path(os.environ.get("URBAN_MCP_DATA", "/data")).resolve()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    temporary = path.parent / ("." + uuid.uuid4().hex + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(text)
    temporary.replace(path)


def get_json(url, payload=None):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in {"api.hel.fi", "stat.hel.fi"} or parsed.username or parsed.password:
        raise ValueError("Source URL is outside the admitted HTTPS recipe")
    body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    headers = {"User-Agent": "Urban-MCP/0.1 (public reproducible municipal research)", "Accept": "application/json"}
    if body:
        headers["Content-Type"] = "application/json"
    failures = []
    for attempt in range(3):
        try:
            with urlopen(Request(url, data=body, headers=headers), timeout=30) as response:
                content = response.read(MAX_RESPONSE + 1)
            if len(content) > MAX_RESPONSE:
                raise ValueError("Source response exceeds the declared size limit")
            return content, json.loads(content), failures
        except (OSError, TimeoutError) as exc:
            failures.append({"attempt": attempt + 1, "error_type": type(exc).__name__})
            if attempt == 2:
                raise RuntimeError(f"Source acquisition failed after bounded retries: {url}") from exc
            time.sleep(attempt + 1)


def collect_pages(name, url, folder):
    pages, rows, ids = [], [], set()
    visited, expected = set(), None
    while url:
        if url in visited or len(visited) >= 200:
            raise ValueError("Pagination cycle or page limit exceeded")
        visited.add(url)
        content, obj, failures = get_json(url)
        if expected is None:
            expected = obj["count"]
        if obj["count"] != expected:
            raise ValueError(f"{name}: count changed during acquisition; take a new snapshot")
        for row in obj["results"]:
            if row["id"] in ids:
                raise ValueError(f"{name}: duplicate ID across pages; snapshot is incomplete")
            ids.add(row["id"])
            rows.append(row)
        filename = f"{name}-{len(pages)+1:04d}.json"
        path = folder / filename
        path.write_bytes(content)
        pages.append({"file": filename, "url": url, "sha256": digest(path), "bytes": len(content), "records": len(obj["results"]), "retries": failures})
        url = obj["next"]
    if len(rows) != expected:
        raise ValueError(f"{name}: expected {expected} rows, obtained {len(rows)}")
    return rows, {"expected": expected, "obtained": len(rows), "duplicates": 0, "complete_pagination": True, "pages": pages}


def _population_query(metadata, year):
    """Derive the exact PxWeb request for both acquisition and offline replay."""
    variables = metadata.get("variables") if isinstance(metadata, dict) else None
    if not isinstance(variables, list) or len(variables) != 4:
        raise ValueError("Expected four population metadata variables")
    axes = {}
    for axis in variables:
        code = axis.get("code") if isinstance(axis, dict) else None
        if code not in ("Osa-alue", "Ikä", "Vuosi", "Tiedot") or code in axes:
            raise ValueError("Unexpected or duplicate population metadata variable")
        values = axis.get("values")
        if (not isinstance(values, list) or not all(isinstance(v, str) for v in values)
                or len(set(values)) != len(values)):
            raise ValueError(f"Invalid population metadata values for {code}")
        axes[code] = axis
    codes = axes["Osa-alue"]["values"]
    labels = axes["Osa-alue"].get("valueTexts")
    if (not isinstance(labels, list) or len(labels) != len(codes)
            or not all(isinstance(label, str) for label in labels)):
        raise ValueError("Population metadata must pair each area with its label")
    areas = [code for code, label in zip(codes, labels, strict=True)
             if code == "0910000000" or (code.startswith("091") and "peruspiiri" in label)]
    districts = [code for code in areas if code != "0910000000"]
    if (len(areas) != 35 or len(districts) != 34
            or any(not re.fullmatch(r"091[0-9]{4}000", code) for code in districts)
            or len({code[4:7] for code in districts}) != 34):
        raise ValueError("Population metadata must identify Helsinki and 34 distinct district keys")
    selection = {"Osa-alue": areas, "Ikä": ["ALL"], "Vuosi": [year], "Tiedot": ["lkm"]}
    for code, requested in selection.items():
        if not set(requested).issubset(axes[code]["values"]):
            raise ValueError(f"Population metadata does not support the requested {code}")
    return {
        "query": [{"code": code, "selection": {"filter": "item", "values": values}}
                  for code, values in selection.items()],
        "response": {"format": "json-stat2"},
    }


def harvest_live():
    spec = recipe()
    root = data_root()
    version = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    folder = root / "sources" / version
    folder.mkdir(parents=True)
    receipt = {"case": spec["id"], "mode": "live", "snapshot": version, "acquired_at": datetime.now(timezone.utc).isoformat(), "sources": {}, "licenses": spec["licenses"], "failed": [], "complete": False}
    try:
        for name in ("units", "districts", "services"):
            _, receipt["sources"][name] = collect_pages(name, spec["sources"][name], folder)
        url = spec["sources"]["population_metadata"]
        content, metadata, retries = get_json(url)
        (folder / "population-metadata.json").write_bytes(content)
        query = _population_query(metadata, spec["population_year"])
        write_json(folder / "population-query.json", query)
        content, _, pop_retries = get_json(url, query)
        (folder / "population.json").write_bytes(content)
        receipt["sources"]["population"] = {"url": url, "query_file": "population-query.json", "retries": retries + pop_retries, "pages": [{"file": name, "sha256": digest(folder / name), "bytes": (folder / name).stat().st_size} for name in ("population-metadata.json", "population-query.json", "population.json")]}
        receipt["complete"] = True
        write_json(folder / "harvest.json", receipt)
        verify_folder(folder)
    except Exception as exc:
        receipt["complete"] = False
        receipt["failed"].append({"error_type": type(exc).__name__, "message": str(exc)})
        write_json(folder / "harvest.json", receipt)
        raise
    write_json(root / "active.json", {"snapshot": version})
    return {"snapshot": version, "receipt": str(folder / "harvest.json"), "counts": {k: v.get("obtained") for k, v in receipt["sources"].items()}, "complete": True}


def active_folder():
    root = data_root()
    pointer = root / "active.json"
    if not pointer.is_file():
        raise ValueError("Missing admitted inputs: run harvest_municipal_sources or the harvest CLI first")
    active = json.loads(pointer.read_text(encoding="utf-8"))
    version = active.get("snapshot") if isinstance(active, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", version):
        raise ValueError("Invalid snapshot identifier")
    folder = root / "sources" / version
    return folder, verify_folder(folder)


def _verified_bytes(folder, page, filename):
    if not isinstance(page, dict) or page.get("file") != filename:
        raise ValueError(f"Missing or unexpected source entry: {filename}")
    path = folder / filename
    if not path.is_file() or path.stat().st_size != page.get("bytes"):
        raise ValueError(f"Snapshot integrity mismatch: {filename}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != page.get("sha256"):
        raise ValueError(f"Snapshot integrity mismatch: {filename}")
    return data


def _verify_collection(folder, name, collection, first_url):
    """Walk the original response chain, including its terminal page."""
    pages = collection.get("pages")
    if not isinstance(pages, list) or not 1 <= len(pages) <= 200:
        raise ValueError(f"{name}: incomplete page list")
    url = first_url
    expected = collection.get("expected")
    ids = set()
    for number, page in enumerate(pages, 1):
        raw = _verified_bytes(folder, page, f"{name}-{number:04d}.json")
        data = json.loads(raw)
        if not url or page.get("url") != url or not isinstance(data, dict) or "next" not in data:
            raise ValueError(f"{name}: broken pagination chain")
        rows = data.get("results")
        if (not isinstance(rows, list) or len(rows) != page.get("records")
                or type(expected) is not int or data.get("count") != expected):
            raise ValueError(f"{name}: page count mismatch")
        for row in rows:
            key = row.get("id") if isinstance(row, dict) else None
            if type(key) not in (str, int) or key in ids:
                raise ValueError(f"{name}: missing or duplicate ID in snapshot")
            ids.add(key)
        url = data["next"]
    if (url is not None or collection.get("complete_pagination") is not True
            or collection.get("duplicates") != 0 or len(ids) != expected
            or collection.get("obtained") != expected):
        raise ValueError(f"{name}: incomplete or inconsistent pagination")


def verify_folder(folder):
    manifest = (folder / "harvest.json").read_bytes()
    receipt = json.loads(manifest)
    if not isinstance(receipt, dict) or receipt.get("complete") is not True or receipt.get("failed") != []:
        raise ValueError("Snapshot contains acquisition failures")
    spec = recipe()
    if receipt.get("snapshot") != folder.name or receipt.get("case") != spec["id"]:
        raise ValueError("Harvest receipt does not match the requested snapshot and case")
    # The original population receipt links to the API guide. Preserve its
    # historical URL while verifying each named source, licence and credit.
    licenses = receipt.get("licenses")
    if not isinstance(licenses, list) or len(licenses) != len(spec["licenses"]):
        raise ValueError("Harvest receipt must preserve source licenses and attribution")
    for expected in spec["licenses"]:
        credit = {key: expected[key] for key in ("source", "license", "attribution")}
        if not any(isinstance(entry, dict) and credit.items() <= entry.items() for entry in licenses):
            raise ValueError("Harvest receipt must preserve source licenses and attribution")
    sources = receipt.get("sources")
    if (not isinstance(sources, dict) or set(sources) != {"units", "districts", "services", "population"}
            or not all(isinstance(source, dict) for source in sources.values())):
        raise ValueError("Incomplete Helsinki source set")
    for name in ("units", "districts", "services"):
        _verify_collection(folder, name, sources[name], spec["sources"][name])
    population = sources["population"]
    pages = population.get("pages")
    files = ("population-metadata.json", "population-query.json", "population.json")
    if (population.get("url") != spec["sources"]["population_metadata"]
            or population.get("query_file") != "population-query.json"
            or not isinstance(pages, list) or len(pages) != len(files)):
        raise ValueError("Incomplete population metadata, query or response")
    metadata, query, response = [
        json.loads(_verified_bytes(folder, page, filename))
        for page, filename in zip(pages, files, strict=True)
    ]
    year = spec["population_year"]
    if query != _population_query(metadata, year):
        raise ValueError("Saved population query differs from the metadata and recipe")
    population_counts(response, year)
    requested = query["query"][0]["selection"]["values"]
    if set(response["dimension"]["Osa-alue"]["category"]["index"]) != set(requested):
        raise ValueError("Population response areas differ from the saved query")
    lock_path = CASE / "snapshot.lock.json"
    if lock_path.is_file():
        lock = json.loads(lock_path.read_bytes())
        if folder.name == lock["snapshot"] and hashlib.sha256(manifest).hexdigest() != lock.get("manifest_sha256"):
            raise ValueError("Harvest receipt differs from the locked snapshot manifest")
    return receipt


def rows_for(folder, receipt, name):
    rows = []
    for page in receipt["sources"][name]["pages"]:
        rows.extend(json.loads((folder / page["file"]).read_text(encoding="utf-8"))["results"])
    return rows


def population_counts(population, year):
    """Read Helsinki's JSON-stat municipal total and 34 district counts."""
    if (not isinstance(population, dict) or population.get("id") != ["Osa-alue", "Ikä", "Vuosi", "Tiedot"]
            or population.get("size") != [35, 1, 1, 1] or any(type(n) is not int for n in population["size"])):
        raise ValueError("Population dimensions/year changed")
    # A single age group or another measure can have exactly the same shape.
    for field, code in (("Ikä", "ALL"), ("Vuosi", year), ("Tiedot", "lkm")):
        try:
            axis = population["dimension"][field]["category"]["index"]
        except (KeyError, TypeError) as exc:
            raise ValueError(f"Missing population category index for {field}") from exc
        if axis != {code: 0} or type(axis[code]) is not int:
            raise ValueError(f"Population dimensions/year changed: expected {field}={code} at position zero")
    try:
        index = population["dimension"]["Osa-alue"]["category"]["index"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Missing population category index for Osa-alue") from exc
    values = population.get("value")
    if (not isinstance(index, dict) or "0910000000" not in index or len(index) != 35
            or not isinstance(values, list) or len(values) != 35
            or any(type(i) is not int for i in index.values()) or set(index.values()) != set(range(35))):
        raise ValueError("Expected one population value per Helsinki area including the municipal total")
    counts = {}
    for code, i in index.items():
        if type(values[i]) is not int or values[i] < 0:
            raise ValueError(f"Missing or invalid {year} population for area {code}. Expected a nonnegative integer.")
        counts[code] = values[i]
    total = counts.pop("0910000000")
    return total, {code[4:7]: count for code, count in counts.items()}


def harvest_snapshot():
    lock_path = CASE / "snapshot.lock.json"
    if not lock_path.is_file():
        raise ValueError("Public snapshot has not been published yet; use live acquisition")
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    root = data_root()
    root.mkdir(parents=True, exist_ok=True)
    archive = root / "snapshot.zip"
    if not archive.is_file() or digest(archive) != lock["sha256"]:
        with urlopen(Request(lock["url"], headers={"User-Agent": "Urban-MCP/0.1"}), timeout=60) as response:
            content = response.read(lock["bytes"] + 1)
        if len(content) != lock["bytes"] or hashlib.sha256(content).hexdigest() != lock["sha256"]:
            raise ValueError("Published snapshot integrity mismatch")
        archive.write_bytes(content)
    folder = root / "sources" / lock["snapshot"]
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        if sum(i.file_size for i in z.infolist()) > 50_000_000:
            raise ValueError("Snapshot exceeds extraction limit")
        for info in z.infolist():
            name = info.filename
            if PurePosixPath(name).name != name or "\\" in name or info.is_dir():
                raise ValueError("Snapshot member must be a plain filename")
            (folder / name).write_bytes(z.read(info))
    receipt = verify_folder(folder)
    write_json(root / "active.json", {"snapshot": lock["snapshot"]})
    return {"snapshot": lock["snapshot"], "mode": "pinned_public_snapshot", "complete": receipt["complete"], "receipt": str(folder / "harvest.json")}
