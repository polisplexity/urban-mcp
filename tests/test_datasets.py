"""Only synthetic layers in disposable project directories."""
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from pyogrio import raw
import shapely

from launcher.urban_mcp_launcher import datasets
from launcher.urban_mcp_launcher.projects import Projects

CSV = b"code,x,y,note\n001,-75,45,private-value\n002,-74,46,\n"
MAPPING = dict(x="x", y="y", crs="EPSG:4326")


def feature(identifier, coords, kind="Point", **properties):
    return dict(type="Feature", id=identifier, properties=properties,
                geometry=dict(type=kind, coordinates=coords))


class DatasetTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(self.root)
        self.pid = self.db.create("Survey")["project_id"]
        self.project = dict(project_id=self.pid)
        self.db.call("select_project", self.project)
        inputs = self.root / self.pid / "inputs"
        self.stage = inputs / "staging"
        self.stage.mkdir()
        self.saved = inputs / "datasets"
        self.csv = self.stage / "points.csv"
        self.csv.write_bytes(CSV)

    def request(self, filename="points.csv", **options):
        args = dict(self.project, dataset_id="survey", filename=filename, source_id="Synthetic v1",
                    license="Example only")
        if filename == "points.csv":
            args["coordinates"] = MAPPING
        return self.db.call("import_dataset", {**args, **options})

    def listing(self, **options):
        return self.db.call("list_project_layers", {**self.project, **options})["structuredContent"]

    def rejected(self, result):
        self.assertTrue(result.get("isError"))
        self.assertNotIn("structuredContent", result)
        self.assertNotIn("private-value", str(result))
        self.assertNotIn(str(self.root), str(result))

    def test_snapshot_receipt_reopen_and_no_samples(self):
        result = self.request(id_field="code")
        self.assertNotIn("private-value", str(result))
        receipt = result["structuredContent"]["layer"]
        self.assertEqual(receipt["row_count"], 2)
        self.assertEqual(receipt["coordinates"], MAPPING)
        self.assertEqual(receipt["sha256"], sha256(CSV).hexdigest())
        self.assertEqual(receipt["fields"][-1], dict(name="note", type="string", missing=1))
        self.assertEqual(receipt["source_id"], "Synthetic v1")
        self.assertEqual(receipt["license"], "Example only")
        self.rejected(self.request())
        self.csv.unlink()
        self.db = Projects(self.root)
        self.rejected(self.db.call("list_project_layers", self.project))
        self.db.call("select_project", self.project)
        self.assertEqual(self.listing()["layers"], [receipt])
        self.assertEqual((self.saved / "ds-survey/source.csv").read_bytes(), CSV)

    def test_requires_project_and_optional_extra(self):
        other = self.db.create("Other")["project_id"]
        self.rejected(self.request(project_id=other))
        self.db.call("select_project", dict(project_id=other))
        self.rejected(self.request())
        self.assertEqual(self.listing(project_id=other)["layers"], [])
        with patch.object(datasets, "available", return_value=False):
            names = {t["name"] for t in self.db.catalog()["tools"]}
            self.assertFalse(names & {"list_project_layers", "import_dataset"})
            self.rejected(self.request(project_id=other))

    def test_staging_and_arguments(self):
        (self.root / "outside.csv").write_bytes(CSV)
        for filename in ("../../../../outside.csv", str(self.root / "outside.csv"), r"..\outside.csv",
                         "/outside.csv", "CON.csv", "points.csv:a.csv", "https://example.org/a.csv", "x.zip"):
            self.rejected(self.request(filename, coordinates=MAPPING))
        for invalid in (dict(dataset_id="../other"), dict(dataset_id="Upper"), dict(source_id=""),
                        dict(license=None), dict(id_field="unknown"), dict(extra=True), dict(layer="one"),
                        dict(coordinates=None), dict(coordinates=dict(x="x", y="x", crs="EPSG:4326")),
                        dict(coordinates=dict(x="x", y="y")), dict(coordinates=dict(MAPPING, crs="EPSG:999999"))):
            self.rejected(self.request(**invalid))
        (self.stage / "plain.csv").write_bytes(CSV)
        self.rejected(self.request("plain.csv"))
        self.assertEqual(self.listing()["layers"], [])

    def test_hard_links_and_size(self):
        os.link(self.csv, self.root / "copy.csv")
        self.rejected(self.request())
        self.csv.unlink()
        self.csv.write_bytes(CSV)
        with patch.object(datasets, "LIMIT", len(CSV) - 1):
            self.rejected(self.request())
        self.assertEqual(self.listing()["layers"], [])

    def test_linked_staging(self):
        external = self.root / "external"
        self.stage.rename(external)
        try:
            self.stage.symlink_to(external, target_is_directory=True)
        except OSError:
            self.skipTest("Directory links unavailable")
        self.rejected(self.request())

    def test_duplicate_ids_bad_coordinates_and_malformed_csv(self):
        for data in (CSV.replace(b"002", b"001"), CSV.replace(b"002", b""),
                     CSV.replace(b"45", b"91"), CSV.replace(b"-75", b"nan"), CSV.replace(b"46", b""),
                     CSV.replace(b"x,y", b"x,x"), CSV + b"a,1\n", CSV + b"\xff"):
            self.csv.write_bytes(data)
            self.rejected(self.request(id_field="code"))
        self.assertEqual(list(self.saved.iterdir()), [])

    def geo(self, *features, **extra):
        data = json.dumps(dict(type="FeatureCollection", features=features, **extra))
        (self.stage / "survey.geojson").write_text(data, encoding="utf8")
        return self.request("survey.geojson")

    def test_geojson_sparse_properties_and_types(self):
        result = self.geo(feature(1, [2, 4], count=0, open=False), feature(2, [3, 5], open=None))
        receipt = result["structuredContent"]["layer"]
        self.assertEqual(receipt["crs"], "EPSG:4326")
        self.assertEqual(receipt["fields"], [dict(name="count", type="integer", missing=1),
                                            dict(name="open", type="boolean", missing=1)])

    def test_geojson_rejections_leave_no_partial_layers(self):
        pt = feature(1, [2, 4])
        self.rejected(self.geo(pt, pt))
        self.rejected(self.geo(pt, crs="EPSG:3857"))
        self.rejected(self.geo(feature(1, [1, 2, 3])))
        self.rejected(self.geo(feature(1, [1, True])))
        self.rejected(self.geo(feature(1, [1, 2], nested=[1])))
        for ring in ([[0, 0], [1, 0], [1, 1], [0, 1]], [[0, 0], [1, 1], [0, 1], [1, 0], [0, 0]]):
            self.rejected(self.geo(feature(1, [ring], "Polygon")))
        self.assertEqual(list(self.saved.iterdir()), [])

    def test_geopackage_selection_and_nulls(self):
        path = self.stage / "map.gpkg"
        for layer in ("roads", "stops"):
            raw.write(path, shapely.to_wkb(shapely.points([[10, 20], [15, 21]])),
                      [np.array([1, 2]), np.array(["a", None])], ["code", "name"],
                      driver="GPKG", layer=layer, geometry_type="Point", crs="EPSG:32633")
            if layer == "roads":
                first = self.request("map.gpkg", dataset_id="single")["structuredContent"]["layer"]
                self.assertEqual(first["layer"], "roads")
        self.rejected(self.request("map.gpkg"))
        self.rejected(self.request("map.gpkg", layer="absent"))
        result = self.request("map.gpkg", layer="stops", id_field="code")
        receipt = result["structuredContent"]["layer"]
        self.assertEqual((receipt["layer"], receipt["row_count"], receipt["crs"]), ("stops", 2, "EPSG:32633"))
        self.assertEqual(receipt["sha256"], sha256(path.read_bytes()).hexdigest())
        self.assertEqual(receipt["fields"][0]["type"], "int64")
        self.assertEqual(receipt["fields"][1]["missing"], 1)
        self.assertEqual(self.listing()["layers"], [first, receipt])

    def test_wrong_format_and_limits(self):
        (self.stage / "fake.gpkg").write_bytes(CSV)
        self.rejected(self.request("fake.gpkg"))
        with patch("launcher.urban_mcp_launcher.layers.ROWS", 1):
            self.rejected(self.request())
        with patch("launcher.urban_mcp_launcher.layers.FIELDS", 2):
            self.rejected(self.request())
        self.assertEqual(self.listing()["layers"], [])

    def test_pagination_and_tampering(self):
        for index in range(11):
            self.request(dataset_id=f"data{index:02}")["structuredContent"]
        page = self.listing()
        self.assertEqual(page["next_offset"], 10)
        last = self.listing(offset=page["next_offset"])
        self.assertIsNone(last["next_offset"])
        self.assertEqual(last["layers"][0]["dataset_id"], "data10")
        for name in ("source.csv", "manifest.json"):
            path = self.saved / "ds-data00" / name
            before = path.read_bytes()
            path.write_bytes(before + b" ")
            self.rejected(self.db.call("list_project_layers", self.project))
            path.write_bytes(before)
