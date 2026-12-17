"""Offline contracts for a derivative of the Esplan IFC example, CC BY 4.0."""
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from urban_mcp_bim import plans, prepare


class SlabTest(unittest.TestCase):
    def test_subset(self):
        text = plans.locked()
        self.assertIn("FILE_SCHEMA(('IFC2X3'))", text)
        self.assertIn(".LENGTHUNIT.,.MILLI.,.METRE.", text)
        self.assertEqual(text.count("=IFCBUILDINGSTOREY("), 6)
        self.assertEqual(text.count("=IFCRELVOIDSELEMENT("), 91)
        self.assertEqual(text.count("=IFCOPENINGELEMENT("), 91)
        self.assertEqual(text.count("=IFCRELCONTAINEDINSPATIALSTRUCTURE("), 6)
        self.assertNotIn("IFCPOSTALADDRESS", text)
        ids = re.findall(r"=IFCSLAB\('([^']+)'", text)
        self.assertEqual(len(ids), 15)
        self.assertEqual(len(set(ids)), 15)
        self.assertIn("1t7cRInv0dTcqfhYXi1$mk", ids)

    def test_tamper(self):
        with patch.object(Path, "read_bytes", return_value=b"unreviewed"):
            with self.assertRaisesRegex(ValueError, "integrity"):
                plans.locked()
            with self.assertRaisesRegex(ValueError, "source"):
                prepare.extract(Path("copy"))

    def test_snapshot(self):
        proof = json.loads((plans.FILE.parent / "evidence/stdio.json").read_bytes())
        self.assertEqual(proof["snapshot"], plans.DIGEST)
        self.assertEqual(proof["storeys_mm"], [-1200, 0, 3350, 6700, 10050, 13400])
        pair = proof["default_pair"]
        self.assertIsNone(pair["map_crs"])
        self.assertEqual(pair["origin_m"], [538460, 6591580])
        self.assertEqual(pair["right"]["global_ids"], ["1t7cRInv0dTcqfhYXi1$mk"])
        self.assertEqual(pair["common_m2"], 887.49546)
        for side in ("left", "right"):
            self.assertAlmostEqual(pair["common_m2"] + pair[side + "_only_m2"],
                                   pair[side]["union_m2"], delta=0.000011)

    def test_input_choice(self):
        with self.assertRaisesRegex(ValueError, "either"):
            plans.drawing("id", [[0, 0], [1, 0], [0, 1]])
        with self.assertRaisesRegex(ValueError, "Provide"):
            plans.drawing()
        with self.assertRaisesRegex(ValueError, "different"):
            plans.overlap(0, 0)

    def test_bounded_rings(self):
        ring = [(0, 0), (1, 0), (0, 1)]
        for bad in [[], ring[:2], ring * 86, ring + [ring[0]], ring + [(False, 1)],
                    ring + [(0, 100000001)], ring + [(0, 1, 2)]]:
            with self.assertRaises(ValueError):
                plans.custom(bad, [])
        for holes in [[ring] * 25, [ring[:1]], [ring * 170]]:
            with self.assertRaises(ValueError):
                plans.custom(ring, holes)

    def test_frame(self):
        self.assertIsNone(plans.context()["map_crs"])
        self.assertEqual(plans.context()["length_scale_to_m"], 0.001)
        self.assertIn("Esplan", plans.context()["credit"])
        self.assertIn("CC BY 4.0", plans.context()["credit"])
