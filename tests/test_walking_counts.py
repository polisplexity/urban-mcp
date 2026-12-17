"""Synthetic route overlap and interval arithmetic, without GIS dependencies."""
import unittest

from urban_mcp_walking.counts import passage_summary, select_sites


def routed(key, *edges, within=True):
    row = {"origin_id": key, "status": "routed", "within_threshold": within}
    route = {"properties": {"origin_id": key,
                            "edges": [dict(zip(("u", "v", "key"), edge)) for edge in edges]}}
    return row, route


class SiteSelectionTests(unittest.TestCase):
    def test_unique_coverage_directions_parallel_edges_and_tie_breaking(self):
        # Segments 1-2 and 2-3 share the same two origins. A second site
        # on 2-3 would add nothing. Two other links tie for marginal gain.
        rows, paths = zip(routed("B", (1, 2, 7), (2, 3, 0)),
                          routed("A", (3, 2, 0), (2, 1, 4)),
                          routed("C", (5, 6, 0)), routed("D", (7, 8, 0)),
                          routed("E", (5, 6, 0), within=False), routed("F"))
        plan = select_sites(rows, paths, 2)
        self.assertEqual(plan, select_sites(rows[::-1], paths[::-1], 2))
        self.assertEqual(plan["within_threshold"], 5)
        self.assertEqual(plan["within_without_edges"], 1)
        self.assertEqual(plan["covered_routes"], 3)
        self.assertEqual(plan["uncovered_edge_routes"], 1)
        self.assertEqual(plan["over_threshold"], 1)
        a, b = plan["sites"]
        self.assertEqual(a["directed_edges"], [[1, 2, 7], [2, 1, 4]])
        self.assertEqual(a["sample_origin_ids"], ["A", "B"])
        self.assertEqual((b["u"], b["v"], b["additional_routes"]), (5, 6, 1))
        self.assertEqual(len(select_sites(rows, paths, 10)["sites"]), 3)

    def test_partial_overlap_and_repeated_edge_do_not_double_count(self):
        rows, paths = zip(routed("A", (1, 2, 0), (2, 3, 0)),
                          routed("B", (1, 2, 0)), routed("C", (2, 3, 0), (3, 2, 0)))
        plan = select_sites(rows, paths, 2)
        self.assertEqual([(s["route_count"], s["additional_routes"], s["cumulative_routes"])
                          for s in plan["sites"]], [(2, 2, 2), (2, 1, 3)])

    def test_no_candidates_and_exclusions(self):
        rows = [{"origin_id": status, "status": status, "within_threshold": False}
                for status in ("snap_rejected", "unreachable")]
        result = select_sites(rows, [], 1)
        self.assertEqual((result["sites"], result["covered_routes"]), ([], 0))
        self.assertEqual((result["snap_rejected"], result["unreachable"]), (1, 1))

    def test_invalid_budget_or_mismatched_origins(self):
        row, path = routed("A", (1, 2, 0))
        for invalid in (0, -3, True, 2.5, 11):
            with self.assertRaises(ValueError):
                select_sites([row], [path], invalid)
        for rows, paths in (([row], []), ([row, row], [path]), ([row], [path, path])):
            with self.assertRaises(ValueError):
                select_sites(rows, paths, 1)


class PassageTests(unittest.TestCase):
    def summarize(self, counts, start="2024-02-29T23:30Z", minutes=15):
        return passage_summary("gate-west", start, minutes, counts, "synthetic")

    def test_partial_window_with_midnight_and_zero(self):
        result = self.summarize([12, 0, None, 6])
        self.assertEqual(result["end_exclusive_utc"], "2024-03-01T00:30Z")
        self.assertEqual(result["recorded_passages"], 18)
        self.assertEqual(result["passages_per_observed_hour"], 24)
        self.assertEqual(result["zero_intervals"], 1)
        self.assertEqual(result["missing_intervals"], 1)
        self.assertIsNone(result["full_window_passages"])

    def test_downtime_is_distinct_from_zero_and_full_day(self):
        lost = self.summarize([None, None])
        self.assertEqual(lost["observed_minutes"], 0)
        for key in ("recorded_passages", "full_window_passages", "passages_per_observed_hour"):
            self.assertIsNone(lost[key])
            self.assertEqual(self.summarize([0, 0])[key], 0)
        self.assertEqual(self.summarize([1] * 96)["full_window_passages"], 96)

    def test_invalid_count_time_and_station(self):
        for values in ([], [-1], [True], [2.3], [1_000_001], ["1"], [1] * 97):
            with self.assertRaises(ValueError):
                self.summarize(values)
        for time in ("2026-01-01T08:00", "2026-02-29T02:00Z", "9999-12-31T23:55Z", "2026-01-01T8:00Z"):
            with self.assertRaises(ValueError):
                self.summarize([1], time)
        for length in (True, 7, 0, 15.0):
            with self.assertRaises(ValueError):
                self.summarize([1], minutes=length)
        with self.assertRaises(ValueError):
            passage_summary("two lines", "2026-01-01T08:00Z", 10, [1], "synthetic")
        with self.assertRaises(ValueError):
            passage_summary("x", "2026-01-01T08:00Z", 10, [1], "inferred")
