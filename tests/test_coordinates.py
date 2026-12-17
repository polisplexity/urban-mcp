"""Synthetic vector and boundary fixtures. No municipal files or remote grids."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from pyogrio import raw
from pyproj import Proj
import shapely

from launcher.urban_mcp_launcher.projects import Projects

STUDY = dict(name="Synthetic district", source_id="Example boundary", crs="EPSG:4326", units="degree",
             geometry=dict(type="Polygon", coordinates=[[[-76, 44], [-74, 44], [-74, 46], [-76, 46], [-76, 44]]]))
PROJECTED = dict(STUDY, crs="EPSG:32618", units="m", geometry=dict(type="Polygon", coordinates=[
    [[499000, 4982000], [501000, 4982000], [501000, 4984000], [499000, 4984000], [499000, 4982000]]]))
UTM = dict(target_crs="EPSG:32618", target_unit="m")
TOLERANCE_M = 0.001


class CoordinatesTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(self.root)
        self.pid = self.db.create("Synthetic study")["project_id"]
        self.path = self.root / self.pid
        self.stage = self.path / "inputs/staging"
        self.stage.mkdir()
        self.outputs = self.path / "prepared/coordinates"
        self.args = dict(project_id=self.pid, dataset_id="stops", axis_order="xy", x_unit="degree", y_unit="degree")
        self.db.call("select_project", dict(project_id=self.pid))

    def boundary(self, data=STUDY):
        reply = self.db.call("set_study_area", dict(project_id=self.pid, boundary=data))
        self.assertIn("structuredContent", reply)

    def ingest(self, name, **kwargs):
        reply = self.db.call("import_dataset", dict(project_id=self.pid, dataset_id="stops", filename=name,
                                                   source_id="Synthetic stops v1", license="Example only", **kwargs))
        self.assertIn("structuredContent", reply)
        return reply["structuredContent"]["layer"]

    def csv(self, rows="-75,45\n", crs="EPSG:4326"):
        (self.stage / "points.csv").write_text("x,y\n" + rows, encoding="utf8")
        return self.ingest("points.csv", coordinates=dict(x="x", y="y", crs=crs))

    def validate(self, **kwargs):
        return self.db.call("validate_dataset", {**self.args, **kwargs})["structuredContent"]["validation"]

    def convert(self, **overrides):
        return self.db.call("transform_coordinates", {**self.args, **UTM, **overrides})

    def blocked(self, reason, **kwargs):
        result = self.validate(**kwargs)
        self.assertFalse(result["planar_measurements_allowed"])
        self.assertIn(reason, result["blockers"][0].lower())

    def rejected(self, **kwargs):
        reply = self.convert(**kwargs)
        self.assertTrue(reply.get("isError"))
        self.assertNotIn("structuredContent", reply)
        self.assertNotIn(str(self.path), str(reply))

    def test_native_projection_and_restart(self):
        original = self.csv("-75,45\n-74.6,45.2\n")
        self.boundary()
        source = self.path / "inputs/datasets/ds-stops/source.csv"
        before = source.read_bytes()
        self.blocked("utm")
        self.assertFalse(self.outputs.exists())
        receipt = self.convert()["structuredContent"]["receipt"]
        self.assertEqual(receipt["origin"]["source_sha256"], original["sha256"])
        self.assertEqual(receipt["origin"]["study_revision"], 1)
        self.assertTrue(receipt["always_xy"])
        self.assertIn("utm", receipt["operation"])
        self.assertTrue(receipt["result"]["planar_measurements_allowed"])
        output = self.path / receipt["output"]
        self.assertEqual(sha256(output.read_bytes()).hexdigest(), receipt["output_sha256"])
        self.assertEqual(json.loads((output.parent / "receipt.json").read_bytes()), receipt)
        meta, _, wkb, cols = raw.read(output, layer="coordinates")
        self.assertEqual(meta["crs"], "EPSG:32618")
        self.assertEqual(cols[0].tolist(), [1, 2])
        points = shapely.get_coordinates(shapely.from_wkb(wkb))
        native = Proj("EPSG:32618")
        expected = [native(-75, 45), native(-74.6, 45.2)]
        np.testing.assert_allclose(points, expected, atol=TOLERANCE_M, rtol=0)
        np.testing.assert_allclose(points[0], [500000, 4982950.400227], atol=TOLERANCE_M, rtol=0)
        other = self.convert()["structuredContent"]["receipt"]
        self.assertNotEqual(other["conversion_id"], receipt["conversion_id"])
        self.assertEqual(source.read_bytes(), before)
        self.db = Projects(self.root)
        self.db.call("select_project", dict(project_id=self.pid))
        self.assertEqual(self.validate(conversion_id=receipt["conversion_id"]), receipt["result"])

    def test_missing_study_and_source_units(self):
        self.csv()
        self.blocked("study area")
        self.rejected()
        self.boundary()
        for reason, change in (("mixed", dict(x_unit="m")), ("axis", dict(axis_order="yx")),
                               ("source units", dict(x_unit="m", y_unit="m"))):
            self.blocked(reason, **change)
            self.rejected(**change)
        self.assertFalse(self.outputs.exists())

    def test_unknown_crs_and_inappropriate_targets(self):
        self.csv()
        self.boundary()
        for change in (dict(target_crs="EPSG:999999"), dict(target_crs="EPSG:32633"),
                       dict(target_unit="degree"), dict(target_crs="EPSG:4326", target_unit="degree"),
                       dict(target_crs="EPSG:2263"), dict(target_crs=None), dict(target_crs="+proj=utm")):
            self.rejected(**change)
        self.assertTrue(self.db.call("transform_coordinates", self.args)["isError"])
        with patch("pyproj.network.is_network_enabled", return_value=True):
            self.rejected()
        self.assertFalse(self.outputs.exists())

    def test_unknown_source_crs_in_saved_record(self):
        self.csv()
        self.boundary()
        folder = self.path / "inputs/datasets/ds-stops"
        path = folder / "manifest.json"
        record = json.loads(path.read_bytes())
        record["crs"] = "EPSG:999999"
        path.write_bytes(json.dumps(record).encode())
        (folder / "manifest.sha256").write_bytes(sha256(path.read_bytes()).hexdigest().encode())
        self.blocked("crs")
        self.rejected()

    def test_likely_axis_reversal_does_not_auto_correct(self):
        self.csv("45,-75\n")
        self.boundary()
        self.blocked("reversed axes")
        self.rejected()
        self.assertFalse(self.outputs.exists())

    def test_partial_coverage_blocks_entire_conversion(self):
        self.csv("-75,45\n-73,45\n")
        self.boundary()
        self.blocked("outside")
        self.rejected()
        self.assertFalse(self.outputs.exists())

    def test_full_shape_must_avoid_holes(self):
        self.boundary(dict(STUDY, geometry=dict(type="Polygon", coordinates=[
            *STUDY["geometry"]["coordinates"], [[-75.1, 44.9], [-75.1, 45.1], [-74.9, 45.1],
                                                [-74.9, 44.9], [-75.1, 44.9]]])))
        line = dict(type="LineString", coordinates=[[-75.5, 45], [-74.5, 45]])
        obj = dict(type="FeatureCollection", features=[dict(type="Feature", properties={}, geometry=line)])
        (self.stage / "line.geojson").write_bytes(json.dumps(obj).encode())
        self.ingest("line.geojson")
        self.blocked("outside")
        self.rejected()

    def test_geojson_to_study_crs_and_web_mercator(self):
        self.boundary(PROJECTED)
        feature = dict(type="Feature", geometry=dict(type="Point", coordinates=[-75, 45]), properties={})
        (self.stage / "a.geojson").write_bytes(json.dumps(dict(type="FeatureCollection", features=[feature])).encode())
        self.ingest("a.geojson")
        self.blocked("different study crs")
        self.assertTrue(self.convert()["structuredContent"]["receipt"]["result"]["planar_measurements_allowed"])
        web = self.convert(target_crs="EPSG:3857")["structuredContent"]["receipt"]
        self.assertIn("utm", web["comparison_operation"])
        self.assertFalse(web["result"]["planar_measurements_allowed"])

    def test_geopackage_inverse_preserves_source_fids(self):
        self.boundary(PROJECTED)
        raw.write(self.stage / "a.gpkg", shapely.to_wkb(shapely.points([[500000, 4982950.400227]])),
                  [np.array([123])], ["code"], driver="GPKG", layer="survey", geometry_type="Point", crs="EPSG:32618")
        self.ingest("a.gpkg")
        self.args.update(x_unit="m", y_unit="m")
        self.assertTrue(self.validate()["planar_measurements_allowed"])
        receipt = self.convert(target_crs="EPSG:4326", target_unit="degree")["structuredContent"]["receipt"]
        self.assertFalse(receipt["result"]["planar_measurements_allowed"])
        meta, _, wkb, cols = raw.read(self.path / receipt["output"])
        self.assertEqual(meta["fields"].tolist(), ["source_row", "source_fid"])
        self.assertEqual(cols[1].tolist(), [1])
        np.testing.assert_allclose(shapely.get_coordinates(shapely.from_wkb(wkb)), [[-75, 45]], atol=1e-8, rtol=0)

    def test_stale_revision_and_changed_bytes(self):
        self.boundary()
        self.csv()
        receipt = self.convert()["structuredContent"]["receipt"]
        key = receipt["conversion_id"]
        for path, reason in ((self.path / receipt["output"], "changed coordinate output"),
                             (self.outputs / key / "receipt.json", "changed coordinate receipt"),
                             (self.path / "inputs/datasets/ds-stops/source.csv", "content has changed")):
            saved = path.read_bytes()
            path.write_bytes(saved + b" ")
            self.blocked(reason, conversion_id=key)
            path.write_bytes(saved)
        self.boundary()
        self.blocked("revision", conversion_id=key)
        self.blocked("invalid conversion", conversion_id="../other")

    def test_wrong_projected_region_and_no_fallback(self):
        self.boundary(PROJECTED)
        self.csv("-74,45\n")
        self.blocked("different study crs")
        self.rejected()
        self.rejected(target_crs="EPSG:3857")
        self.assertFalse(self.outputs.exists())

    def test_optional_tools_and_incomplete_declarations(self):
        with patch("launcher.urban_mcp_launcher.datasets.available", return_value=False):
            names = {tool["name"] for tool in self.db.catalog()["tools"]}
            self.assertFalse(names & {"validate_dataset", "transform_coordinates"})
            self.rejected()
        for key in self.args:
            partial = {k: v for k, v in self.args.items() if k != key}
            self.assertTrue(self.db.call("validate_dataset", partial)["isError"])

    def test_requires_selection_and_safe_storage(self):
        self.csv()
        self.boundary()
        self.rejected(dataset_id="../other")
        self.rejected(project_id="0" * 32)
        with patch("launcher.urban_mcp_launcher.coordinates.OUTPUT_LIMIT", 100):
            self.rejected()
        self.assertEqual(list(self.outputs.iterdir()), [])
        self.db = Projects(self.root)
        self.rejected()
