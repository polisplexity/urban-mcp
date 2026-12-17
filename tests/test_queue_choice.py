"""Check input contracts without installing Mesa in the maintenance environment."""
import unittest

from urban_mcp_queue import profiles as p


class QueueTests(unittest.TestCase):
    def test_real_morning(self):
        info = p.profile("2026-12-07")
        self.assertEqual(info["arrivals"], [8, 15, 21, 40, 21, 35, 26, 35, 23, 17, 9, 14])
        self.assertEqual(info["total"], 264)
        self.assertEqual(info["station"], "0006910")
        self.assertEqual([p.profile(f"2026-12-{i:02d}")["total"] for i in range(7, 14)],
                         [264, 169, 151, 159, 130, 22, 2])

    def test_no_source_confusion(self):
        supplied = p.profile(arrivals=[8, 15, 21])
        self.assertNotIn("station", supplied)
        self.assertIsNone(supplied["local_time"])
        with self.assertRaises(ValueError):
            p.profile()
        with self.assertRaises(ValueError):
            p.profile("2026-12-07", [2])
        with self.assertRaises(ValueError):
            p.profile("2026-12-14")

    def test_count_boundaries(self):
        self.assertEqual(p.profile(arrivals=[200] * 4)["total"], 800)
        self.assertEqual(p.profile(arrivals=[0] * 16)["total"], 0)
        for counts in ([], [0] * 17, [True], [1.2], [-1], [None], ["3"], [201], [100] * 9):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                p.profile(arrivals=counts)

    def test_parameters(self):
        p.settings(5, "batch", 1)
        p.settings(180, "spread", 10000)
        for args in ((181, "spread", 1), (4, "batch", 2), (60, "uniform", 4),
                     (60, "spread", True), (60, "spread", 0), (60, "spread", 10001)):
            with self.assertRaises(ValueError):
                p.settings(*args)

    def test_schedule_and_empty_quarter(self):
        self.assertEqual(list(p.schedule([2, 0, 1], "spread")), [(0, 225), (0, 675), (2, 2250)])
        self.assertEqual(list(p.schedule([2, 0, 1], "batch")), [(0, 0), (0, 0), (2, 1800)])
        for count in range(1, 201):
            times = [t for _, t in p.schedule([count], "spread")]
            self.assertEqual(len(set(times)), count)
            self.assertTrue(0 <= times[0] <= times[-1] < 900)

    def test_percentile_and_denominator(self):
        self.assertIsNone(p.summary([])["mean_wait_seconds"])
        self.assertIsNone(p.summary([])["maximum_wait_seconds"])
        self.assertEqual(p.summary([0, 0, 60])["mean_wait_seconds"], 20)
        self.assertEqual(p.summary([0, 0, 60])["waited"], 1)
        self.assertEqual(p.summary([9] + [0] * 19)["p95_wait_seconds"], 0)
        self.assertEqual(p.summary([9] + [0] * 18)["p95_wait_seconds"], 9)
