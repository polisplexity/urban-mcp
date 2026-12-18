"""
CLI: python tools/check_installed_matrix.py WHEEL WINDOWS_JSON LINUX_JSON [--expect PATH]
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

_SCHEMA_VERSION = 1

_PROFILE_TOOLS: dict[str, list[str]] = {
    "stdio-starter": ["starter_load_summary", "urban_catalog"],
    "http-starter": ["starter_load_summary", "urban_catalog"],
    "stdio-projects": [
        "check_analysis_readiness", "create_project", "discover_data_sources",
        "download_open_data", "list_projects", "select_project",
        "starter_load_summary", "urban_catalog",
    ],
    "stdio-geo": [
        "check_analysis_readiness", "create_project", "crop_raster",
        "discover_data_sources", "download_open_data", "export_results",
        "import_dataset", "import_raster", "land_cover", "list_project_layers",
        "list_projects", "nearest_service", "read_result_page",
        "select_project", "service_inventory", "set_study_area",
        "starter_load_summary", "transform_coordinates", "urban_catalog",
        "validate_dataset",
    ],
    "http-scratch": [
        "cancel_load_job", "create_project", "delete_run_artifact",
        "get_run_artifact", "list_projects", "load_job_result",
        "load_job_status", "run_load_calculation", "select_project",
        "starter_load_summary", "submit_load_job", "urban_catalog",
    ],
}

_EXTRA_METHODS: dict[str, list[tuple[str, str]]] = {
    "stdio-starter": [],
    "http-starter": [],
    "stdio-projects": [],
    "stdio-geo": [("prompts/get", "project_gis_export"), ("resources/read", "urban")],
    "http-scratch": [("resources/read", "urban")],
}

_PROFILES_WITH_RECOVERY = {
    "stdio-starter", "http-starter", "stdio-geo", "http-scratch",
}

_RECEIPT_REQUIRED_KEYS = frozenset({
    "schema_version", "wheel_sha256", "python", "system",
    "machine", "profiles",
})
_ROW_REQUIRED_KEYS = frozenset({
    "method", "name", "ok", "rejected", "recovered",
    "ok_sha256", "rejected_sha256",
})

_HEX64_RE = re.compile(r'^[0-9a-f]{64}$')


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    h.update(p.read_bytes())
    return h.hexdigest()


def _sha256_str(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict:
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        seen: set[str] = set()
        for k in keys:
            if k in seen:
                raise ValueError(f"Duplicate JSON key: {k!r}")
            seen.add(k)
    return dict(pairs)


def _load_strict(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    try:
        data = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path.name}: {exc}") from exc
    _check_no_nonfinite(data)
    return data


def _check_no_nonfinite(obj: Any) -> None:
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            raise ValueError("Non-finite number in receipt")
    elif isinstance(obj, dict):
        for v in obj.values():
            _check_no_nonfinite(v)
    elif isinstance(obj, list):
        for v in obj:
            _check_no_nonfinite(v)


def _validate_receipt(receipt: dict, wheel_sha256: str, system: str, machine: str) -> None:
    if set(receipt.keys()) != _RECEIPT_REQUIRED_KEYS:
        raise ValueError("receipt keys invalid")
    if receipt["schema_version"] is True or receipt["schema_version"] is False or receipt["schema_version"] != 1:
        raise ValueError("schema_version must be int 1")
    if not isinstance(receipt["wheel_sha256"], str) or receipt["wheel_sha256"] != wheel_sha256:
        raise ValueError("wheel_sha256 mismatch")
    if not isinstance(receipt["system"], str) or receipt["system"] != system:
        raise ValueError("system mismatch")
    if not isinstance(receipt["machine"], str) or receipt["machine"] != machine:
        raise ValueError("machine mismatch")
    if not isinstance(receipt["python"], str) or not re.fullmatch(r'\d+(\.\d+)+', receipt["python"]):
        raise ValueError("python invalid")
    if not isinstance(receipt["profiles"], dict):
        raise ValueError("profiles must be dict")
    if set(receipt["profiles"].keys()) != set(_PROFILE_TOOLS.keys()):
        raise ValueError("profiles keys mismatch")
    for profile, pdata in receipt["profiles"].items():
        _validate_profile_data(profile, pdata)


def _validate_profile_data(profile: str, pdata: dict) -> None:
    if not isinstance(pdata, dict) or set(pdata.keys()) != {"advertised", "operations"}:
        raise ValueError("profile data keys invalid")
    advertised = pdata["advertised"]
    if not isinstance(advertised, list):
        raise ValueError(f"Profile {profile!r} advertised must be an array")
    if advertised != sorted(set(advertised)):
        raise ValueError(f"Profile {profile!r} advertised must be sorted unique")
    expected_tools = sorted(_PROFILE_TOOLS[profile])
    if advertised != expected_tools:
        raise ValueError(
            f"Profile {profile!r} advertised drift: expected {expected_tools}, got {advertised}"
        )
    ops = pdata["operations"]
    if not isinstance(ops, list):
        raise ValueError("operations must be list")
    expected = _expected_rows(profile)
    seen = set()
    has_rejection = False
    has_recovery = False
    for row in ops:
        if not isinstance(row, dict) or set(row.keys()) != _ROW_REQUIRED_KEYS:
            raise ValueError("row keys invalid")
        if not isinstance(row["method"], str) or not isinstance(row["name"], str):
            raise ValueError("method/name must be str")
        key = (row["method"], row["name"])
        if key in seen:
            raise ValueError("duplicate row")
        seen.add(key)
        for field in ("ok","rejected","recovered"):
            v = row[field]
            if v is True or v is False or not isinstance(v, int) or v < 0:
                raise ValueError("count must be nonneg int")
        if row["ok"] <= 0:
            raise ValueError("ok must be positive")
        if row["recovered"] > min(row["ok"], row["rejected"]):
            raise ValueError("recovered exceeds bound")
        for sha_field, count_field in (("ok_sha256","ok"),("rejected_sha256","rejected")):
            sha = row[sha_field]
            if row[count_field] > 0:
                if not isinstance(sha, str) or not _HEX64_RE.fullmatch(sha):
                    raise ValueError("sha256 invalid")
            else:
                if sha is not None:
                    raise ValueError("sha256 must be None when count zero")
        if row["rejected"] > 0:
            has_rejection = True
        if row["recovered"] > 0:
            has_recovery = True
    if seen != expected:
        raise ValueError("operations set mismatch")
    if not has_rejection:
        raise ValueError("profile requires at least one rejection")
    if profile in _PROFILES_WITH_RECOVERY and not has_recovery:
        raise ValueError("profile requires at least one recovery")
    if profile not in _PROFILES_WITH_RECOVERY and has_recovery:
        raise ValueError("profile must not have recovery")


def _expected_rows(profile: str) -> set[tuple[str, str]]:
    rows: set[tuple[str, str]] = set()
    for tool in _PROFILE_TOOLS[profile]:
        rows.add(("tools/call", tool))
    for method, name in _EXTRA_METHODS.get(profile, []):
        rows.add((method, name))
    return rows


def _compute_receipt_hash(receipt: dict) -> str:
    canonical = json.dumps(receipt, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return _sha256_str(canonical)


def verify(wheel: Path, windows: Path, linux: Path) -> dict:
    if not wheel.is_file():
        raise ValueError("wheel path is not a file")
    if not windows.is_file():
        raise ValueError("windows receipt path is not a file")
    if not linux.is_file():
        raise ValueError("linux receipt path is not a file")

    wheel_sha256 = _sha256_file(wheel)

    win_receipt = _load_strict(windows)
    lin_receipt = _load_strict(linux)

    _validate_receipt(win_receipt, wheel_sha256, "Windows", "AMD64")
    _validate_receipt(lin_receipt, wheel_sha256, "Linux", "x86_64")

    win_hash = _compute_receipt_hash(win_receipt)
    lin_hash = _compute_receipt_hash(lin_receipt)

    result: dict[str, Any] = {
        "wheel_sha256": wheel_sha256,
        "receipt_hashes": {
            "windows": win_hash,
            "linux": lin_hash,
        },
        "platforms": {
            "windows": {
                "python": win_receipt["python"],
                "system": win_receipt["system"],
                "machine": win_receipt["machine"],
            },
            "linux": {
                "python": lin_receipt["python"],
                "system": lin_receipt["system"],
                "machine": lin_receipt["machine"],
            },
        },
        "profiles": {},
    }

    all_profiles = sorted(_PROFILE_TOOLS.keys())
    for profile in all_profiles:
        win_ops = {(r["method"], r["name"]): r for r in win_receipt["profiles"][profile]["operations"]}
        lin_ops = {(r["method"], r["name"]): r for r in lin_receipt["profiles"][profile]["operations"]}
        all_keys = sorted(set(win_ops) | set(lin_ops))
        rows = []
        for key in all_keys:
            method, name = key
            win_r = win_ops.get(key, {})
            lin_r = lin_ops.get(key, {})
            rows.append({
                "method": method,
                "name": name,
                "windows": {
                    "ok": win_r.get("ok", 0),
                    "rejected": win_r.get("rejected", 0),
                    "recovered": win_r.get("recovered", 0),
                    "ok_sha256": win_r.get("ok_sha256"),
                    "rejected_sha256": win_r.get("rejected_sha256"),
                },
                "linux": {
                    "ok": lin_r.get("ok", 0),
                    "rejected": lin_r.get("rejected", 0),
                    "recovered": lin_r.get("recovered", 0),
                    "ok_sha256": lin_r.get("ok_sha256"),
                    "rejected_sha256": lin_r.get("rejected_sha256"),
                },
            })
        result["profiles"][profile] = {
            "advertised": sorted(_PROFILE_TOOLS[profile]),
            "operations": rows,
        }

    return result


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    parser.add_argument("windows_json", type=Path)
    parser.add_argument("linux_json", type=Path)
    parser.add_argument("--expect", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        result = verify(args.wheel, args.windows_json, args.linux_json)
        canonical = _canonical_json(result)
        if args.expect is not None:
            expected_text = _canonical_json(_load_strict(args.expect))
            if canonical != expected_text:
                print("output mismatch", file=sys.stderr)
                return 1
        print(canonical)
        return 0
    except (OSError, ValueError, RecursionError):
        print("verification failed", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
