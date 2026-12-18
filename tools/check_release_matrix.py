# tools/check_release_matrix.py
from __future__ import annotations
import argparse, io, json, re, sys, zipfile
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_installed_matrix as installed
import check_unified as tools
import check_gateway_families as families

_WHEEL_SHA256 = "128e3ac476048cb8fedcc66684d1165b30e73d57ad9880528b3b8d8c3af752d1"
_DISTINCT_TOOLS = 165
_SUCCESSFUL_CALLS = 183
_FAMILIES_SUCCESSES = 62
_FAMILIES_NEGATIVES = 2
_BASENAME_RE = re.compile(r'^[A-Za-z0-9._-]+$')


def _safe_basename(s: str) -> str:
    if not _BASENAME_RE.fullmatch(s) or s in (".", ".."):
        raise ValueError("invalid basename")
    return s


def _resolve_safe_dir(base: Path, name: str) -> Path:
    p = base / name
    if p.is_symlink():
        raise ValueError("symlink directory rejected")
    if not p.is_dir():
        raise ValueError("not a directory")
    return p


def _check_manifest_safe(p: Path) -> None:
    if p.is_symlink():
        raise ValueError(f"symlink file rejected: {p.name}")
    if not p.is_file():
        raise ValueError(f"not a regular file: {p.name}")


def _read_unified_mcp_from_wheel(wheel: Path) -> bytes:
    with zipfile.ZipFile(wheel, "r") as zf:
        return zf.read("urban_mcp_launcher/unified_mcp.py")


def _gateway_sha256_from_wheel(wheel: Path) -> str:
    import hashlib
    data = _read_unified_mcp_from_wheel(wheel)
    return hashlib.sha256(data).hexdigest()


def _verify_wheel_member(wheel: Path) -> str:
    sibling = Path(__file__).resolve().parent / "unified_mcp.py"
    wheel_bytes = _read_unified_mcp_from_wheel(wheel)
    if not sibling.is_file():
        raise ValueError("sibling unified_mcp.py not found")
    sibling_bytes = sibling.read_bytes()
    if wheel_bytes != sibling_bytes:
        raise ValueError("wheel member mismatch")
    import hashlib
    return hashlib.sha256(wheel_bytes).hexdigest()


def _capture_tools_summarize(records: list) -> dict:
    buf = io.StringIO()
    with redirect_stdout(buf):
        tools.summarize(records)
    return json.loads(buf.getvalue())


def _load_coverage_strict() -> dict:
    p = Path(__file__).resolve().parent.parent / "docs" / "unified-mcp-coverage.json"
    return installed._load_strict(p)


def _build_vegetation_alias_map(summary: dict) -> dict:
    veg = summary["groups"]["vegetation"]
    mun = summary["groups"]["municipal"]
    municipal_names = {n.strip() for n in mun}
    result = {}
    for name, _count in veg.items():
        if not name.startswith("vegetation_"):
            continue
        bare = name[len("vegetation_"):]
        if bare in municipal_names:
            result[name] = bare
    if len(result) != 13:
        raise ValueError(
            f"Expected exactly 13 vegetation aliases, got {len(result)}"
        )
    return dict(sorted(result.items()))


def _per_group_sha256_tools(records: list) -> dict:
    import hashlib
    group_hashes = {}
    for rec in records:
        grp = rec["group"]
        basename = rec["_basename"]
        check_path = tools.CHECKS / basename / "check.json"
        raw = check_path.read_bytes()
        if grp not in group_hashes:
            group_hashes[grp] = hashlib.sha256()
        group_hashes[grp].update(raw)
    return {grp: h.hexdigest() for grp, h in group_hashes.items()}


def _process_families(family_basenames: list[str], checks_base: Path) -> dict:
    import hashlib
    seen_groups: dict[str, str] = {}
    output: dict[str, dict] = {}

    for basename in family_basenames:
        _safe_basename(basename)
        work = _resolve_safe_dir(checks_base, basename)
        fam_json = work / "families.json"
        _check_manifest_safe(fam_json)
        group = families.verify(work)
        if group in seen_groups:
            raise ValueError(f"duplicate family group: {group}")
        seen_groups[group] = basename
        fam_data = installed._load_strict(fam_json)
        rows = fam_data.get("rows", [])
        successes = [r for r in rows if r.get("success") is True]
        negatives = [r for r in rows if r.get("success") is False]
        if len(negatives) != _FAMILIES_NEGATIVES:
            raise ValueError(f"expected {_FAMILIES_NEGATIVES} negatives in {group}")
        raw_bytes = fam_json.read_bytes()
        sha = hashlib.sha256(raw_bytes).hexdigest()
        public_successes = sorted(
            [{"method": r["method"], "name": r["name"]} for r in successes],
            key=lambda x: (x["method"], x["name"])
        )
        output[group] = {
            "families_sha256": sha,
            "rejected_count": len(negatives),
            "successes": public_successes,
        }

    expected_groups = set(families.GROUPS)
    if set(seen_groups.keys()) != expected_groups:
        raise ValueError("family groups mismatch")

    total_successes = sum(len(v["successes"]) for v in output.values())
    if total_successes != _FAMILIES_SUCCESSES:
        raise ValueError(f"expected {_FAMILIES_SUCCESSES} family successes, got {total_successes}")

    return output


