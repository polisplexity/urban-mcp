"""
Unit tests for launcher.urban_mcp_launcher.load_jobs
"""
import asyncio
import unittest

from launcher.urban_mcp_launcher import load_jobs


# ---------------------------------------------------------------------------
# Synthetic calculator
# ---------------------------------------------------------------------------

def _make_calculator(*, fail_on: int | None = None, call_counter: list | None = None):
    """
    Returns a synchronous calculate({"profile": profile}) function.

    Computes coincident_peak_kw as max over timestep of sum(series[k][t] / 1000)
    and energy_kwh as sum of all series values / 1000 * interval_hours.
    """
    _calls = call_counter if call_counter is not None else []

    def calculate(payload: dict) -> dict:
        profile = payload["profile"]
        series = profile["series"]
        interval_minutes = profile.get("interval_minutes", 60)
        interval_hours = interval_minutes / 60.0
        n = len(next(iter(series.values())))
        for k, v in series.items():
            if len(v) != n:
                raise ValueError(f"Unequal series lengths at key {k}")
            if not (2 <= n <= 672):
                raise ValueError(f"Series length {n} out of range")
        if not (2 <= len(series) <= 12):
            raise ValueError(f"Series count {len(series)} out of range")

        _calls.append(1)
        call_index = len(_calls)
        if fail_on is not None and call_index == fail_on:
            raise RuntimeError("Injected worker failure")

        peak = max(
            sum(series[k][t] / 1000.0 for k in series)
            for t in range(n)
        )
        total_energy = sum(
            v / 1000.0 * interval_hours
            for vals in series.values()
            for v in vals
        )
        return {"coincident_peak_kw": peak, "energy_kwh": total_energy}

    return calculate


# Canonical test profile:
# series a=[1000,2000], b=[0,2000]
# t=0: a=1kW, b=0kW → 1 kW total
# t=1: a=2kW, b=2kW → 4 kW total  ← baseline peak = 4 kW
# energy = (1000+2000+0+2000)/1000 * 1h = 5 kWh
# shift b by 1: b becomes [2000,0]
# t=0: a=1kW, b=2kW → 3 kW  ← best peak
# t=1: a=2kW, b=0kW → 2 kW
# energy = (1000+2000+2000+0)/1000 * 1h = 5 kWh (unchanged)

_PROFILE = {
    "start_utc": "2026-01-01T00:00:00Z",
    "unit": "W",
    "interval_minutes": 60,
    "series": {"a": [1000, 2000], "b": [0, 2000]},
}

_OWN1 = "a" * 32
_OWN2 = "b" * 32
_PID1 = "c" * 32
_PID2 = "d" * 32


def _mgr(calc=None, **kw):
    return load_jobs.LoadJobManager(calc or _make_calculator(), **kw)


async def _submit(mgr, owner=_OWN1, pid=_PID1, rid="req1",
                  profile=None, site="b", tms=5000):
    return await mgr.submit(owner, {
        "project_id": pid,
        "request_id": rid,
        "profile": profile or _PROFILE,
        "site": site,
        "timeout_ms": tms,
    })


async def _wait_terminal(mgr, owner, pid, job_id, maxiter=200):
    for _ in range(maxiter):
        s = await mgr.status(owner, {"project_id": pid, "job_id": job_id})
        if s["state"] in load_jobs._TERMINAL:
            return s
        await asyncio.sleep(0)
    raise TimeoutError("Job never reached terminal state")


