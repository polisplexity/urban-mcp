"""
Load job service for Urban MCP #117.
Bounded, in-memory, asyncio-native, authenticated loopback scratch sessions only.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import time
from typing import Callable

# Constants
_MAX_RETAINED = 32
_TIMEOUT_MIN = 1
_TIMEOUT_MAX = 30_000

# Schema helpers

_JOB_ID_PATTERN = r"^[0-9a-f]{32}$"
_PROJECT_ID_PATTERN = r"^[0-9a-f]{32}$"


def tools(profile_schema: dict) -> list[dict]:
    """Return four MCP tool schema dicts."""
    pid = {
        "type": "string",
        "pattern": _PROJECT_ID_PATTERN,
        "description": "32 lowercase hex project ID.",
    }
    job_id = {
        "type": "string",
        "pattern": _JOB_ID_PATTERN,
        "description": "32 lowercase hex job ID.",
    }
    return [
        {
            "name": "submit_load_job",
            "description": (
                "Submit a CPU-intensive coincident-peak minimisation sweep "
                "over synthetic electricity demand data. "
                "Identical project/request_id/payload returns cached result. "
                "Quota: one running job per session."
            ),
            "annotations": {
                "readOnlyHint": False,
                "destructiveHint": False,
                "openWorldHint": False,
            },
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project_id": pid,
                    "request_id": {
                        "type": "string",
                        "pattern": r"^[A-Za-z0-9_\-]{1,64}$",
                        "description": "Short safe ASCII idempotency key.",
                    },
                    "profile": profile_schema,
                    "site": {
                        "type": "string",
                        "pattern": "^[a-z][a-z0-9_]{0,23}$",
                        "description": "Series key whose load will be cyclically shifted.",
                    },
                    "timeout_ms": {
                        "type": "integer",
                        "minimum": _TIMEOUT_MIN,
                        "maximum": _TIMEOUT_MAX,
                        "description": "Wall-clock deadline in milliseconds (1..30 000).",
                    },
                },
                "required": ["project_id", "request_id", "profile", "site", "timeout_ms"],
                "additionalProperties": False,
            },
        },
        {
            "name": "load_job_status",
            "description": "Return current state, completed steps and total steps for a load job.",
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "openWorldHint": False,
            },
            "inputSchema": {
                "type": "object",
                "properties": {"project_id": pid, "job_id": job_id},
                "required": ["project_id", "job_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "cancel_load_job",
            "description": "Cancel a running load job. Idempotent on terminal states.",
            "annotations": {
                "readOnlyHint": False,
                "destructiveHint": True,
                "openWorldHint": False,
            },
            "inputSchema": {
                "type": "object",
                "properties": {"project_id": pid, "job_id": job_id},
                "required": ["project_id", "job_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "load_job_result",
            "description": (
                "Retrieve result of a succeeded load job: "
                "baseline and best coincident peak kW, best shift index and energy kWh."
            ),
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "openWorldHint": False,
            },
            "inputSchema": {
                "type": "object",
                "properties": {"project_id": pid, "job_id": job_id},
                "required": ["project_id", "job_id"],
                "additionalProperties": False,
            },
        },
    ]


# Internal state
_TERMINAL = {"succeeded", "cancelled", "timed_out", "failed"}


class _Job:
    __slots__ = (
        "job_id", "project_id", "owner", "request_id", "digest",
        "site", "n_shifts", "timeout_ms",
        "state", "completed", "total",
        "result", "error",
        "_task", "_cancel_requested",
    )

    def __init__(
        self,
        job_id: str,
        project_id: str,
        owner: str,
        request_id: str,
        digest: str,
        site: str,
        n_shifts: int,
        timeout_ms: int,
    ) -> None:
        self.job_id = job_id
        self.project_id = project_id
        self.owner = owner
        self.request_id = request_id
        self.digest = digest
        self.site = site
        self.n_shifts = n_shifts
        self.timeout_ms = timeout_ms
        self.state = "pending"
        self.completed = 0
        self.total = n_shifts + 1  # baseline + shifts
        self.result: dict | None = None
        self.error: str | None = None
        self._task: asyncio.Task | None = None
        self._cancel_requested = False

    def is_terminal(self) -> bool:
        return self.state in _TERMINAL


# Digest
def _canonical_digest(profile: dict, site: str, timeout_ms: int) -> str:
    blob = json.dumps(
        {"profile": profile, "site": site, "timeout_ms": timeout_ms},
        sort_keys=True,
        ensure_ascii=True,
    ).encode()
    return hashlib.sha256(blob).hexdigest()


# Validation
def _validate_submit_args(args: dict) -> None:
    for key in ("project_id", "request_id", "profile", "site", "timeout_ms"):
        if key not in args:
            raise ValueError(f"Missing required key: {key}")
    if set(args) - {"project_id", "request_id", "profile", "site", "timeout_ms"}:
        raise ValueError("Extra keys not allowed.")
    pid = args["project_id"]
    if not isinstance(pid, str) or len(pid) != 32 or not all(c in "0123456789abcdef" for c in pid):
        raise ValueError("project_id must be 32 lowercase hex.")
    rid = args["request_id"]
    if not isinstance(rid, str) or not rid or len(rid) > 64:
        raise ValueError("request_id must be non-empty string up to 64 chars.")
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-")
    if not all(c in allowed for c in rid):
        raise ValueError("request_id contains invalid characters.")
    tms = args["timeout_ms"]
    if isinstance(tms, bool) or not isinstance(tms, int):
        raise ValueError("timeout_ms must be an integer (not bool).")
    if not (_TIMEOUT_MIN <= tms <= _TIMEOUT_MAX):
        raise ValueError(f"timeout_ms must be {_TIMEOUT_MIN}..{_TIMEOUT_MAX}.")
    if not isinstance(args["profile"], dict):
        raise ValueError("profile must be a dict.")
    import re

    if (
        not isinstance(args["site"], str)
        or not args["site"]
        or not re.fullmatch(r"[a-z][a-z0-9_]{0,23}", args["site"])
    ):
        raise ValueError(
            "site must be a non-empty string matching [a-z][a-z0-9_]{0,23}."
        )


def _validate_job_args(args: dict) -> None:
    for key in ("project_id", "job_id"):
        if key not in args:
            raise ValueError(f"Missing required key: {key}")
    if set(args) - {"project_id", "job_id"}:
        raise ValueError("Extra keys not allowed.")
    for key in ("project_id", "job_id"):
        v = args[key]
        if not isinstance(v, str) or len(v) != 32 or not all(c in "0123456789abcdef" for c in v):
            raise ValueError(f"{key} must be 32 lowercase hex.")


# Manager
class LoadJobManager:
    """
    One instance per scratch session. All public methods are coroutines.
    All state mutations happen in one event loop; no threading.
    """

    def __init__(self, calculate: Callable[[dict], dict], *, _clock: Callable[[], float] | None = None) -> None:
        self._calculate = calculate
        self._clock: Callable[[], float] = _clock or time.monotonic
        # owner -> list[_Job]
        self._jobs: dict[str, list[_Job]] = {}
        self._by_key: dict[tuple[str, str, str], _Job] = {}
        self._closed = False

    # Public API (all coroutines, return plain dicts)

    async def submit(self, owner: str, args: dict) -> dict:
        self._assert_open()
        _validate_submit_args(args)

        project_id = args["project_id"]
        request_id = args["request_id"]
        profile = args["profile"]
        site = args["site"]
        timeout_ms = args["timeout_ms"]

        digest = _canonical_digest(profile, site, timeout_ms)
        key = (owner, args["project_id"], args["request_id"])

        # Idempotency check
        existing = self._by_key.get(key)
        if existing is not None:
            if existing.digest != digest:
                raise ValueError(
                    "request_id already used with different payload for this project."
                )
            return {"job_id": existing.job_id, "state": existing.state}

        all_jobs = [j for jlist in self._jobs.values() for j in jlist]
        running = [j for j in all_jobs if j.state == "running" and j.owner == owner]
        if running:
            raise ValueError("Quota exceeded: one running job per session owner.")

        # Retained cap
        owner_jobs = self._jobs.get(owner, [])
        if len(owner_jobs) >= _MAX_RETAINED:
            raise ValueError(f"Max {_MAX_RETAINED} retained jobs per owner reached.")

        series = profile.get("series", {})
        if not isinstance(series, dict) or site not in series:
            raise ValueError(f"Site '{site}' not found in profile series.")
        site_series = series[site]
        if not isinstance(site_series, list):
            raise ValueError("Series values must be lists.")
        n_points = len(site_series)
        n_shifts = max(0, n_points - 1)

        job_id = secrets.token_hex(16)
        job = _Job(
            job_id=job_id,
            project_id=project_id,
            owner=owner,
            request_id=request_id,
            digest=digest,
            site=site,
            n_shifts=n_shifts,
            timeout_ms=timeout_ms,
        )

        if owner not in self._jobs:
            self._jobs[owner] = []
        self._jobs[owner].append(job)
        self._by_key[key] = job

        # Snapshot profile (do not retain after termination; keep copy for now)
        profile_snapshot = json.loads(json.dumps(profile))

        deadline = self._clock() + job.timeout_ms / 1000.0
        task = asyncio.get_event_loop().create_task(
            self._run_job(job, profile_snapshot, deadline),
            name=f"load_job_{job_id}",
        )
        job._task = task
        job.state = "running"

        return {"job_id": job_id, "state": job.state}

    async def status(self, owner: str, args: dict) -> dict:
        self._assert_open()
        _validate_job_args(args)
        job = self._find_job(owner, args["project_id"], args["job_id"])
        return {"job_id": job.job_id, "state": job.state,
                "completed": job.completed, "total": job.total}

    async def cancel(self, owner: str, args: dict) -> dict:
        self._assert_open()
        _validate_job_args(args)
        job = self._find_job(owner, args["project_id"], args["job_id"])
        if not job.is_terminal():
            self._transition(job, "cancelled")
            job._cancel_requested = True
            if job._task and not job._task.done():
                job._task.cancel()
                await asyncio.gather(job._task, return_exceptions=True)
        return {"job_id": job.job_id, "state": job.state}

    async def result(self, owner: str, args: dict) -> dict:
        self._assert_open()
        _validate_job_args(args)
        job = self._find_job(owner, args["project_id"], args["job_id"])
        if job.state != "succeeded":
            return {"job_id": job.job_id, "state": job.state,
                    "error": job.error or "Job not succeeded."}
        return {"job_id": job.job_id, "state": job.state, **job.result}

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        all_jobs = [j for jlist in self._jobs.values() for j in jlist]
        tasks = []
        for job in all_jobs:
            if not job.is_terminal():
                job._cancel_requested = True
                if job._task and not job._task.done():
                    job._task.cancel()
                    tasks.append(job._task)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._jobs.clear()
        self._by_key.clear()

    # Internal

    def _assert_open(self) -> None:
        if self._closed:
            raise ValueError("LoadJobManager is closed.")

    def _find_job(self, owner: str, project_id: str, job_id: str) -> _Job:
        for job in self._jobs.get(owner, []):
            if job.job_id == job_id:
                if job.project_id != project_id:
                    raise ValueError("project_id mismatch for this job.")
                return job
        raise KeyError(f"Job {job_id} not found.")

    async def _run_job(self, job: _Job, profile: dict, deadline: float) -> None:
        try:
            original = list(profile["series"][job.site])
            best_peak = None
            best_shift = 0
            best_energy = None
            baseline_peak = None
            for shift in range(job.n_shifts + 1):
                if self._clock() >= deadline:
                    self._transition(job, "timed_out")
                    return
                rotated = original[-shift:] + original[:-shift] if shift else list(original)
                snap = {k: (list(v) if k == job.site else v)
                        for k, v in profile["series"].items()}
                snap[job.site] = rotated
                payload = {"profile": {**profile, "series": snap}}
                r = self._calculate(payload)
                if self._clock() >= deadline:
                    self._transition(job, "timed_out")
                    return
                peak = r["coincident_peak_kw"]
                energy = r["energy_kwh"]
                if shift == 0:
                    baseline_peak = peak
                if best_peak is None or peak < best_peak:
                    best_peak = peak
                    best_shift = shift
                    best_energy = energy
                job.completed += 1
                if job.completed < job.total:
                    await asyncio.sleep(0)
            job.result = {
                "baseline_coincident_peak_kw": baseline_peak,
                "best_coincident_peak_kw": best_peak,
                "best_shift": best_shift,
                "best_shift_energy_kwh": best_energy,
            }
            self._transition(job, "succeeded")
        except asyncio.CancelledError:
            self._transition(job, "cancelled")
        except Exception:
            self._transition(job, "failed", error="calculation error")

    def _transition(self, job: _Job, state: str, *, error: str | None = None) -> None:
        if job.is_terminal():
            return
        job.state = state
        if error:
            job.error = error
        if state != "succeeded":
            job.result = None
