"""Swiss fixture © swisstopo. Other point examples are synthetic."""
from pathlib import Path
import unittest
from unittest.mock import patch

from urban_mcp_lidar import heights as h


class LidarTest(unittest.TestCase):
    def test_integrity(self):
        h.reference.cache_clear()
        with patch.object(Path, "read_bytes", return_value=b"corrupt"):
            with self.assertRaisesRegex(ValueError, "integrity"):
                h.reference()
        self.assertEqual(len(h.reference()), 6739)

    def test_reference(self):
        for radius, (n, p95) in enumerate([(1093, 1825), (1355, 1851), (1589, 1879),
                                           (1809, 1894), (1970, 1894)], 1):
            data = h.summary(radius)
            self.assertEqual((data["matched"], data["p95_cm"]), (n, p95))
            self.assertEqual(data["tied"] + data["outside"], 2465 - n)
            self.assertEqual((data["min_cm"], data["negative"]), (-3, 1))

    def test_ground_buffer(self):
        x, y, z, delta, state = h.sample(5)[856]
        self.assertEqual((x, y, z, delta, state), (4, 1029, 42437, 1180, "matched"))
        ranked = sorted(((x - a)**2 + (y - b)**2, a, c) for a, b, c, k in h.reference() if k == 2)
        self.assertLess(ranked[0][0], ranked[1][0])
        self.assertLess(ranked[0][1], 0)
        self.assertEqual(z - ranked[0][2], delta)

    def test_grid_support(self):
        cells = h.grid(3)["cells"]
        self.assertEqual(len(cells), 16)
        self.assertEqual(sum(c["matched"] for c in cells), 1589)
        self.assertEqual(cells[0]["p95_cm"], 1647)
        self.assertIsNone(cells[1]["p95_cm"])
        self.assertEqual(cells[10]["matched"], 422)

    def test_pages(self):
        a, b = h.strip(0, 3, 0), h.strip(0, 3, 100)
        self.assertEqual((a["next_offset"], b["next_offset"]), (100, None))
        self.assertEqual(len(a["points"]) + len(b["points"]), a["building_points"])
        self.assertEqual(a["points"][0], [40, 31, 42930, 1677, "matched"])
        self.assertEqual(h.strip(19, 3, 0)["points"], [])

    def test_boundary_and_ties(self):
        points = [(0, 0, 90, 2), (-2, 0, 100, 2), (-1, 0, 60, 6),
                  (60, 80, 88, 6), (60, 81, 101, 6)]
        d = h.supplied(points, 1)
        self.assertEqual((d["matched"], d["outside"], d["tied"], d["p95_cm"]), (1, 1, 1, -2))
        self.assertEqual(h.supplied(points[::-1], 1), d)
        self.assertIsNone(h.supplied([(0, 0, 0, 6)], 3)["p95_cm"])
        self.assertEqual(h.supplied([(0, 0, 0, 2), (0, 0, 0, 6)], 3)["p95_cm"], 0)

    def test_rank_and_limits(self):
        targets = [(0, 0, i, 6) for i in range(1, 21)]
        self.assertEqual(h.supplied(targets + [(0, 0, 0, 2)], 2)["p95_cm"], 19)
        for points in [[], [(1, 1, 1, 4)], targets * 26, [(1, 1, False, 6)], [(10**9 + 1, 1, 1, 6)]]:
            with self.assertRaises(ValueError):
                h.supplied(points, 2)