class TestSubmitValidation(unittest.IsolatedAsyncioTestCase):

    async def test_bool_timeout_rejected(self):
        mgr = _mgr()
        with self.assertRaises(ValueError):
            await mgr.submit(_OWN1, {
                "project_id": _PID1, "request_id": "r",
                "profile": _PROFILE, "site": "b", "timeout_ms": True,
            })

    async def test_timeout_out_of_range_low(self):
        mgr = _mgr()
        with self.assertRaises(ValueError):
            await _submit(mgr, tms=0)

    async def test_timeout_out_of_range_high(self):
        mgr = _mgr()
        with self.assertRaises(ValueError):
            await _submit(mgr, tms=30001)

    async def test_extra_keys_rejected(self):
        mgr = _mgr()
        with self.assertRaises(ValueError):
            await mgr.submit(_OWN1, {
                "project_id": _PID1, "request_id": "r",
                "profile": _PROFILE, "site": "b", "timeout_ms": 100,
                "extra": 1,
            })

    async def test_missing_project_id(self):
        mgr = _mgr()
        with self.assertRaises(ValueError):
            await mgr.submit(_OWN1, {
                "request_id": "r", "profile": _PROFILE,
                "site": "b", "timeout_ms": 100,
            })

    async def test_invalid_project_id_format(self):
        mgr = _mgr()
        with self.assertRaises(ValueError):
            await _submit(mgr, pid="ZZZZ")

    async def test_invalid_request_id_chars(self):
        mgr = _mgr()
        with self.assertRaises(ValueError):
            await _submit(mgr, rid="bad key!")

    async def test_site_missing_from_series(self):
        mgr = _mgr()
        with self.assertRaises(ValueError):
            await _submit(mgr, site="nonexistent")


class TestBaselineAndSweep(unittest.IsolatedAsyncioTestCase):

    async def test_correct_rotation_minimum(self):
        mgr = _mgr()
        sub = await _submit(mgr)
        s = await _wait_terminal(mgr, _OWN1, _PID1, sub["job_id"])
        self.assertEqual(s["state"], "succeeded")
        res = await mgr.result(_OWN1, {"project_id": _PID1, "job_id": sub["job_id"]})
        self.assertAlmostEqual(res["baseline_coincident_peak_kw"], 4.0)
        self.assertAlmostEqual(res["best_coincident_peak_kw"], 3.0)
        self.assertEqual(res["best_shift"], 1)
        self.assertAlmostEqual(res["best_shift_energy_kwh"], 5.0)

    async def test_no_input_data_in_result(self):
        mgr = _mgr()
        sub = await _submit(mgr)
        await _wait_terminal(mgr, _OWN1, _PID1, sub["job_id"])
        res = await mgr.result(_OWN1, {"project_id": _PID1, "job_id": sub["job_id"]})
        for k in ("profile", "series", "site", "request_id"):
            self.assertNotIn(k, res)

    async def test_progress_tracking(self):
        # 2 points → n_shifts=1, total=2 (baseline + 1 shift)
        mgr = _mgr()
        sub = await _submit(mgr)
        job_id = sub["job_id"]
        # After at least one yield, completed should advance
        s = await _wait_terminal(mgr, _OWN1, _PID1, job_id)
        self.assertEqual(s["completed"], s["total"])
        self.assertEqual(s["total"], 2)


class TestIdempotency(unittest.IsolatedAsyncioTestCase):

    async def test_same_key_same_payload_returns_same_job(self):
        mgr = _mgr()
        s1 = await _submit(mgr)
        await _wait_terminal(mgr, _OWN1, _PID1, s1["job_id"])
        s2 = await _submit(mgr)
        self.assertEqual(s1["job_id"], s2["job_id"])

    async def test_same_key_changed_input_raises(self):
        mgr = _mgr()
        s1 = await _submit(mgr)
        await _wait_terminal(mgr, _OWN1, _PID1, s1["job_id"])
        profile2 = dict(_PROFILE, interval_minutes=30)
        with self.assertRaises(ValueError):
            await _submit(mgr, profile=profile2)

    async def test_idempotency_while_running(self):
        mgr = _mgr()
        s1 = await _submit(mgr)
        s2 = await _submit(mgr)
        self.assertEqual(s1["job_id"], s2["job_id"])
        await _wait_terminal(mgr, _OWN1, _PID1, s1["job_id"])


