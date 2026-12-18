# tools/check_candidate.py
"""Urban MCP #120 – offline upgrade/rollback rehearsal. Engineering candidate only."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASELINE_VERSION = "0.9.0.dev5"
CANDIDATE_VERSION = "1.0.0rc1"
BASELINE_SHA256 = "369670ace2c226bf0f9c20046f4d4200d3e683c4ca24ab017649b92049a2bce9"
WHEEL_RE = re.compile(r"^urban_mcp-(.+)-py3-none-any\.whl$")


# ---------------------------------------------------------------------------
# Loader – deferred so -I works
# ---------------------------------------------------------------------------

def _load_launcher():
    parent = Path(__file__).resolve().parent.parent
    if str(parent) not in sys.path:
        sys.path.insert(0, str(parent))
    from tools.check_launcher import (  # type: ignore
        require, clean_environment, check_projects, client_session, answer,
    )
    return require, clean_environment, check_projects, client_session, answer


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _venv_bin(prefix: Path) -> tuple[Path, str]:
    if sys.platform == "win32":
        return prefix / "Scripts" / "python.exe", str(prefix / "Scripts" / "urban-mcp.exe")
    return prefix / "bin" / "python", str(prefix / "bin" / "urban-mcp")


def _run(python: Path, *args: str, env: dict, cwd: Path, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(python), *args],
        capture_output=True, text=True, env=env, cwd=str(cwd),
        timeout=timeout, check=True,
    )


def _run_cmd(cmd: str, *args: str, env: dict, cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        [cmd, *args],
        capture_output=True, text=True, env=env, cwd=str(cwd),
        timeout=timeout, check=True,
    )


def _inside_git(path: Path) -> bool:
    cur = path.resolve()
    for ancestor in [cur, *cur.parents]:
        if (ancestor / ".git").exists():
            return True
    return False


def _validate_wheel(path: Path, expected_version: str, expected_sha: str | None, require) -> str:
    require(path.exists(), f"Wheel not found: {path.name}")
    require(not path.is_symlink(), f"Wheel must not be a symlink: {path.name}")
    require(path.is_file(), f"Wheel must be a regular file: {path.name}")
    m = WHEEL_RE.match(path.name)
    require(m is not None, f"Wrong wheel basename: {path.name}")
    require(m.group(1) == expected_version,
            f"Version mismatch in filename: got {m.group(1)}, want {expected_version}")
    digest = _sha256(path)
    if expected_sha is not None:
        require(digest == expected_sha,
                f"SHA256 mismatch for {path.name}: got {digest}, want {expected_sha}")
    return digest


def _storage_snapshot(storage: Path, require) -> dict:
    snapshot: dict[str, str | None] = {}
    for item in sorted(storage.rglob("*")):
        require(not item.is_symlink(), f"Unexpected symlink in storage: {item}")
        rel = str(item.relative_to(storage))
        snapshot[rel] = _sha256(item) if item.is_file() else None
    return snapshot


def _install_wheel(python: Path, wheel: Path, env: dict, work: Path, require):
    digest_before = _sha256(wheel)
    _run(python, "-I", "-m", "pip",
         "--isolated", "--disable-pip-version-check", "--no-cache-dir",
         "install", "--no-index", "--no-deps", "--force-reinstall", str(wheel),
         env=env, cwd=work)
    digest_after = _sha256(wheel)
    require(digest_before == digest_after,
            f"Wheel hash changed during install: {wheel.name}")


def _verify_version(cmd: str, expected: str, env: dict, work: Path, require):
    r = _run_cmd(cmd, "--version", env=env, cwd=work)
    out = r.stdout.strip()
    require(out == f"urban-mcp {expected}",
            f"Version check failed: got '{out}', want 'urban-mcp {expected}'")


def _verify_doctor(cmd: str, env: dict, work: Path, require):
    r = _run_cmd(cmd, "doctor", "--json", env=env, cwd=work)
    data = json.loads(r.stdout)
    require(data.get("ok") is True, f"doctor --json not ok: {data}")


def _setup_entry(cmd: str, storage: Path, env: dict, work: Path, require):
    r = _run_cmd(cmd, "--projects-root", str(storage), "setup", "--client", "json",
                 env=env, cwd=work)
    data = json.loads(r.stdout)
    entry = data["mcpServers"]["urban_mcp"]
    require(Path(entry["command"]).resolve() == Path(cmd).resolve(),
            "Entry command path mismatch")
    require(entry["args"] == ["--projects-root", str(storage), "serve"],
            f"Entry args mismatch: {entry['args']}")
    return entry


# ---------------------------------------------------------------------------
# Async contract check
# ---------------------------------------------------------------------------

async def _check_contract(entry, env, version, work, require, client_session, answer):
    async with client_session(entry, env, version, work) as (rpc, names):
        listing = answer(await rpc("tools/call", name="list_projects", arguments={}))
        require(listing["selected_project_id"] is None,
                "selected_project_id should be None at start")
        projects = listing["projects"]
        pids = [r["project_id"] for r in projects]
        require(len(pids) == 2, f"Expected 2 projects, got {len(pids)}")
        require(len(set(pids)) == 2, "Project IDs not distinct")
        for row in projects:
            pid = row["project_id"]
            sel = answer(await rpc("tools/call", name="select_project",
                                   arguments={"project_id": pid}))
            require(sel["selected_project_id"] == pid, "Selection failed")
        summary = answer(await rpc("tools/call", name="starter_load_summary", arguments={}))
        require(summary["energy_kwh"] == 6.5,
                f"energy_kwh: {summary.get('energy_kwh')}")
        require(summary["coincident_peak_kw"] == 8,
                f"coincident_peak_kw: {summary.get('coincident_peak_kw')}")
        return projects


# ---------------------------------------------------------------------------
# Main rehearsal
# ---------------------------------------------------------------------------

def run_rehearsal(baseline_wheel: Path, candidate_wheel: Path,
                  work_parent: Path | None, trusted_sha: str):
    require, clean_environment, check_projects, client_session, answer = _load_launcher()

    candidate_digest = trusted_sha.strip().lower()
    require(
        re.fullmatch(r"[0-9a-f]{64}", candidate_digest) is not None,
        "sha256 must be exactly 64 lowercase hex characters",
    )

    baseline_wheel = baseline_wheel.absolute()
    candidate_wheel = candidate_wheel.absolute()

    require(not baseline_wheel.is_symlink(), "baseline wheel path must not be a symlink")
    require(not candidate_wheel.is_symlink(), "candidate wheel path must not be a symlink")
    require(
        baseline_wheel.name == f"urban_mcp-{BASELINE_VERSION}-py3-none-any.whl",
        "baseline wheel filename does not match expected pattern",
    )
    require(
        candidate_wheel.name == f"urban_mcp-{CANDIDATE_VERSION}-py3-none-any.whl",
        "candidate wheel filename does not match expected pattern",
    )

    baseline_digest = _validate_wheel(baseline_wheel, BASELINE_VERSION, BASELINE_SHA256, require)
    _validate_wheel(candidate_wheel, CANDIDATE_VERSION, candidate_digest, require)

    if work_parent is not None:
        resolved_parent = work_parent.resolve()
        require(resolved_parent.is_dir(), "work parent must be an existing directory")
        require(not _inside_git(resolved_parent), "work parent must not be inside a Git repository")

    else:
        resolved_parent = None

    # Work directory – outside git
    work_root_ctx = (tempfile.TemporaryDirectory(dir=resolved_parent)
                     if resolved_parent else tempfile.TemporaryDirectory())
    with work_root_ctx as _tmp:
        root = Path(_tmp)
        require(not _inside_git(root), "Temp work dir must not be inside a git repository")

        env = clean_environment(root)

        work = root / "work dir with spaces"
        work.mkdir(parents=True)
        storage = root / "storage dir with spaces"
        storage.mkdir(parents=True)

        prefix = root / "venv"
        subprocess.run(
            [sys.executable, "-I", "-m", "venv", str(prefix)],
            cwd=work,
            env=env,
            check=True,
            timeout=90,
            capture_output=True,
        )
        python, cmd = _venv_bin(prefix)

        private_baseline = root / baseline_wheel.name
        private_candidate = root / candidate_wheel.name
        shutil.copy2(baseline_wheel, private_baseline)
        shutil.copy2(candidate_wheel, private_candidate)

        require(not private_baseline.is_symlink(), "private baseline copy must not be a symlink")
        require(not private_candidate.is_symlink(), "private candidate copy must not be a symlink")

        def _revalidate_baseline():
            _validate_wheel(private_baseline, BASELINE_VERSION, BASELINE_SHA256, require)

        def _revalidate_candidate():
            _validate_wheel(private_candidate, CANDIDATE_VERSION, candidate_digest, require)

        print(f"PHASE install-baseline version={BASELINE_VERSION} digest={baseline_digest}")
        _revalidate_baseline()
        _install_wheel(python, private_baseline, env, work, require)
        _revalidate_baseline()
        _verify_version(cmd, BASELINE_VERSION, env, work, require)
        _verify_doctor(cmd, env, work, require)
        entry_baseline = _setup_entry(cmd, storage, env, work, require)
        asyncio.run(check_projects(entry_baseline, env, BASELINE_VERSION, work))
        storage_snap = _storage_snapshot(storage, require)
        require(len(storage_snap) > 0, "Storage empty after project creation")
        meta_baseline = asyncio.run(
            _check_contract(entry_baseline, env, BASELINE_VERSION, work, require, client_session, answer)
        )
        snap_baseline_after = _storage_snapshot(storage, require)
        require(storage_snap == snap_baseline_after, "storage changed unexpectedly during baseline contract check")
        require(len(meta_baseline) > 0, "baseline contract check returned no metadata")
        print(f"PASS baseline version={BASELINE_VERSION} digest={baseline_digest}")

        print(f"PHASE upgrade-to-candidate version={CANDIDATE_VERSION} digest={candidate_digest}")
        _revalidate_candidate()
        _install_wheel(python, private_candidate, env, work, require)
        _revalidate_candidate()
        _verify_version(cmd, CANDIDATE_VERSION, env, work, require)
        _verify_doctor(cmd, env, work, require)
        entry_candidate = _setup_entry(cmd, storage, env, work, require)
        require(entry_candidate == entry_baseline, "entry mismatch after upgrade to candidate")
        snap_after_upgrade = _storage_snapshot(storage, require)
        require(snap_after_upgrade == storage_snap, "Storage changed after upgrade")
        meta_candidate = asyncio.run(
            _check_contract(entry_candidate, env, CANDIDATE_VERSION, work, require, client_session, answer)
        )
        snap_candidate_after = _storage_snapshot(storage, require)
        require(snap_after_upgrade == snap_candidate_after, "storage changed unexpectedly during candidate contract check")
        require(meta_candidate == meta_baseline, "metadata mismatch between baseline and candidate")
        print(f"PASS candidate version={CANDIDATE_VERSION} digest={candidate_digest}")

        print(f"PHASE rollback-to-baseline version={BASELINE_VERSION} digest={baseline_digest}")
        _revalidate_baseline()
        _install_wheel(python, private_baseline, env, work, require)
        _revalidate_baseline()
        _verify_version(cmd, BASELINE_VERSION, env, work, require)
        _verify_doctor(cmd, env, work, require)
        entry_rollback = _setup_entry(cmd, storage, env, work, require)
        require(entry_rollback == entry_baseline, "entry mismatch after rollback to baseline")
        snap_rollback_before = _storage_snapshot(storage, require)
        meta_rollback = asyncio.run(
            _check_contract(entry_rollback, env, BASELINE_VERSION, work, require, client_session, answer)
        )
        snap_rollback_after = _storage_snapshot(storage, require)
        require(snap_rollback_before == snap_rollback_after, "storage changed unexpectedly during rollback contract check")
        require(meta_rollback == meta_baseline, "metadata mismatch after rollback")
        require(snap_rollback_after == snap_baseline_after, "storage snapshot after rollback differs from post-baseline snapshot")
        print(f"PASS rollback version={BASELINE_VERSION} digest={baseline_digest}")


def main():
    parser = argparse.ArgumentParser(description="Urban MCP candidate rehearsal")
    parser.add_argument("baseline_wheel", type=Path)
    parser.add_argument("candidate_wheel", type=Path)
    parser.add_argument("--work", dest="work", type=Path, default=None)
    parser.add_argument("--sha256", dest="sha256", required=True)
    args = parser.parse_args()
    try:
        run_rehearsal(args.baseline_wheel, args.candidate_wheel, args.work, args.sha256)
    except Exception:
        sys.stderr.write("Rehearsal failed. Review output above for details.\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
