"""Synthetic boundary revisions in selected, disposable projects."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from launcher.urban_mcp_launcher import study_area
from launcher.urban_mcp_launcher.projects import Projects

WEST = dict(name="Río", municipal_code="0001", source_id="Synthetic west v1", license="MIT",
            crs="EPSG:4326", units="degree", geometry={"type": "Polygon", "coordinates": [
                [[-72, 43], [-71, 43], [-71, 44], [-72, 44], [-72, 43]]]})
EAST = dict(name="Río", municipal_code="0002", source_id="Synthetic east v1", license="MIT",
            crs="EPSG:32633", units="m", geometry={"type": "MultiPolygon", "coordinates": [
                [[[500000, 5200000], [500100, 5200000], [500100, 5200100], [500000, 5200000]]],
                [[[500500, 5200000], [500600, 5200000], [500600, 5200100], [500500, 5200000]]]]})


class StudyAreaTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(self.root)
        self.pid = self.db.create("District study")["project_id"]
        self.request = {"project_id": self.pid}
        self.project = self.root / self.pid
        self.catalog = self.project / "inputs/boundaries.json"
        self.folder = self.project / "prepared/study-areas"
        self.db.call("select_project", self.request)

    def call(self, **args):
        return self.db.call("set_study_area", {**self.request, **args})

    def test_geo_extra_is_optional(self):
        with patch.object(study_area, "available", return_value=False):
            self.assertNotIn("set_study_area", {tool["name"] for tool in self.db.catalog()["tools"]})
            self.assertTrue(self.call(boundary=WEST)["isError"])

    def test_revisions_and_reopen(self):
        first = self.call(boundary=WEST)["structuredContent"]["study_area"]
        path = self.folder / "00000001/area.json"
        initial = path.read_bytes()
        self.assertEqual(json.loads(initial)["boundary"], WEST)
        data = {k: WEST[k] for k in ("geometry", "units", "crs")}
        expected = sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(first["boundary_sha256"], expected)
        self.assertEqual(first["revision"], 1)
        self.catalog.write_text(json.dumps([WEST, EAST]), encoding="utf8")
        bad = self.call(name="RÍO")
        self.assertTrue(bad["isError"])
        self.assertIn("Ambiguous", bad["content"][0]["text"])
        self.assertEqual(len(list(self.folder.iterdir())), 1)
        second = self.call(municipal_code="0002")["structuredContent"]["study_area"]
        self.assertEqual(second["revision"], 2)
        self.assertNotEqual(first["boundary_sha256"], second["boundary_sha256"])
        self.assertEqual(second["source_id"], EAST["source_id"])
        self.assertEqual(path.read_bytes(), initial)
        self.catalog.unlink()
        result = Projects(self.root).call("select_project", self.request)
        self.assertEqual(result["structuredContent"]["study_area"], second)

    def test_invalid_boundaries_never_persist(self):
        missing = dict(WEST)
        del missing["crs"]
        for boundary in (missing, dict(WEST, crs="EPSG:999999"), dict(WEST, units="m"),
                         dict(EAST, units="degree"), dict(EAST, crs="EPSG:2263"),
                         dict(WEST, municipal_code=1), dict(WEST, source_id=""), dict(WEST, path="../x")):
            with self.subTest(boundary=boundary):
                self.assertTrue(self.call(boundary=boundary)["isError"])
        for ring in ([[0, 0], [2, 2], [0, 2], [2, 0], [0, 0]],
                     [[0, 0], [1, 0], [1, 1], [0, 1]],
                     [[0, 0], [1, 0], [1, 91], [0, 0]],
                     [[179, 1], [-179, 1], [-179, 2], [179, 1]],
                     [[0, 0], [True, 1], [2, 0], [0, 0]],
                     [[0, 0], [1, float("nan")], [2, 0], [0, 0]],
                     [[0, 0], [1, 1, 1], [2, 0], [0, 0]]):
            with self.subTest(ring=ring):
                bad = dict(WEST, geometry=dict(type="Polygon", coordinates=[ring]))
                self.assertTrue(self.call(boundary=bad)["isError"])
        self.assertFalse(self.folder.exists())

    def test_selected_project_only(self):
        other = self.db.create("Second")["project_id"]
        self.assertTrue(self.call(project_id=other, boundary=WEST)["isError"])
        fresh = Projects(self.root)
        self.assertTrue(fresh.call("set_study_area", dict(self.request, boundary=WEST))["isError"])
        self.assertFalse(self.folder.exists())
        self.assertFalse(list((self.root / other / "prepared").iterdir()))

    def test_local_selector_cannot_guess_or_follow_links(self):
        self.catalog.write_text(json.dumps([WEST, EAST]), encoding="utf8")
        for selector in ({}, {"municipal_code": "2"}, {"name": "Unknown"},
                         {"boundary": WEST, "name": WEST["name"]}, {"path": "../other"}):
            self.assertTrue(self.call(**selector)["isError"])
        hit = self.call(name="río", municipal_code="0001")["structuredContent"]["study_area"]
        self.assertEqual(hit["municipal_code"], "0001")
        os.link(self.catalog, self.root / "other.json")
        self.assertTrue(self.call(municipal_code="0001")["isError"])
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_tamper_is_reported_without_switching_or_overwriting(self):
        self.call(boundary=WEST)
        path = self.folder / "00000001/area.json"
        original = json.loads(path.read_bytes())
        second = self.db.create("Second")["project_id"]
        self.db.call("select_project", {"project_id": second})
        for key, value in (("source_id", "changed"), ("geometry", EAST["geometry"])):
            damaged = deepcopy(original)
            damaged["boundary"][key] = value
            path.write_text(json.dumps(damaged), encoding="utf8")
            self.assertTrue(self.db.call("select_project", self.request)["isError"])
            self.assertEqual(self.db.selected, second)
        self.assertEqual(len(list(self.folder.iterdir())), 1)