class TestQuotaAndIsolation(unittest.IsolatedAsyncioTestCase):

    async def test_quota_one_running_per_owner(self):
        mgr = _mgr()
        await _submit(mgr, rid="req1")
        with self.assertRaises(ValueError, msg="Quota exceeded"):
            await _submit(mgr, rid="req_different",
                          profile={
                              "start_utc": "2026-01-01T00:00:00Z",
                              "unit": "W",
                              "interval_minutes": 60,
                              "series": {"a": [1000, 2000], "b": [500, 1500]},
                          })

    async def test_two_owners_can_overlap(self):
        mgr = _mgr()
        s1 = await _submit(mgr, owner=_OWN1, pid=_PID1, rid="r1")
        s2 = await _submit(mgr, owner=_OWN2, pid=_PID2, rid="r2")
        self.assertNotEqual(s1["job_id"], s2["job_id"])
        await _wait_terminal(mgr, _OWN1, _PID1, s1["job_id"])
        await _wait_terminal(mgr, _OWN2, _PID2, s2["job_id"])

    async def test_cross_owner_isolation(self):
        mgr = _mgr()
        s1 = await _submit(mgr, owner=_OWN1, pid=_PID1, rid="r1")
        await _wait_terminal(mgr, _OWN1, _PID1, s1["job_id"])
        with self.assertRaises(KeyError):
            await mgr.status(_OWN2, {"project_id": _PID1, "job_id": s1["job_id"]})

    async def test_project_id_mismatch_raises(self):
        mgr = _mgr()
        s1 = await _submit(mgr)
        await _wait_terminal(mgr, _OWN1, _PID1, s1["job_id"])
        with self.assertRaises(ValueError):
            await mgr.status(_OWN1, {"project_id": _PID2, "job_id": s1["job_id"]})


class TestRetainedBound(unittest.IsolatedAsyncioTestCase):

    async def test_max_retained_32(self):
        mgr = _mgr()
        for i in range(load_jobs._MAX_RETAINED):
            s = await _submit(mgr, rid=f"r{i:03d}")
            await _wait_terminal(mgr, _OWN1, _PID1, s["job_id"])
        with self.assertRaises(ValueError):
            await _submit(mgr, rid="overflow")


class TestCancel(unittest.IsolatedAsyncioTestCase):

    async def test_cancel_running_job(self):
        mgr = _mgr()
        s = await _submit(mgr)
        job_id = s["job_id"]
        c = await mgr.cancel(_OWN1, {"project_id": _PID1, "job_id": job_id})
        await _wait_terminal(mgr, _OWN1, _PID1, job_id)
        final = await mgr.status(_OWN1, {"project_id": _PID1, "job_id": job_id})
        self.assertEqual(final["state"], "cancelled")

    async def test_cancel_idempotent_on_terminal(self):
        mgr = _mgr()
        s = await _submit(mgr)
        job_id = s["job_id"]
        await _wait_terminal(mgr, _OWN1, _PID1, job_id)
        # Cancel again should not raise and not change state
        for _ in range(3):
            c = await mgr.cancel(_OWN1, {"project_id": _PID1, "job_id": job_id})
            self.assertIn(c["state"], load_jobs._TERMINAL)

    async def test_cancel_then_next_job_succeeds(self):
        mgr = _mgr()
        s1 = await _submit(mgr, rid="r1")
        await mgr.cancel(_OWN1, {"project_id": _PID1, "job_id": s1["job_id"]})
        await _wait_terminal(mgr, _OWN1, _PID1, s1["job_id"])
        s2 = await _submit(mgr, rid="r2")
        await _wait_terminal(mgr, _OWN1, _PID1, s2["job_id"])
        r = await mgr.result(_OWN1, {"project_id": _PID1, "job_id": s2["job_id"]})
        self.assertEqual(r["state"], "succeeded")


class TestClose(unittest.IsolatedAsyncioTestCase):

    async def test_close_cancels_running(self):
        mgr = _mgr()
        s = await _submit(mgr)
        job_id = s["job_id"]
        await mgr.close()
        self.assertTrue(mgr._closed)
        with self.assertRaises(ValueError):
            await mgr.status(_OWN1, {"project_id": _PID1, "job_id": job_id})

    async def test_close_idempotent(self):
        mgr = _mgr()
        await mgr.close()
        await mgr.close()

    async def test_after_close_new_instance_clean(self):
        mgr1 = _mgr()
        s = await _submit(mgr1)
        await _wait_terminal(mgr1, _OWN1, _PID1, s["job_id"])
        await mgr1.close()

        mgr2 = _mgr()
        s2 = await _submit(mgr2, rid="fresh")
        await _wait_terminal(mgr2, _OWN1, _PID1, s2["job_id"])
        r = await mgr2.result(_OWN1, {"project_id": _PID1, "job_id": s2["job_id"]})
        self.assertEqual(r["state"], "succeeded")
        # Old job_id inaccessible in new session
        with self.assertRaises(KeyError):
            await mgr2.status(_OWN1, {"project_id": _PID1, "job_id": s["job_id"]})


