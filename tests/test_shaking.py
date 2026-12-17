"""Contract, source and denominator checks for a single historical event."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from urban_mcp_shaking import overlay, prepare


class ExposureTests(unittest.TestCase):
    def test_cut_and_inventory(self):
        grid = overlay.grid()
        xs, ys, values = grid["longitude"], grid["latitude"], grid["mmi_tenths"]
        self.assertEqual((len(xs), len(ys), len(values)), (85, 91, 91))
        self.assertEqual((xs[0], xs[-1], ys[0], ys[-1]), (-99.5, -98.8, 19, 19.75))
        for axis in (xs, ys):
            self.assertEqual(axis, sorted(set(axis)))
        for row in values:
            self.assertEqual(len(row), 85)
            self.assertTrue(all(type(v) is int and 10 <= v <= 100 for v in row))
        stops = overlay.inventory()
        self.assertEqual(len(stops), 195)
        self.assertEqual(len({row["code"] for row in stops}), 195)
        self.assertEqual(set(overlay.LINES), {row["line"] for row in stops})
        self.assertEqual(sum(row["station"] == "Pantitlán" for row in stops), 4)

    def test_mixed_coverage_and_repeated_points(self):
        site = [-99.0141983243777, 19.28602227729018]
        result = overlay.points([site, [-100, 19], site], 7.4)
        self.assertEqual([p["mmi"] for p in result["points"]], [7.4, None, 7.4])
        self.assertEqual([p["index"] for p in result["points"]], [0, 1, 2])
        self.assertIsNone(result["points"][1]["meets_threshold"])
        self.assertEqual(result["counts"], dict(total=3, covered=2, unknown=1,
                                                 at_or_above=2, below=0, pct_of_covered=100,
                                                 local_range_crosses_threshold=2))
        self.assertEqual(result["points"][0]["local_range"], [7.3, 7.4])

    def test_outside_is_unknown(self):
        result = overlay.points([[-99.5001, 19], [-98.7999, 19], [-99, 18.9999], [-99, 19.7501]], 7)
        self.assertEqual(result["counts"]["unknown"], 4)
        self.assertIsNone(result["counts"]["pct_of_covered"])
        self.assertTrue(all(p["node"] is None and p["mmi"] is None for p in result["points"]))

    def test_grid_contract_synthetic(self):
        data = dict(longitude=[-2, 0], latitude=[1, 3], mmi_tenths=[[61, 72], [53, 82]])
        with patch.object(overlay, "grid", return_value=data):
            mid, edge, node = overlay.points([[-1, 2], [0, 2.5], [0, 3]], 7)["points"]
        self.assertEqual(mid["node"], [-2, 1])
        self.assertEqual(mid["mmi"], 6.1)
        self.assertTrue(mid["crosses_threshold"])
        self.assertEqual(mid["local_range"], [5.3, 8.2])
        self.assertEqual(edge["local_range"], [7.2, 8.2])
        self.assertFalse(edge["crosses_threshold"])
        self.assertEqual(node["local_range"], [8.2, 8.2])

    def test_line_denominators(self):
        summary = overlay.summary(7)
        self.assertEqual(summary["counts"]["at_or_above"], 18)
        self.assertEqual(summary["counts"]["pct_of_covered"], 9.23)
        self.assertEqual(summary["counts"]["unknown"], 0)
        self.assertEqual(summary["counts"]["local_range_crosses_threshold"], 21)
        for line, counts in summary["lines"].items():
            self.assertEqual(counts, overlay.stations(line, 7)["counts"])
            self.assertEqual(counts["total"], counts["covered"] + counts["unknown"])
            self.assertEqual(counts["covered"], counts["at_or_above"] + counts["below"])
        self.assertEqual(summary["lines"]["12"]["at_or_above"], 11)
        self.assertEqual(summary["lines"]["12"]["total"], 20)
        self.assertEqual(overlay.summary(7.1)["counts"]["at_or_above"], 8)

    def test_requests(self):
        for invalid in (True, "7", None, 0, 11, math.inf, math.nan):
            with self.assertRaises(ValueError):
                overlay.summary(invalid)
        for invalid in ([], [[-99]], [[-99, True]], [[-99, 19, 4]], [[math.nan, 19]],
                        [[19, -99]], [[181, 20]], [[-99, 19]] * 51):
            with self.assertRaises(ValueError):
                overlay.points(invalid, 7)
        for line in ("1", "C", 12, "all"):
            with self.assertRaises(ValueError):
                overlay.stations(line, 7)

    def test_reject_changed_publications(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "wrong"
            path.write_bytes(b"wrong")
            for reader in (prepare.stops, prepare.cut_grid):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    reader(path)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                prepare.checked(path, prepare.GRID, 5)
        with self.assertRaisesRegex(ValueError, "reviewed"):
            overlay.checked("grid.json", overlay.STOP_SHA)