def _process_tools(tool_basenames: list[str]) -> tuple[list, dict]:
    records = []
    checks_base = tools.CHECKS
    for basename in tool_basenames:
        _safe_basename(basename)
        work = _resolve_safe_dir(checks_base, basename)
        cj = work / "check.json"
        _check_manifest_safe(cj)
        rec = tools.verify(basename)
        rec["_basename"] = basename
        records.append(rec)
    return records, checks_base


def _build_gateway_section(summary: dict, records: list, alias_map: dict) -> dict:
    per_group_sha = _per_group_sha256_tools(records)
    groups_counts: dict[str, dict] = {}
    for group_name, group_info in summary.get("groups", {}).items():
        if isinstance(group_info, dict):
            groups_counts[group_name] = {"name_count": len(group_info)}
        else:
            groups_counts[group_name] = {}
    return {
        "distinct_tools": summary["distinct_tools"],
        "successful_calls": summary["successful_calls"],
        "groups": {
            grp: {name: cnt for name, cnt in summary["groups"][grp].items()}
            for grp in groups_counts
        },
        "per_group_check_sha256": per_group_sha,
        "vegetation_aliases": alias_map,
        "agent_behavior_verified": False,
        "remote_deployment_verified": False,
        "independent_qualification": False,
        "scope": ["local_stdio_gateway", "installed_local_stdio", "loopback_http"],
    }


def _compare_expect(result: dict, expect_path: Path) -> None:
    expected = installed._load_strict(expect_path)
    canon_got = installed._canonical_json(result)
    canon_exp = installed._canonical_json(expected)
    if canon_got != canon_exp:
        raise ValueError("result does not exactly match --expect baseline")


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    parser.add_argument("windows_json", type=Path)
    parser.add_argument("linux_json", type=Path)
    parser.add_argument("--tools", nargs=6, metavar="BASENAME", required=True)
    parser.add_argument("--families", nargs=5, metavar="BASENAME", required=True)
    parser.add_argument("--expect", type=Path, default=None)
    args = parser.parse_args(argv)

    try:
        for _jp in (args.windows_json, args.linux_json):
            _d = installed._load_strict(_jp)
            if not (isinstance(_d, dict)
                    and type(_d.get("schema_version")) is int
                    and _d["schema_version"] == 1):
                raise ValueError(
                    f"JSON {_jp} missing schema_version==1 (int)"
                )
        inst = installed.verify(args.wheel, args.windows_json, args.linux_json)

        actual_wheel_sha = inst.get("wheel_sha256", "")
        if actual_wheel_sha != _WHEEL_SHA256:
            raise ValueError("wheel SHA256 mismatch")

        gateway_sha = _gateway_sha256_from_wheel(args.wheel)
        _verify_wheel_member(args.wheel)

        records, checks_base = _process_tools(args.tools)
        summary = _capture_tools_summarize(records)

        coverage = _load_coverage_strict()
        if installed._canonical_json(summary) != installed._canonical_json(coverage):
            raise ValueError("tool summary does not match repository coverage baseline")

        if summary.get("distinct_tools") != _DISTINCT_TOOLS:
            raise ValueError(f"distinct_tools must be {_DISTINCT_TOOLS}")
        if summary.get("successful_calls") != _SUCCESSFUL_CALLS:
            raise ValueError(f"successful_calls must be {_SUCCESSFUL_CALLS}")

        alias_map = _build_vegetation_alias_map(summary)
        gateway_section = _build_gateway_section(summary, records, alias_map)
        gateway_section["gateway_sha256"] = gateway_sha

        families_section = _process_families(args.families, checks_base)

        result = {
            "schema_version": 1,
            "installed": inst,
            "gateway": gateway_section,
            "families": families_section,
        }

        if args.expect is not None:
            _compare_expect(result, args.expect)

        print(installed._canonical_json(result))
        return 0

    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(run())