class TestTimeout(unittest.IsolatedAsyncioTestCase):

    async def test_deadline_overrun_inside_final_calculate(self):
        calls = []
        clock_vals = iter([0.0, 0.0, 4.9, 4.9, 5.1])

        def _clock():
            try:
                return next(clock_vals)
            except StopIteration:
                return 999.0

        def calc(payload):
            calls.append(1)
            return {"energy_kwh": 10.0, "coincident_peak_kw": 5.0}

        mgr = load_jobs.LoadJobManager(calc, _clock=_clock)
        try:
            sub = await _submit(mgr, tms=5000)
            job_id = sub["job_id"]
            st = await _wait_terminal(mgr, _OWN1, _PID1, job_id)
            self.assertEqual(st["state"], "timed_out")
        finally:
            await mgr.close()

    async def test_different_projects_same_request_key_same_owner(self):
        mgr = _mgr()
        try:
            sub1 = await _submit(mgr, owner=_OWN1, pid=_PID1, rid="req1")
            id1 = sub1["job_id"]
            st1 = await _wait_terminal(mgr, _OWN1, _PID1, id1)
            sub2 = await _submit(mgr, owner=_OWN1, pid=_PID2, rid="req1")
            id2 = sub2["job_id"]
            st2 = await _wait_terminal(mgr, _OWN1, _PID2, id2)
            self.assertNotEqual(id1, id2)
            self.assertEqual(st1["state"], "succeeded")
            self.assertEqual(st2["state"], "succeeded")
        finally:
            await mgr.close()

    async def test_result_unavailable_before_success(self):
        mgr = _mgr()
        try:
            sub = await _submit(mgr, owner=_OWN1, pid=_PID1, rid="req1")
            job_id = sub["job_id"]
            r = await mgr.result(_OWN1, {"project_id": _PID1, "job_id": job_id})
            await _wait_terminal(mgr, _OWN1, _PID1, job_id)
            if r["state"] != "succeeded":
                self.assertNotIn("baseline_coincident_peak_kw", r)
        finally:
            await mgr.close()


class TestWorkerFailure(unittest.IsolatedAsyncioTestCase):

    async def test_worker_exception_marks_failed(self):
        calc = _make_calculator(fail_on=1)  # fails on first call (baseline)
        mgr = load_jobs.LoadJobManager(calc)
        s = await _submit(mgr)
        job_id = s["job_id"]
        final = await _wait_terminal(mgr, _OWN1, _PID1, job_id)
        self.assertEqual(final["state"], "failed")
        r = await mgr.result(_OWN1, {"project_id": _PID1, "job_id": job_id})
        self.assertEqual(r["state"], "failed")
        # No raw exception or input data in error message
        self.assertIn("error", r)
        self.assertNotIn("profile", r.get("error", ""))

    async def test_next_job_succeeds_after_failure(self):
        calc = _make_calculator(fail_on=1)
        mgr = load_jobs.LoadJobManager(calc)
        s1 = await _submit(mgr, rid="r1")
        await _wait_terminal(mgr, _OWN1, _PID1, s1["job_id"])
        self.assertEqual(
            (await mgr.status(_OWN1, {"project_id": _PID1, "job_id": s1["job_id"]}))["state"],
            "failed"
        )
        # Next job: calc will not fail (call 2+)
        s2 = await _submit(mgr, rid="r2")
        final = await _wait_terminal(mgr, _OWN1, _PID1, s2["job_id"])
        self.assertEqual(final["state"], "succeeded")
