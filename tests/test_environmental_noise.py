"""Exercise the committed public fixture without a server or network."""
import math
import unittest

from urban_mcp_noise import levels, prepare


class NoiseTests(unittest.TestCase):
    def test_digest_and_revision(self):
        raw = levels.FILE.read_bytes()
        self.assertEqual(len(levels.parse(raw)), 31)
        with self.assertRaisesRegex(ValueError, "digest"):
            levels.parse(raw.replace(b"RF-01", b"RF-02"))
        with self.assertRaisesRegex(ValueError, "archive"):
            prepare.extract(raw)

    def test_month_index_and_coverage(self):
        for code in levels.reference():
            data = levels.station(code)
            self.assertEqual([r["month"] for r in data["rows"]], list(levels.MONTHS))
            count = 23 if code == "RF-03" else 24
            self.assertEqual(data["observed_months"], dict.fromkeys(levels.PERIODS, count))
            self.assertEqual(data["name_changed"], code == "RF-18")
        for k in levels.PERIODS:
            jan = levels.monthly("2024-01", k)
            self.assertEqual((jan["observed"], jan["total"]), (30, 31))
            self.assertIsNone(jan["rows"][-1]["db"])
            self.assertEqual(jan["rows"][-1]["station"], "RF-03")

    def test_distinct_metrics_and_ties(self):
        row = levels.station("RF-01")["rows"][21]
        self.assertEqual([row[k] for k in ("Ld", "Le", "Ln", "LAeq")], [66.5, 65.8, 71.3, 68.7])
        oct_rows = levels.monthly("2025-10")["rows"]
        self.assertEqual([(r["station"], r["db"]) for r in oct_rows[:3]],
                         [("RF-01", 71.3), ("RF-02", 65.5), ("RF-06", 65.5)])

    def test_two_distinct_exclusions(self):
        data = levels.change("2024-01", "2025-02")
        self.assertEqual(data["paired"], 29)
        rows = {r["station"]: r for r in data["rows"]}
        self.assertEqual(rows["RF-03"]["excluded"], "missing_level")
        self.assertEqual(rows["RF-18"]["excluded"], "station_label_changed")
        self.assertIsNone(rows["RF-03"]["delta_db"])
        self.assertIsNone(rows["RF-18"]["delta_db"])
        self.assertEqual(levels.change("2024-10", "2025-10")["rows"][0]["delta_db"], 8.7)
        self.assertEqual(levels.change("2025-02", "2025-03")["paired"], 31)

    def test_query_contract(self):
        for args in [("2023-12", "Ln"), ("2025-1", "Le"), ("2025-10", "Lden")]:
            with self.assertRaises(ValueError):
                levels.monthly(*args)
        for earlier in ("2024-01", "2024-03"):
            with self.assertRaises(ValueError):
                levels.change(earlier, "2024-01")
        with self.assertRaises(ValueError):
            levels.station("RF-07")

    def test_energy_and_midnight(self):
        start = "2024-02-29T23:00:00Z"
        value = levels.equivalent(start, [50, 70], [2700, 900])
        self.assertAlmostEqual(value["laeq_db"], 50 + 10 * math.log10(25.75), places=6)
        self.assertEqual(value["end_exclusive_utc"], "2024-03-01T00:00:00Z")
        self.assertEqual(levels.equivalent(start, [70, 50], [900, 2700]), value)
        self.assertEqual(levels.equivalent(start, [55.5] * 288, [300] * 288)["laeq_db"], 55.5)

    def test_interval_validation(self):
        for start in ["2025-02-29T23:00:00Z", "2025-01-01", "9999-12-31T23:59:59Z"]:
            with self.assertRaises(ValueError):
                levels.equivalent(start, [60], [1])
        for db, seconds in [
            ([], []), ([2], []), ([2] * 289, [2] * 289), ([2], [True]), ([False], [1]),
            ([60], [0]), ([60], [86401]), ([float("nan")], [1]), ([float("inf")], [1]),
            ([201], [60]), ([-51], [60]), ([80], [1.2]), (["60"], [1]),
        ]:
            with self.assertRaises(ValueError):
                levels.equivalent("2025-01-01T00:00:00Z", db, seconds)
