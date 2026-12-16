"""Synthetic transfer tests for the 72-hour SWMM forcing check."""
import contextlib
import datetime as dt
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import check_swmm_rain as rain


class RainBinding(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.quality = {
            "flow_units": "CMS", "counts": {"raingages": 2, "subcatchments": 2},
            "event": {
                "start_local": "2020-12-31T00:00:00", "end_local": "2021-01-03T00:00:00",
                "timezone": "UTC", "hourly_intervals": 72, "forcing_total_mm": 1.025,
                "trace_midpoint_mm": 0.025, "trace_intervals": 1,
                "trace_total_uncertainty_mm": 0.025,
            },
        }
        records = ["interval_start_local,rainfall_mm,trace_midpoint_used"]
        series = []
        for i in range(72):
            t = dt.datetime(2020, 12, 31) + dt.timedelta(hours=i)
            value = {23: 1, 24: 0.025}.get(i, 0)
            records.append(f"{t.isoformat()},{value},{str(i == 24).lower()}")
            series.append(f"OBS_RAIN {t:%m/%d/%Y %H:%M} {value:.6f}")
        self.csv = "\n".join(records) + "\n"
        (self.root / "rainfall.csv").write_text(self.csv)
        self.model = """[OPTIONS]
FLOW_UNITS CMS
START_DATE 12/31/2020
START_TIME 00:00:00
REPORT_START_DATE 12/31/2020
REPORT_START_TIME 00:00:00
END_DATE 01/03/2021
END_TIME 00:00:00
[RAINGAGES]
G1 VOLUME 1:00 1.0 TIMESERIES OBS_RAIN
G2 VOLUME 1:00 1.0 TIMESERIES OBS_RAIN
[SUBCATCHMENTS]
A G1 outlet 1 70 10 1 0
B G2 outlet 1 30 10 1 0
[TIMESERIES]
Other 07/03/1997 00:00 0  ; existing source series
""" + "\n".join(series) + "\n"
        self.source = self.root / "original.inp"
        self.source.write_text(self.model.replace("OBS_RAIN", "Original"))
        self.quality["source_binding"] = {
            "original_model_sha256": hashlib.sha256(self.source.read_bytes()).hexdigest()
        }
        self.save_quality()
        for name in ("baseline.inp", "capacity75.inp"):
            (self.root / name).write_text(self.model)

    def save_quality(self):
        (self.root / "quality.json").write_text(json.dumps(self.quality))

    def check(self):
        return rain.check(self.source, self.root, self.root)

    def reject_changes(self, name, changes):
        source = self.csv if name == "rainfall.csv" else self.model
        for old, new in changes:
            with self.subTest(name=name, change=(old, new)):
                self.assertIn(old, source)
                (self.root / name).write_text(source.replace(old, new, 1))
                with self.assertRaises(ValueError):
                    self.check()
                (self.root / name).write_text(source)
                self.assertTrue(self.check()["rain_binding_matches"])

    def test_year_boundary_and_separate_unchanged_series(self):
        result = self.check()
        self.assertEqual(result["hours_per_model"], 72)
        self.assertEqual(result["total_mm"], "1.025")
        self.assertEqual(result["trace_uncertainty_mm"], "0.025")
        self.assertEqual(len(result["sha256"]), 5)

    def test_changed_original_and_series_collision(self):
        self.source.write_text(self.model)
        with self.assertRaisesRegex(ValueError, "model hash"):
            self.check()
        self.quality["source_binding"]["original_model_sha256"] = hashlib.sha256(
            self.source.read_bytes()).hexdigest()
        self.save_quality()
        with self.assertRaisesRegex(ValueError, "already uses"):
            self.check()

    def test_both_prepared_models_use_the_same_wrong_assignment(self):
        for name in ("baseline.inp", "capacity75.inp"):
            (self.root / name).write_text(self.model.replace("A G1", "A G2"))
        with self.assertRaisesRegex(ValueError, "assignments changed"):
            self.check()

    def test_missing_duplicate_offset_and_extra_intervals(self):
        first = "2020-12-31T00:00:00,0,false\n"
        self.reject_changes("rainfall.csv", [
            (first, ""), (first, first + first), ("T01:00:00", "T00:00:00"),
            ("T01:00:00", "T01:00:00+01:00"), ("rainfall_mm", "rainfall_inches"),
        ])

    def test_missing_negative_nonfinite_and_unrepresentable_amounts(self):
        self.reject_changes("rainfall.csv", [
            (",0,false", f",{v},false") for v in ("", "-1", "NaN", "inf", "0.0000001")
        ])

    def test_trace_flags_and_totals(self):
        self.reject_changes("rainfall.csv", [
            ("0.025,true", "0.025,false"), ("0.025,true", "0,true"),
            ("0,false", "0,"), (",1,false", ",2,false"),
        ])
        self.quality["event"]["trace_total_uncertainty_mm"] = 0
        self.save_quality()
        with self.assertRaisesRegex(ValueError, "trace_total_uncertainty_mm"):
            self.check()

    def test_no_trace_convention_needs_no_invented_midpoint(self):
        self.quality["event"].update(trace_midpoint_mm=None, trace_intervals=0,
                                     trace_total_uncertainty_mm=0)
        self.save_quality()
        with self.assertRaisesRegex(ValueError, "declared midpoint"):
            self.check()
        (self.root / "rainfall.csv").write_text(self.csv.replace("true", "false"))
        self.assertEqual(self.check()["trace_intervals"], 0)

    def test_middle_day_excludes_trace_from_selection_lower_bound(self):
        self.quality["event"].update(wet_day="2021-01-01", event_day_mm=0.025,
                                     selection_day_lower_bound_mm=0)
        self.save_quality()
        self.assertTrue(self.check()["rain_binding_matches"])
        self.quality["event"]["selection_day_lower_bound_mm"] = 0.025
        self.save_quality()
        with self.assertRaisesRegex(ValueError, "selection_day_lower_bound_mm"):
            self.check()

    def test_ambiguous_hour(self):
        class ChangingOffset(dt.tzinfo):
            def utcoffset(self, local):
                return dt.timedelta(hours=local.fold if local.hour == 2 else 0)

        self.quality["event"]["timezone"] = "Synthetic"
        self.save_quality()
        with patch.object(rain, "ZoneInfo", return_value=ChangingOffset()):
            with self.assertRaisesRegex(ValueError, "ambiguous local hour"):
                self.check()

    def test_one_input_shifts_depth_without_changing_total(self):
        self.reject_changes("capacity75.inp", [
            ("23:00 1.000000\nOBS_RAIN 01/01/2021 00:00 0.025000",
             "23:00 0.025000\nOBS_RAIN 01/01/2021 00:00 1.000000"),
            ("01/01/2021 00:00", "01/01/2021 01:00"),
            ("OBS_RAIN 01/01/2021 00:00 0.025000\n", ""),
            ("0.025000", "NaN"),
        ])

    def test_clock_units_and_disabled_or_reused_rain(self):
        self.reject_changes("baseline.inp", [
            ("CMS", "CFS"), ("END_DATE 01/03", "END_DATE 01/04"),
            ("[OPTIONS]", "[OPTIONS]\nFLOW_UNITS CMS"),
            ("[OPTIONS]", "[OPTIONS]\nIGNORE_RAINFALL YES"),
            ("[OPTIONS]", "[FILES]\nUSE RAINFALL old.dat\n[OPTIONS]"),
            ("[OPTIONS]", "[ADJUSTMENTS]\nRAINFALL 2\n[OPTIONS]"),
        ])

    def test_gauges_and_assignments(self):
        self.reject_changes("capacity75.inp", [
            ("G1 VOLUME", "G2 VOLUME"), ("1:00 1.0", "0:30 1.0"),
            ("VOLUME", "INTENSITY"), ("TIMESERIES OBS_RAIN", "TIMESERIES Other"),
            ("A G1", "A G2"), ("B G2", "B G3"), ("B G2", "a G2"),
        ])

    def test_duplicate_section_and_duplicate_reference_keys(self):
        self.reject_changes("baseline.inp", [("[TIMESERIES]", "[TIMESERIES]\n[TIMESERIES]")])
        data = json.dumps(self.quality).replace('"event":', '"event": {}, "event":')
        (self.root / "quality.json").write_text(data)
        with self.assertRaisesRegex(ValueError, "Duplicate field"):
            self.check()

    def test_cli_refuses_missing_input_without_printing_local_path(self):
        args = ["check_swmm_rain.py", "--source", str(self.source),
                "--reference", str(self.root), "--models", str(self.root)]
        (self.root / "capacity75.inp").unlink()
        with patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(rain.main(), 1)
        self.assertFalse(json.loads(out.getvalue())["rain_binding_matches"])
        self.assertNotIn(str(self.root), out.getvalue())
