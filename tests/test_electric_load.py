"""Offline arithmetic, denominator and data-integrity contracts."""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from urban_mcp_load import prepare, profiles


class LoadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = profiles.reference()

    def test_september(self):
        watts, flags = self.data
        self.assertTrue(all(len(v) == 720 for v in watts.values()))
        self.assertEqual(sum(bool(f) for f in flags), 80)
        self.assertEqual(set.union(*flags), {"school"})
        clean = profiles.historical(self.data)
        full = profiles.historical(self.data, include_flagged=True)
        self.assertEqual((clean["included_intervals"], full["included_intervals"]), (640, 720))
        self.assertEqual((clean["energy_kwh"], full["energy_kwh"]), (85134.285, 96726.504))
        self.assertEqual((clean["sum_individual_peaks_kw"], full["sum_individual_peaks_kw"]),
                         (306.264, 310.514))
        self.assertEqual(clean["coincident_peak_kw"], 282.87)
        self.assertEqual(clean["peak_utc"], "2016-09-12T12:00:00Z")
        self.assertEqual(clean["contributions_kw"]["craft"], 0.0)
        self.assertAlmostEqual(sum(clean["contributions_kw"].values()), clean["coincident_peak_kw"])
        self.assertEqual(clean["coincidence_factor"], 0.923615)
        self.assertEqual(full["end_exclusive_utc"], "2016-10-01T00:00:00Z")
        evidence = json.loads((profiles.CSV.parent / "evidence/stdio.json").read_bytes())
        self.assertEqual(evidence["unflagged"], clean)
        self.assertEqual(evidence["all_published"], full)

    def test_flags_only_apply_to_selected_sites(self):
        day = profiles.historical(self.data, day=11)
        self.assertEqual(day["included_intervals"], 3)
        self.assertEqual(len(day["hours"]), 24)
        self.assertEqual(sum(h["total_kw"] is None for h in day["hours"]), 21)
        subset = profiles.historical(self.data, sites=["craft", "institute"], day=11)
        self.assertEqual(subset["included_intervals"], 24)
        self.assertEqual(subset["flagged_intervals"], 0)
        self.assertAlmostEqual(sum(r["total_kw"] for r in subset["hours"]), subset["energy_kwh"])

    def test_missing_is_distinct_from_zero(self):
        data = {"a": [0, 0], "b": [0, 0]}
        absent = profiles.summary(prepare.START, 60, data, [{"a"}, {"b"}], False)
        zero = profiles.summary(prepare.START, 60, data, [set(), set()], False)
        self.assertIsNone(absent["energy_kwh"])
        self.assertIsNone(absent["peak_utc"])
        self.assertEqual(zero["energy_kwh"], 0)
        self.assertEqual(zero["peak_utc"], "2016-09-01T00:00:00Z")
        self.assertIsNone(zero["coincidence_factor"])
        self.assertIsNone(zero["load_factor"])

    def test_units_and_noncoincident_peaks(self):
        for unit, scale in (("MW", 0.001), ("kW", 1), ("W", 1000)):
            start, watts = profiles.operator("2024-02-29T23:30:00Z", 15, unit,
                                             {"a": [scale, 0], "b": [0, scale]})
            self.assertEqual(start, datetime(2024, 2, 29, 23, 30, tzinfo=timezone.utc))
            r = profiles.summary(start, 15, watts, [set(), set()], False)
            self.assertEqual((r["coincident_peak_kw"], r["sum_individual_peaks_kw"]), (1, 2))
            self.assertEqual((r["coincidence_factor"], r["load_factor"]), (0.5, 1))
            self.assertEqual(r["energy_kwh"], 0.5)
            self.assertEqual(r["end_exclusive_utc"], "2024-03-01T00:00:00Z")

    def test_bad_historical_requests(self):
        for bad in ([], ["school"], ["craft", "craft"], ["school", "other"]):
            with self.assertRaises(ValueError):
                profiles.historical(self.data, bad)
        for bad in (0, True, 31, "10", 1.5):
            with self.assertRaises(ValueError):
                profiles.historical(self.data, day=bad)
        with self.assertRaises(ValueError):
            profiles.historical(self.data, include_flagged=1)

    def test_reject_invalid_operator_data(self):
        valid = dict(start_utc="2020-01-01T00:00:00Z", interval_minutes=15, unit="kW",
                     series={"a": [1, 2], "b": [3, 4]})
        for change in [dict(start_utc="2020-02-30T00:00:00Z"), dict(start_utc="2020-01-01T00:01:00Z"),
                       dict(start_utc="2020-01-01T00:00:00"), dict(interval_minutes=30), dict(unit="kWh"),
                       dict(series={"a": [1, 2]}), dict(series={"a": [1, 2], "b": [1, 2, 3]}),
                       dict(series={"id space": [1, 2], "b": [1, 2]}),
                       dict(series={"a": [0] * 673, "b": [0] * 673})]:
            with self.assertRaises(ValueError):
                profiles.operator(**{**valid, **change})
        for bad in (None, True, math.nan, math.inf, -1, 0.0001, 1000001, "2"):
            with self.assertRaises(ValueError):
                profiles.operator(**{**valid, "series": {"a": [0, bad], "b": [0, 1]}})

    def test_counter_resets_and_changed_files(self):
        self.assertEqual(prepare.increment({"a": "1.000"}, {"a": "1.001"}, "a"), 1)
        for value in ("0.99", "NaN", "2.0005"):
            with self.assertRaises(ValueError):
                prepare.increment({"a": "1"}, {"a": value}, "a")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "wrong.csv"
            path.write_text("different")
            for reader in (prepare.extract, profiles.reference):
                with self.assertRaises(ValueError):
                    reader(path)
