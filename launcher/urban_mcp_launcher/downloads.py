"""Project-scoped, byte-locked retrieval. Never accept URLs or headers from a client."""
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
from io import BytesIO
import json
import os
from pathlib import Path
import re
import tempfile

from . import study_area
from .metadata import ID_PATTERN
from .storage import directory, read_bytes, unique_fields

if __package__ == "urban_mcp_launcher":
    from .reference_case import check_asset
else:
    from tools.reference_case import check_asset

HOST = "gaia.inegi.org.mx"
ENDPOINTS = {"boundary": "geo/mgem", "municipality": "mgem", "localities": "localidades"}
HEADERS = {"Host": HOST, "User-Agent": "Urban-MCP/0.7", "Accept": "application/json",
           "Accept-Encoding": "identity"}
HASH = "[a-f0-9]{64}"
TOOL = dict(
    name="download_open_data",
    description="Fetch an operator-locked public INEGI asset for the selected Mexican study, or refresh "
                "as a new snapshot. Specify transport local or https for fetch/refresh. For offline replay "
                "supply snapshot_id instead to restore verified bytes under inputs/staging. No admission.",
    annotations=dict(readOnlyHint=False, destructiveHint=False, openWorldHint=True),
    inputSchema=dict(type="object", required=["project_id", "asset", "mode"], additionalProperties=False,
                     properties=dict(project_id=dict(type="string", pattern="^" + ID_PATTERN + "$"),
                                     asset=dict(type="string", enum=list(ENDPOINTS)),
                                     mode=dict(type="string", enum=["fetch", "refresh", "replay"]),
                                     transport=dict(type="string", enum=["local", "https"]),
                                     snapshot_id=dict(type="string", pattern="^" + HASH + "$"))))
require = study_area.require


def validate_lock(size, expected_sha256):
    if (type(size) is not int or not 1 <= size <= 8_388_608 or type(expected_sha256) is not str
            or not re.fullmatch("[a-f0-9]{64}", expected_sha256)):
        raise ValueError("Invalid response lock.")


def read_locked(stream, size, expected_sha256):
    """Read at most the approved count plus one byte, tolerating short reads."""
    validate_lock(size, expected_sha256)
    data = bytearray()
    while len(data) < size:
        want = min(65536, size - len(data))
        chunk = stream.read(want)
        if type(chunk) is not bytes or not 0 < len(chunk) <= want:
            raise ValueError("Incomplete or malformed response.")
        data.extend(chunk)
    end = stream.read(1)
    if type(end) is not bytes or end:
        raise ValueError("Unexpected response tail.")
    check_asset(data, {"bytes": size, "sha256": expected_sha256, "file": "asset.json"})
    return bytes(data)


def request_for(code, asset):
    return dict(method="GET", url=f"https://{HOST}/wscatgeo/v2/{ENDPOINTS[asset]}/{code}", headers=HEADERS)


def retrieve(request, size, digest):
    """Direct TLS request to one fixed host. No proxy settings, redirects, cookies or retries."""
    connection = HTTPSConnection(HOST, timeout=15)
    try:
        path = request["url"].removeprefix(f"https://{HOST}")
        connection.request("GET", path, headers=request["headers"])
        with connection.getresponse() as response:
            headers = response.headers
            framing = (headers.get_all("Content-Length", []), headers.get_all("Transfer-Encoding", []))
            if (response.status != 200 or framing not in (([str(size)], []), ([], ["chunked"]))
                    or "Content-Range" in headers
                    or headers.get_all("Content-Encoding", ["identity"]) != ["identity"]):
                raise ValueError("Unexpected HTTP response.")
            return read_locked(response, size, digest)
    finally:
        connection.close()


def load_lock(raw, area, asset, transport):
    lock = json.loads(raw.decode("utf8"), object_pairs_hook=unique_fields)
    expected = dict(schema_version=1, country_code="MX", record_sha256=area["record_sha256"],
                    asset=asset, transport=transport, license="INEGI free use")
    require(type(lock) is dict and set(lock) == set(expected) | {"bytes", "sha256"}
            and type(lock["schema_version"]) is int and all(lock[k] == v for k, v in expected.items()),
            "Check approval for this study, Mexican asset, transport and INEGI terms.")
    validate_lock(lock["bytes"], lock["sha256"])
    return lock["bytes"], lock["sha256"]


def identity(area, asset):
    code = area.get("municipal_code")
    require(code and re.fullmatch("[0-9]{5}", code), "Set a study area with a five-digit Mexican code.")
    return dict(schema_version=1, project_id=area["project_id"], record_sha256=area["record_sha256"],
                municipal_code=code, country_code="MX", asset=asset, source_id="inegi-boundaries",
                publisher="INEGI", license="INEGI free use", terms="https://www.inegi.org.mx/inegi/terminos.html",
                request=request_for(code, asset), admitted=False)


