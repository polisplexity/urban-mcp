"""Delft extract © 3DBAG by tudelft3d and 3DGI. Mesh probes are synthetic."""
from pathlib import Path
import unittest
from unittest.mock import patch

from urban_mcp_city import models
from urban_mcp_city.mesh import check
from urban_mcp_city.prepare import extract

VERTICES = [[0, 0, 0], [1000, 0, 0], [0, 2000, 0], [0, 0, 3000]]
FACES = [[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]]


class CityModelsTest(unittest.TestCase):
    def test_integrity(self):
        models.reference.cache_clear()
        with patch.object(Path, "read_bytes", return_value=b"wrong"):
            with self.assertRaisesRegex(ValueError, "integrity"):
                models.reference()
        with self.assertRaisesRegex(ValueError, "changed"):
            extract(b"wrong")

    def test_source(self):
        header, items = models.reference()
        self.assertEqual(header["version"], "2.0")
        self.assertTrue(header["metadata"]["referenceSystem"].endswith("/7415"))
        self.assertEqual(header["transform"]["scale"], [.001] * 3)
        self.assertEqual(set(items), set(models.IDS))
        for key in models.KEYS:
            for lod in models.LODS:
                _, feature, part, solid = models.select(key, lod)
                objects = feature["CityObjects"]
                self.assertEqual(objects[part]["parents"], [feature["id"]])
                attrs = objects[feature["id"]]["attributes"]
                self.assertEqual((attrs["b3_pw_bron"], attrs["b3_pw_datum"]), ("ahn5", 2023))
                self.assertEqual(solid["type"], "Solid")
                groups = models.surfaces(key, lod)["groups"]
                self.assertEqual(sum(g["polygons"] for g in groups.values()), len(solid["boundaries"][0]))
                self.assertEqual(set(groups), {"WallSurface", "GroundSurface", "RoofSurface"})

    def test_roof(self):
        roof = models.surfaces("4167", "2.2")["groups"]["RoofSurface"]
        self.assertEqual(roof, {"polygons": 4, "area_m2": 100.4051})
        self.assertEqual(models.surfaces("2194", "2.2")["groups"]["RoofSurface"]["polygons"], 11)
        for key, lod in [("4167", "3"), ("4166", "2.2")]:
            with self.assertRaises(ValueError):
                models.select(key, lod)

    def test_obj_indices(self):
        obj = "# Test\no part\nv 0 0 0\nv 1 0 0\nv 0 2 0\nf 1 3 2\n"
        vertices, faces = models.parse_obj(obj, "part")
        self.assertEqual((vertices, faces), (VERTICES[:3], FACES[:1]))
        with self.assertRaises(ValueError):
            models.parse_obj(obj, "other")
        with self.assertRaises(ValueError):
            models.parse_obj(obj + "mtllib file", "part")

    def test_volume_and_translation(self):
        moved = [[x + 84000000, y + 447000000, z - 21] for x, y, z in VERTICES]
        data = check(VERTICES, FACES)
        self.assertEqual(data, check(moved, FACES[::-1]))
        self.assertEqual(data["volume_m3"], 1)
        self.assertTrue(data["passes_screen"])
        self.assertEqual(data["triangle_area_m2"], 9)

    def test_failures(self):
        self.assertEqual(check(VERTICES, FACES[:-1])["open_edges"], 3)
        self.assertEqual(check(VERTICES, FACES[:-1] + [FACES[-1][::-1]])["inconsistent_edges"], 3)
        self.assertIsNone(check(VERTICES, [f[::-1] for f in FACES])["volume_m3"])
        v = VERTICES + [[0, 0, 1000]]
        self.assertEqual(check(v, FACES + [[0, 1, 4]])["nonmanifold_edges"], 1)
        result = check(v, [[0, 3, 4]])
        self.assertEqual(result["degenerate_triangles"], 1)
        self.assertIsNone(result["volume_m3"])

    def test_disjoint(self):
        points = VERTICES + [[x + 2000, y, z] for x, y, z in VERTICES]
        faces = FACES + [[i + 4 for i in f] for f in FACES]
        result = check(points, faces)
        self.assertFalse(result["connected"])
        self.assertIsNone(result["volume_m3"])

    def test_limits(self):
        for points in [VERTICES * 65, VERTICES + [[True, 1, 1]], VERTICES + [[10**9 + 1, 1, 1]],
                       VERTICES + [VERTICES[0]]]:
            with self.assertRaises(ValueError):
                check(points, FACES)
        for faces in [[], FACES * 129, [[0, 1, 1]], [[0, 1, -1]], FACES + [FACES[0][::-1]]]:
            with self.assertRaises(ValueError):
                check(VERTICES, faces)
