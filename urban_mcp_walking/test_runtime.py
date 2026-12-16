"""Synthetic walking runtime regressions. City suites also exercise real stdio MCP."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import networkx as nx

from . import checks, diagnostics, engine, report


class ClosureDiagnosticOrigin(unittest.TestCase):
    def setUp(self):
        self.rows = {name: {"status": "routed", "destination_id": "library/1"}
                     for name in ("school/1", "school/3", "school/2")}
        self.routes = {"school/1": [{"u": 1, "v": 2, "key": 0}],
                       "school/3": [{"u": 2, "v": 3, "key": 0}],
                       "school/2": [{"u": 4, "v": 3, "key": 0}, {"u": 3, "v": 2, "key": 7}]}
        self.link = {"u": 2, "v": 3}

    def test_lexical_first_link_user_ignores_order_direction_and_parallel_key(self):
        for link in (self.link, {"u": 3, "v": 2}):
            for rows in (self.rows, dict(reversed(self.rows.items()))):
                for routes in (self.routes, dict(reversed(self.routes.items()))):
                    self.assertEqual(checks.closure_diagnostic_origin("new", rows, routes, link), "school/2")

    def test_no_match_or_missing_destination_cannot_fall_back_to_another_row(self):
        with self.assertRaisesRegex(ValueError, "No baseline route"):
            checks.closure_diagnostic_origin("new", self.rows, self.routes, {"u": 1, "v": 3})
        for row in (None, {"status": "routed", "destination_id": ""}, {"status": "unreachable"}):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "no routed baseline destination"):
                checks.closure_diagnostic_origin("new", {**self.rows, "school/2": row}, self.routes, self.link)

    def test_published_subject_must_still_use_the_link(self):
        with patch.dict(checks.REFERENCE_CASES, {"pinned": {"route_origin": "school/3"}}):
            self.assertEqual(checks.closure_diagnostic_origin("pinned", self.rows, self.routes, self.link), "school/3")
            with self.assertRaisesRegex(ValueError, "pinned diagnostic origin"):
                checks.closure_diagnostic_origin("pinned", self.rows, self.routes, {"u": 1, "v": 2})


class ClosureCoverage(unittest.TestCase):
    """A synthetic directed graph with a shared link from node 2 to library 9."""

    def fixture(self, *origin_nodes):
        graph = nx.MultiDiGraph()
        for node in range(1, 10):
            graph.add_node(node, x=node / 1000, y=0.0)
        for u, v, distance in [(2, 9, 200), (1, 2, 1000), (1, 9, 1200.01), (3, 2, 500),
                               (4, 2, 1100), (5, 9, 500), (6, 2, 100), (6, 9, 600)]:
            graph.add_edge(u, v, length=distance)
        links = [{"u": 2, "v": 9}]
        closed, _ = engine.close_links(graph, links)

        def feature(node):
            return {"feature_id": str(node), "name": f"fixture-{node}",
                    "snap": {"node": node, "accepted": node != 8, "distance_m": 0.0}}

        def solve(network):
            rows, paths = engine.solve("synthetic", network, [feature(n) for n in origin_nodes],
                                       [feature(9)], 1200, 4.8)
            # The independent closure checks consume CSV strings.
            return {r["origin_id"]: {k: str(v) if v is not None else "" for k, v in r.items()}
                    for r in rows}, paths

        before, paths_before = solve(graph)
        after, paths_after = solve(closed)
        result = diagnostics.compare_records(before.values(), after.values(), paths_before, paths_after, links, 1200)
        result["within_before"] = sum(r["within_threshold"] == "True" for r in before.values())
        result["within_after"] = sum(r["within_threshold"] == "True" for r in after.values())
        return before, after, result

    def failures(self, before, after, comparison):
        failed = []

        def check(name, passed, detail=None):
            if not passed:
                failed.append(name)

        checks.check_closure_coverage(check, before, after, comparison)
        return failed

    def test_disconnection_is_not_a_finite_crossing(self):
        before, after, result = self.fixture(3, 7)
        self.assertEqual(result["crossed_threshold_origin_ids"], [])
        self.assertEqual(result["left_threshold_coverage_origin_ids"], ["3"])
        self.assertEqual(self.failures(before, after, result), [])

    def test_crossing_and_disconnections_inside_and_outside_coverage(self):
        before, after, result = self.fixture(1, 3, 4, 5, 6, 7, 8)
        self.assertEqual(result["crossed_threshold_origin_ids"], ["1"])
        self.assertEqual(result["newly_unreachable_origin_ids"], ["3", "4"])
        self.assertEqual(result["left_threshold_coverage_origin_ids"], ["1", "3"])
        self.assertEqual((result["within_before"], result["within_after"]), (4, 2))
        self.assertEqual(self.failures(before, after, result), [])

    def test_connected_network_with_stable_coverage(self):
        for node in (5, 6):
            with self.subTest(node=node):
                before, after, result = self.fixture(node)
                self.assertEqual(result["affected_count"], int(node == 6))
                self.assertEqual(self.failures(before, after, result), [])

    def test_equal_counts_do_not_hide_wrong_ids(self):
        before, after, result = self.fixture(1, 4, 5, 7)
        self.assertEqual(self.failures(before, after, result), [])
        for field, value in [("left_threshold_coverage_origin_ids", ["4"]),
                             ("newly_unreachable_origin_ids", ["7"]),
                             ("crossed_threshold_origin_ids", ["4"]), ("within_after", 2),
                             ("schools", result["schools"][:-1] + [result["schools"][0]])]:
            with self.subTest(field=field):
                self.assertTrue(self.failures(before, after, {**result, field: value}))

    def test_report_separates_route_loss_and_finite_crossing(self):
        _, _, result = self.fixture(1, 3, 4, 5, 6, 7, 8)
        effects = "\n".join(report._effects(result))
        self.assertIn("4 of 7 → 2 of 7", effects)
        self.assertIn("| Different library reached | 0 |", effects)
        self.assertIn("| Route lost | 2 |", effects)
        self.assertIn("| Still routed but now beyond the limit | 1 |", effects)
        self.assertIn("| Coverage lost, including previously covered objects that lost a route | 2 |", effects)
        ledger = "\n".join(report._ledger([], result, set()))
        self.assertIn("1200.00 | 1200.01 | 0.01 | 9 | 9 | within → outside", ledger)
        self.assertIn("outside → unreachable", ledger)
        self.assertIn("snap rejected → snap rejected", ledger)
        self.assertIn("unreachable → unreachable", ledger)


class ReportEvidence(unittest.TestCase):
    def test_repeated_names_do_not_merge_distinct_objects(self):
        rows = [{"origin_id": str(i), "origin_name": name} for i, name in enumerate(
            ["École A", "  E\u0301COLE  a  ", "École B", "", "", "Unnamed mapped object", "Unnamed mapped object"])]
        self.assertEqual(report.repeated_names(rows), [rows[:2]])
        self.assertEqual(len(rows), 7)

    def test_destination_switch_with_no_detour(self):
        def candidate(library):
            row = {"origin_id": "school/1", "origin_name": "One", "status": "routed", "destination_id": library,
                   "total_m": 300.0, "within_threshold": True}
            route = {"properties": {"origin_id": "school/1", "destination_id": library, "edges": []}}
            return row, route
        a, first = candidate("a")
        b, second = candidate("b")
        change = diagnostics.compare_records([a], [b], [first], [second], [{"u": 1, "v": 2}], 1200)
        self.assertIn("| Different library reached | 1 |", report._effects(change))
        self.assertIn("| Longer route | 0 |", report._effects(change))
        self.assertIn("| school/1 | 300.00 | 300.00 | 0.00 | a ? | b | within → within |",
                      report._ledger([b], change, {"a"}))

    def test_rounding_never_sets_the_threshold_state(self):
        row = {"origin_id": "special|id", "destination_id": "a", "status": "routed",
               "total_m": 1200.001, "within_threshold": False}
        self.assertIn(r"| special\|id | a | 1200.00 | outside |", report._ledger([row], None, set()))

    def test_contradictory_access_count_stops_the_report(self):
        with self.assertRaisesRegex(ValueError, "access counts"):
            report.markdown("Example", {"source": {}, "quality": {"unknown_library_access": 0}}, [],
                            [{"feature_id": "library/1", "access": "unknown"}], "Baseline", [], None)


class ComparisonSummary(unittest.TestCase):
    def setUp(self):
        self.schools = [
            {"status_before": "routed", "within_before": True, "status_after": "unreachable", "within_after": False},
            {"status_before": "routed", "within_before": False, "status_after": "routed", "within_after": False},
            {"status_before": "snap_rejected", "within_before": False, "status_after": "snap_rejected", "within_after": False},
        ]
        self.summary = dict(city="fixture", run_id="base", origin_count=3, routed_count=2, within_threshold=1,
                            outside_threshold=1, unreachable=0, snap_rejected=1, within_share_of_all_origins=1/3)

    def test_reconcile_both_sides_including_loss_of_reachability(self):
        scenario = dict(self.summary, run_id="closed", routed_count=1, within_threshold=0,
                        unreachable=1, within_share_of_all_origins=0.0)
        engine.validate_summary(self.summary, "fixture", "base", self.schools, "before")
        engine.validate_summary(scenario, "fixture", "closed", self.schools, "after")
        with self.assertRaisesRegex(ValueError, "after.*routed_count"):
            engine.validate_summary(dict(scenario, routed_count=2), "fixture", "closed", self.schools, "after")

    def test_wrong_identity_totals_or_share_are_rejected(self):
        for field, value in dict(city="other", run_id="other", origin_count=4, routed_count=3, within_threshold=2,
                                 outside_threshold=2, unreachable=1, snap_rejected=0, within_share_of_all_origins=0.5).items():
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, f"before.*{field}"):
                engine.validate_summary({**self.summary, field: value}, "fixture", "base", self.schools, "before")

    def test_missing_and_boolean_counts_are_rejected(self):
        for value in (None, True, 1.0):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "within_threshold"):
                engine.validate_summary(dict(self.summary, within_threshold=value), "fixture", "base", self.schools, "before")
        del self.summary["unreachable"]
        with self.assertRaisesRegex(ValueError, "unreachable"):
            engine.validate_summary(self.summary, "fixture", "base", self.schools, "before")


class ScenarioPresentation(unittest.TestCase):
    def test_custom_parameters_do_not_change_the_pinned_recipe(self):
        recipe = engine.data.recipe()
        original = recipe["limits"].copy()
        limits = " ".join(engine.scenario_limits(recipe, 800, 3))
        for value in ("800 m", "3 km/h", "150 m"):
            self.assertIn(value, limits)
        for value in ("1200 m", "4.8 km/h"):
            self.assertNotIn(value, limits)
        self.assertEqual(recipe["limits"], original)
        self.assertEqual(engine.scenario_limits(recipe, 1200, 4.8), original)

    def test_equal_coverage_can_have_different_scenarios(self):
        baseline = {"threshold_m": 800, "walking_speed_kph": 3, "closures": [], "within_threshold": 22}
        closed = {**baseline, "closures": [{"u": 12, "v": 34}, {"u": 56, "v": 78}]}
        self.assertIn("Baseline", engine.scenario_label(baseline))
        self.assertIn("Hypothetical closure", engine.scenario_label(closed))
        self.assertEqual(engine.link_labels(closed), ["12 ↔ 34", "56 ↔ 78"])
        self.assertEqual(engine.link_labels(baseline), [])


class GraphMLRoundTrip(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "network.graphml"
        self.graph = nx.MultiDiGraph(crs="EPSG:4326")
        self.graph.add_node(9)  # Isolated nodes must also survive the export.
        self.graph.add_edge(1, 2, key=0, length=12.5)
        self.graph.add_edge(1, 2, key=7, length=8.0)

    def export(self, graph):
        checks.ox.save_graphml(graph, self.path)
        return engine.read_page(self.path, 0, 100)

    def test_real_graphml_preserves_parallel_edges_and_isolated_nodes(self):
        receipt = self.export(self.graph)
        self.assertTrue(checks.graphml_round_trip(self.graph, self.path, receipt))

    def test_stale_receipt_is_rejected_before_loading(self):
        receipt = self.export(self.graph)
        with patch.object(checks.ox, "load_graphml") as load:
            for field, value in (("name", "other.graphml"), ("bytes", 1), ("sha256", "0" * 64)):
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, "MCP receipt"):
                    checks.graphml_round_trip(self.graph, self.path, {**receipt, field: value})
            load.assert_not_called()

    def test_valid_receipt_cannot_hide_changes_to_graph_contents(self):
        for change in ("isolated node", "direction", "key", "length", "extra edge", "missing edge"):
            with self.subTest(change=change):
                other = self.graph.copy()
                if change == "isolated node":
                    other.remove_node(9)
                    other.add_node(10)
                elif change == "extra edge":
                    other.add_edge(1, 2, key=8, length=8.0)
                else:
                    other.remove_edge(1, 2, 7)
                    if change == "direction":
                        other.add_edge(2, 1, key=7, length=8.0)
                    elif change == "key":
                        other.add_edge(1, 2, key=8, length=8.0)
                    elif change == "length":
                        other.add_edge(1, 2, key=7, length=8.1)
                self.assertFalse(checks.graphml_round_trip(self.graph, self.path, self.export(other)))


class RuntimeConcurrency(unittest.TestCase):
    def test_simultaneous_cold_graph_requests_deserialize_once(self):
        graph = nx.MultiDiGraph(crs="EPSG:4326", city="helsinki")
        graph.add_edge(1, 2, length=10.0)
        calls = []
        def deserialize(path):
            calls.append(str(path))
            time.sleep(0.1)
            return graph
        engine._load_cached.cache_clear()
        try:
            with patch.object(engine.data, "verify", return_value=(Path("/synthetic"), {"nodes": 2, "edges": 1})), patch.object(engine.ox, "load_graphml", side_effect=deserialize):
                with ThreadPoolExecutor(max_workers=3) as pool:
                    results = list(pool.map(engine.load, ["helsinki"] * 3))
            self.assertEqual(len(calls), 1)
            self.assertTrue(all(result[0] is graph for result in results))
        finally:
            engine._load_cached.cache_clear()
