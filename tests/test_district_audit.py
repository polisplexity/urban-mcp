"""Synthetic district boundaries and point assignments, independent of the city snapshot."""
import math
import unittest

from urban_mcp_case.district_audit import compile_districts, locate, summarize


def box(x, y, size=2):
    return [[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]


def polygon(*rings):
    return {"type": "Polygon", "coordinates": list(rings)}


class DistrictAuditTests(unittest.TestCase):
    def setUp(self):
        self.adjacent = compile_districts({"205": polygon(box(2, 0)), "101": polygon(box(0, 0))})

    def test_shared_edge_vertex_and_closest_floats_on_either_side(self):
        for xy in ((2, 1), (2, 0), (2, 2)):
            with self.subTest(point=xy):
                self.assertEqual(locate(xy, self.adjacent), ([], ["101", "205"]))
        self.assertEqual(locate((math.nextafter(2, 0), 1), self.adjacent), (["101"], []))
        self.assertEqual(locate((math.nextafter(2, 4), 1), self.adjacent), (["205"], []))

    def test_multipart_hole_and_reversed_rings(self):
        outer, hole, island = box(0, 0, 6), box(2, 2)[::-1], box(8, 0)
        for step in (1, -1):
            shape = {"type": "MultiPolygon", "coordinates": [
                [outer[::step], hole[::step]], [island[::step]]]}
            districts = compile_districts({"101": shape})
            for xy, expected in [
                ((1, 1), (["101"], [])), ((3, 3), ([], [])), ((3, 2), ([], ["101"])),
                ((7, 1), ([], [])), ((9, 1), (["101"], [])),
            ]:
                with self.subTest(point=xy, step=step):
                    self.assertEqual(locate(xy, districts), expected)

    def test_horizontal_ray_through_a_vertex_counts_one_crossing(self):
        triangle = compile_districts({"101": polygon([[0, 0], [4, 2], [0, 4], [0, 0]])})
        self.assertEqual(locate((1, 2), triangle), (["101"], []))
        self.assertEqual(locate((5, 2), triangle), ([], []))
        self.assertEqual(locate((2, 1), triangle), ([], ["101"]))
        self.assertEqual(locate((math.nextafter(2, 0), 1), triangle), (["101"], []))
        self.assertEqual(locate((math.nextafter(2, 4), 1), triangle), ([], []))

    def test_ambiguous_points_stay_out_of_district_totals(self):
        districts = compile_districts({
            "301": polygon(box(1, 1)), "205": polygon(box(2, 0)), "101": polygon(box(0, 0)),
        })
        self.assertEqual(locate((1.5, 1.5), districts), (["101", "301"], []))
        result = summarize(districts, [
            (1, (0.5, 0.5), "101"), (2, (3.5, 0.5), "205"), (3, (2.5, 2.5), "301"),
            (4, (2, 0.5), ""), (5, (1.5, 1.5), ""), (6, (7, 7), ""),
        ])
        self.assertEqual(result["selected_point_units"], 6)
        self.assertEqual(result["assigned_point_units"], 3)
        self.assertEqual(result["mismatch_count"], 0)
        for key in ("outside", "boundary_only", "multiple_interiors"):
            self.assertEqual(result[key], 1)
        rows = {r["district_id"]: (r["audited_count"], r["prepared_count"], r["boundary_hits"])
                for r in result["districts"]}
        self.assertEqual(rows, {"101": (1, 1, 1), "205": (1, 1, 1), "301": (1, 1, 0)})

    def test_swapped_assignments_are_visible_even_when_counts_agree(self):
        result = summarize(self.adjacent, [(1, (1, 1), "205"), (2, (3, 1), "101")])
        self.assertEqual(result["mismatch_count"], 2)
        for row in result["districts"]:
            self.assertEqual((row["audited_count"], row["prepared_count"]), (1, 1))

    def test_one_interior_with_another_boundary_and_bounded_examples(self):
        districts = compile_districts({"101": polygon(box(0, 0)), "205": polygon(box(1, 0))})
        points = [(0, (1, 1), "101")] + [(i, (5, 5), "") for i in range(1, 45)]
        result = summarize(districts, reversed(points))
        self.assertEqual(result, summarize(districts, points))
        self.assertEqual(result["assigned_point_units"], 1)
        self.assertEqual(result["touches_boundary"], 1)
        self.assertEqual(result["boundary_only"], 0)
        self.assertEqual(result["flagged"], 45)
        self.assertTrue(result["examples_truncated"])
        self.assertEqual([r["unit_id"] for r in result["examples"]], list(range(40)))
        self.assertEqual(result["examples"][0]["boundary_ids"], ["205"])
        self.assertEqual(result["mismatch_count"], 0)

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            compile_districts({"101": polygon(box(0, 0)[:-1])})
        for x in (math.nan, math.inf):
            with self.subTest(x=x), self.assertRaises(ValueError):
                summarize(self.adjacent, [(1, (x, 1), "")])
        with self.assertRaises(ValueError):
            summarize(self.adjacent, [(1, (1, 1), "101"), (1, (3, 1), "205")])
