"""Distance boundary, order, limits and selection semantics without a GIS runtime."""
import unittest

from urban_mcp_case.nearby import rank, validate


class NearbyTests(unittest.TestCase):
    def test_round_only_after_filter_and_order(self):
        rows = [(13, 24, {"unit_id": 8}), (10, 25.0001, {"unit_id": 1}),
                (10, 24.9999, {"unit_id": 9})]
        result = rank((10, 20), rows, 5, 2)
        self.assertEqual(result, {"within_radius": 2, "truncated": False, "results": [
            {"unit_id": 9, "distance_m": 5.0}, {"unit_id": 8, "distance_m": 5.0}]})

    def test_colocated_units_tie_by_numeric_id_before_limit(self):
        rows = [(1, 1, {"unit_id": key}) for key in (12, 7, 2)]
        result = rank((1, 1), rows, 1, 2)
        self.assertEqual(result["within_radius"], 3)
        self.assertTrue(result["truncated"])
        self.assertEqual([r["unit_id"] for r in result["results"]], [2, 7])
        self.assertEqual(rank((4, 5), rows, 1, 2), {
            "within_radius": 0, "truncated": False, "results": []})

    def test_exact_ids_and_bounds(self):
        self.assertEqual(validate(24.94, 60.17, [813, 703, 813], 10000, 20), [703, 813])
        self.assertEqual(validate(24, 60, [813], 1, 1), [813])
        for index, values in enumerate((
            [False, "24", float("nan"), -181], [91, float("inf"), None],
            [[], [True], [0], [1.0], ["1"], [1]*11, None],
            [0, 10001, True, 3.5], [0, 21, True, 10.0],
        )):
            for value in values:
                args = [24.94, 60.17, [813], 1000, 10]
                args[index] = value
                with self.subTest(args=args), self.assertRaises(ValueError):
                    validate(*args)
