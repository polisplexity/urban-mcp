"""Check public street measurements without installing the walking stack."""
import json
import math
from pathlib import Path
import unittest


CASE = Path(__file__).resolve().parents[1] / "cases" / "two-city-walking"


def evidence(city):
    return json.loads((CASE / "evidence" / city / "block-shapes-20261216.json").read_bytes())


class StreetMeasurements(unittest.TestCase):
    def test_provenance_and_coverage(self):
        locks = json.loads((CASE / "snapshot.lock.json").read_bytes())
        recipe = json.loads((CASE / "recipe.json").read_bytes())
        for city, count in (("helsinki", 281), ("amsterdam", 665)):
            with self.subTest(city=city):
                row = evidence(city)["survey"]
                self.assertEqual(row["city"], city)
                self.assertEqual(row["manifest_sha256"], locks[city]["manifest_sha256"])
                self.assertEqual(row["analysis_crs"], recipe["cities"][city]["analysis_crs"])
                for name in ("license", "attribution", "license_url", "core_radius_m"):
                    self.assertEqual(row[name], recipe[name])
                self.assertEqual(row["retained"], count)
                self.assertEqual(row["polygonized_faces"], count + row["excluded_by_core"])
                self.assertGreater(row["median_area_m2"], 0)
                self.assertTrue(0 < row["median_compactness"] <= 1)

    def test_largest_shapes_and_formula(self):
        for city in ("helsinki", "amsterdam"):
            shapes = evidence(city)["survey"]["largest"]
            areas = [r["area_m2"] for r in shapes]
            self.assertEqual(areas, sorted(areas, reverse=True))
            self.assertEqual(len(shapes), 5)
            for rank, row in enumerate(shapes, 1):
                self.assertEqual(row["area_rank"], rank)
                expected = 4 * math.pi * row["area_m2"] / row["perimeter_m"]**2
                self.assertAlmostEqual(row["compactness"], expected, delta=2e-7)

    def test_same_synthetic_courtyard_is_separate(self):
        row = evidence("amsterdam")["synthetic_courtyard"]
        self.assertEqual(row, evidence("helsinki")["synthetic_courtyard"])
        self.assertEqual(row["source"], "supplied coordinates")
        self.assertEqual(row["holes"], 1)
        self.assertEqual(row["area_m2"], 100**2 - 20**2)
        self.assertEqual(row["perimeter_m"], 4 * (100 + 20))
        self.assertAlmostEqual(row["compactness"], math.pi / 6, places=7)