def encode(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def replay(project, folder, snapshot, base, area):
    saved = directory(directory(folder) / snapshot)
    raw = read_bytes(saved / "receipt.json", 8192)
    require(sha256(raw).hexdigest() == snapshot, "Snapshot receipt changed.")
    receipt = json.loads(raw, object_pairs_hook=unique_fields)
    fields = {"mode", "transport", "request_sent", "http_status", "retrieved_utc", "file",
              "bytes", "sha256", "approval_sha256"}
    require(isinstance(receipt, dict) and set(receipt) == set(base) | fields
            and all(receipt[k] == v for k, v in base.items())
            and receipt.get("transport") in ("local", "https") and receipt.get("file") == "asset.json"
            and receipt.get("mode") in ("fetch", "refresh"), "Snapshot identity changed.")
    sent = receipt["transport"] == "https"
    require(receipt["request_sent"] is sent and receipt["http_status"] == (200 if sent else None)
            and isinstance(receipt["retrieved_utc"], str)
            and datetime.fromisoformat(receipt["retrieved_utc"]).tzinfo == timezone.utc,
            "Check snapshot acquisition metadata.")
    approval = read_bytes(saved / "approval.json", 4096)
    require(sha256(approval).hexdigest() == receipt.get("approval_sha256"), "Approval changed.")
    size, digest = load_lock(approval, area, base["asset"], receipt["transport"])
    require(type(receipt["bytes"]) is int and size == receipt["bytes"] and digest == receipt["sha256"],
            "Response lock mismatch.")
    data = read_bytes(saved / "asset.json", size)
    check_asset(data, receipt)
    staging = project / "inputs" / "staging"
    staging.mkdir(mode=0o700, exist_ok=True)
    suffix = "geojson" if base["asset"] == "boundary" else "json"
    output = directory(staging) / f"locked-{snapshot}.{suffix}"
    if not os.path.lexists(output):
        with tempfile.TemporaryDirectory(dir=staging) as tmp:
            temp = Path(tmp) / "copy"
            temp.write_bytes(data)
            # Exclusive publication keeps any pre-existing operator file intact.
            output.hardlink_to(temp)
    require(read_bytes(output, size) == data, "Staged file differs. Review it before replay.")
    return dict(snapshot_id=snapshot, receipt=receipt, restored_file=output.name, network_used=False)


def download(project, args):
    mode, asset = args.get("mode"), args.get("asset")
    require(mode in ("fetch", "refresh", "replay") and isinstance(asset, str) and asset in ENDPOINTS
            and set(args) == {"project_id", "asset", "mode", "snapshot_id" if mode == "replay" else "transport"},
            "Use fetch or refresh with transport, or replay with a snapshot ID.")
    area = study_area.current(project)
    require(area is not None, "Set a study area before acquisition.")
    base = identity(area, asset)
    root = project / "prepared" / "downloads"
    if os.path.lexists(root):
        directory(root)
    folder = root / (area["record_sha256"] + "-" + asset)
    if mode == "replay":
        snapshot = args["snapshot_id"]
        require(isinstance(snapshot, str) and re.fullmatch(HASH, snapshot), "Use a receipt SHA-256 snapshot ID.")
        try:
            return replay(project, folder, snapshot, base, area)
        except study_area.StudyError:
            raise
        except (OSError, ValueError, RecursionError):
            raise study_area.StudyError("Check the snapshot, its hashes and unlinked staging directory.") from None

    transport = args["transport"]
    require(transport in ("local", "https"), "Select local or https explicitly.")
    prior = os.path.lexists(folder) and any(re.fullmatch(HASH, p.name) for p in directory(folder).iterdir())
    require(prior == (mode == "refresh"), "Use fetch once, then replay a snapshot or explicitly refresh.")
    try:
        approvals = directory(project / "inputs" / "downloads")
        raw = read_bytes(approvals / (asset + ".json"), 4096)
        size, digest = load_lock(raw, area, asset, transport)
        if transport == "local":
            source = read_bytes(approvals / (asset + ".bin"), size)
            data = read_locked(BytesIO(source), size, digest)
        else:
            data = retrieve(base["request"], size, digest)
    except study_area.StudyError:
        raise
    except (OSError, HTTPException, ValueError, RecursionError):
        raise study_area.StudyError("Check the approval, availability, response length and SHA-256. "
                                    "No snapshot published.") from None

    receipt = dict(base, mode=mode, transport=transport, request_sent=transport == "https",
                   http_status=200 if transport == "https" else None,
                   retrieved_utc=datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                   file="asset.json", bytes=len(data), sha256=sha256(data).hexdigest(),
                   approval_sha256=sha256(raw).hexdigest())
    payload = encode(receipt)
    snapshot = sha256(payload).hexdigest()
    root.mkdir(mode=0o700, exist_ok=True)
    directory(root)
    folder.mkdir(mode=0o700, exist_ok=True)
    directory(folder)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp) / "snapshot"
        staged.mkdir(mode=0o700)
        (staged / "asset.json").write_bytes(data)
        (staged / "approval.json").write_bytes(raw)
        (staged / "receipt.json").write_bytes(payload)
        check_asset(read_bytes(staged / "asset.json", size), receipt)
        require(not os.path.lexists(folder / snapshot), "Snapshot already exists.")
        staged.rename(folder / snapshot)
    return dict(snapshot_id=snapshot, receipt=receipt, network_used=transport == "https")
