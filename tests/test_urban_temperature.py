"""Offline checks of missingness, time labels and matched temperature arithmetic."""
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from urban_mcp_temperature import analysis, source


class TemperatureTest(unittest.TestCase):
    def setUp(self):
        self.rows = [
            [45292, 24, 0, -2], [45293, 1, 1, 1], [45293, 24, 24, 25],
            [45294, 1, -99, 12], [45294, 24, 20, -99], [45295, 24, -99, -99],
            [45351, 24, 1, 2], [45657, 24, 3.2, 2.1],
        ]
        self.table = source.parse(self.rows, ("A", "B"), "TEST")

    def test_pairwise_only(self):
        r = analysis.compare(self.table, 1, "A", "B")["result"]
        self.assertEqual((r["paired"], r["days_with_pairs"], r["expected"]), (3, 2, 744))
        self.assertEqual((r["absent_rows"], r["missing_both"], r["missing_left_only"],
                          r["missing_right_only"]), (738, 1, 1, 1))
        self.assertEqual((r["left_mean"], r["right_mean"], r["mean_difference"]), (8.3333, 8, 0.3333))
        self.assertEqual((r["p10"], r["p90"]), (-1, 2))
        self.assertEqual((r["left_warmer"], r["right_warmer"], r["tied"]), (1, 1, 1))
        self.assertEqual(analysis.compare(self.table, 1, "B", "A")["result"]["mean_difference"], -0.3333)

    def test_clock_and_leap_day(self):
        self.assertIn((date(2024, 2, 29), 24), self.table.rows)
        self.assertIn((date(2024, 12, 31), 24), self.table.rows)
        feb = analysis.catalog(self.table, 2)
        self.assertEqual((feb["expected_per_station"], feb["absent_rows"]), (696, 695))
        self.assertEqual(analysis.catalog(self.table, 1)["observations"], {"A": 4, "B": 4})
        self.assertEqual(analysis.compare(self.table, 12, "A", "B", 24)["result"]["mean_difference"], 1.1)

    def test_profile_preserves_gaps_and_zero(self):
        hours = analysis.profile(self.table, 1, "A", "B")["by_hour"]
        self.assertEqual([h["hour"] for h in hours], list(range(1, 25)))
        self.assertEqual(hours[0]["mean_difference"], 0)
        self.assertIsNone(hours[1]["mean_difference"])
        self.assertIsNone(hours[1]["p10"])
        self.assertEqual(hours[23]["mean_difference"], 0.5)

    def test_bad_inputs(self):
        for x in (True, "1", -1, 0, 13):
            with self.assertRaises(ValueError):
                analysis.catalog(self.table, x)
        for x in (True, "1", 0, 25, 2.5):
            with self.assertRaises(ValueError):
                analysis.compare(self.table, 1, "A", "B", x)
        for x in ("A", "C"):
            with self.assertRaises(ValueError):
                analysis.profile(self.table, 1, "A", x)

    def test_source_rejections(self):
        for r in (self.rows[0], [45291, 2, 1, 2], [45658, 1, 1, 2], [45292, 0, 0, 0],
                  [45292, 2, 1], [45292, 2, 1, float("nan")], [45292, 2, 0.01, 1],
                  [45292, 2, "", 1], [45292, 2, True, 1], [45292, 2.1, 1, 2]):
            with self.assertRaises(ValueError):
                source.parse(self.rows + [r], ("A", "B"), "TEST")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "24REDMET.zip"
            path.write_bytes(b"wrong vintage")
            with self.assertRaisesRegex(ValueError, "pinned"):
                source.load(path)

    def test_receipt_consistency(self):
        path = Path(__file__).resolve().parents[1] / "cases/urban-temperature/evidence/stdio.json"
        evidence = json.loads(path.read_bytes())
        self.assertEqual(evidence["archive_sha256"], source.ZIP_SHA)
        self.assertEqual(evidence["workbook_sha256"], source.XLS_SHA)
        self.assertEqual(evidence["source"], source.URL)
        r = evidence["example"]["result"]
        self.assertEqual(r["expected"], sum(r[k] for k in (
            "absent_rows", "missing_left_only", "missing_right_only", "missing_both", "paired")))
        self.assertEqual((r["paired"], r["expected"], r["mean_difference"]), (416, 744, 3.1887))
