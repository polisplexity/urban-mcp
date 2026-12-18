"""Compare synthetic exports with readers independent of the corresponding writer."""
import base64
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import struct
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

import numpy as np
from pyogrio import raw
import shapely

from launcher.urban_mcp_launcher import exports
from launcher.urban_mcp_launcher.projects import Projects

BOUNDARY = dict(name="Synthetic survey", source_id="Synthetic triangle", license="Example only",
                crs="EPSG:4326", units="degree",
                geometry=dict(type="Polygon", coordinates=[[[-76, 44], [-74, 44], [-75, 46], [-76, 44]]]))
SOURCE = dict(dataset_id="survey", axis_order="xy", x_unit="degree", y_unit="degree")
CREDIT = "Encuesta sintética · edición 1"
ROWS = 'x,y,código,label,private\n-75,45,001,"Río, Norte",omit-me\n-74.8,45,002,,=formula\n'
EXPECTED = [[-75, 45], [-74.8, 45]]


def package_rows(path):
    """Read GeoPackage point headers and WKB directly with SQLite and struct."""
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        code, = db.execute("SELECT srs_id FROM gpkg_geometry_columns WHERE table_name='results'").fetchone()
        rows = db.execute('SELECT source_row, "código", label, geom FROM results ORDER BY source_row').fetchall()
    points = []
    for _, _, _, blob in rows:
        if blob[:2] != b"GP":
            raise ValueError("Not a GeoPackage geometry")
        start = 8 + (0, 32, 48, 48, 64)[(blob[3] >> 1) & 7]
        kind, x, y = struct.unpack_from(("<" if blob[start] else ">") + "Idd", blob, start + 1)
        if kind != 1:
            raise ValueError("Expected a 2D point")
        points.append((x, y))
    return code, rows, points


class ExportTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(self.root)
        self.pid = self.db.create("Synthetic survey")["project_id"]
        self.path = self.root / self.pid
        self.outputs = self.path / "outputs"
        self.call("select_project")
        self.call("set_study_area", boundary=BOUNDARY)
        stage = self.path / "inputs/staging"
        stage.mkdir()
        (stage / "survey.csv").write_bytes(ROWS.encode())
        self.call("import_dataset", filename="survey.csv", dataset_id="survey", license="Example only",
                  source_id="Synthetic survey v1", coordinates=dict(x="x", y="y", crs="EPSG:4326"))
        self.args = dict(SOURCE, format="gpkg", fields=["código", "label"], attribution=CREDIT)

    def request(self, name, **args):
        return self.db.call(name, {"project_id": self.pid, **args})

    def call(self, name, **args):
        result = self.request(name, **args)
        self.assertIn("structuredContent", result)
        return result["structuredContent"]

    def rejected(self, name, **args):
        result = self.request(name, **args)
        self.assertTrue(result.get("isError"))
        self.assertNotIn("structuredContent", result)
        self.assertNotIn(str(self.root), str(result))

    def export(self, **options):
        response = self.call("export_results", **{**self.args, **options})
        manifest = response["manifest"]
        directory = self.outputs / manifest["export_id"]
        data = (directory / "manifest.json").read_bytes()
        self.assertEqual(sha256(data).hexdigest(), response["manifest_sha256"])
        self.assertEqual(json.loads(data), manifest)
        self.assertEqual(manifest["origin"]["source_sha256"], sha256(ROWS.encode()).hexdigest())
        self.assertEqual(manifest["import_parameters"]["coordinates"], dict(x="x", y="y", crs="EPSG:4326"))
        self.assertEqual(manifest["attribution"], CREDIT)
        self.assertEqual(manifest["origin"]["license"], "Example only")
        self.assertEqual(manifest["rejected_rows"], [])
        self.assertTrue(manifest["limitations"])
        self.assertEqual(manifest["row_count"], 2)
        self.assertNotIn(str(self.root), str(manifest))
        return manifest

    def page(self, manifest, **options):
        return self.call("read_result_page", dataset_id="survey", export_id=manifest["export_id"], **options)["page"]

    def test_independent_readers_verify_unicode_counts_and_geometry(self):
        for fmt in ("gpkg", "geojson", "csv"):
            with self.subTest(fmt=fmt):
                manifest = self.export(format=fmt)
                path = self.path / manifest["output"]
                self.assertEqual(manifest["output_sha256"], sha256(path.read_bytes()).hexdigest())
                self.assertEqual((manifest["crs"], manifest["units"]), ("EPSG:4326", "degree"))
                self.assertNotIn(b"omit-me", path.read_bytes())
                if fmt == "gpkg":
                    code, rows, points = package_rows(path)
                    self.assertEqual(code, 4326)
                    self.assertEqual([row[:3] for row in rows], [(1, "001", "Río, Norte"), (2, "002", None)])
                else:
                    options = dict(GEOM_POSSIBLE_NAMES="geometry_wkt", KEEP_GEOM_COLUMNS="NO") if fmt == "csv" else {}
                    meta, _, wkb, columns = raw.read(path, **options)
                    self.assertEqual(meta["fields"].tolist(), ["source_row", "código", "label"])
                    self.assertEqual(columns[1].tolist(), ["001", "002"])
                    self.assertEqual(columns[2][0], "Río, Norte")
                    self.assertEqual(len(wkb), 2)
                    points = shapely.get_coordinates(shapely.from_wkb(wkb))
                np.testing.assert_allclose(points, EXPECTED, rtol=0, atol=1e-10)
                first = self.page(manifest, limit=1)
                second = self.page(manifest, offset=first["next_offset"], limit=1)
                self.assertEqual(first["rows"][0]["label"], "Río, Norte")
                self.assertEqual(second["rows"][0]["source_row"], 2)
                self.assertIsNone(second["rows"][0]["label"])
                self.assertIsNone(second["next_offset"])

    def test_byte_pages_after_restart_reconstruct_the_exact_file(self):
        manifest = self.export()
        self.db = Projects(self.root)
        self.call("select_project")
        data, offset, pages = bytearray(), 0, 0
        while offset is not None:
            page = self.page(manifest, mode="bytes", offset=offset)
            data.extend(base64.b64decode(page["base64"], validate=True))
            offset = page["next_offset"]
            pages += 1
            if offset is not None:
                self.assertEqual(offset, len(data))
        self.assertGreater(pages, 1)
        self.assertEqual(len(data), manifest["size_bytes"])
        self.assertEqual(sha256(data).hexdigest(), manifest["output_sha256"])

    def test_conversion_links_and_explicit_wgs84(self):
        receipt = self.call("transform_coordinates", **SOURCE, target_crs="EPSG:32618", target_unit="m")["receipt"]
        self.args["conversion_id"] = receipt["conversion_id"]
        result = self.export()
        code, rows, points = package_rows(self.path / result["output"])
        self.assertEqual((code, result["units"]), (32618, "m"))
        np.testing.assert_allclose(points[0], [500000, 4982950.400227], rtol=0, atol=0.001)
        self.assertEqual(rows[0][1], "001")
        self.assertEqual(result["conversion"], receipt)
        self.rejected("export_results", **dict(self.args, format="geojson"))
        geo = self.export(format="geojson", to_wgs84=True)
        self.assertTrue(geo["wgs84_operation"])
        features = json.loads((self.path / geo["output"]).read_bytes())["features"]
        np.testing.assert_allclose([f["geometry"]["coordinates"] for f in features], EXPECTED, rtol=0, atol=1e-9)
        (self.path / receipt["output"]).write_bytes(b"changed")
        self.rejected("read_result_page", dataset_id="survey", export_id=result["export_id"])
        self.rejected("export_results", **self.args)

    def test_changed_inputs_or_output_block_stale_pages(self):
        manifest = self.export()
        path = self.path / manifest["output"]
        for file in (path, path.parent / "manifest.json", self.path / "inputs/datasets/ds-survey/source.csv"):
            with self.subTest(name=file.name):
                before = file.read_bytes()
                file.write_bytes(before + b" ")
                for mode in ("rows", "bytes"):
                    self.rejected("read_result_page", dataset_id="survey", export_id=manifest["export_id"], mode=mode)
                if file.name == "source.csv":
                    self.rejected("export_results", **self.args)
                file.write_bytes(before)
        self.call("set_study_area", boundary=BOUNDARY)
        self.rejected("read_result_page", dataset_id="survey", export_id=manifest["export_id"])

    def test_no_overwrite_or_paths_and_no_partial_output(self):
        for change in (dict(path="../other"), dict(filename="map.gpkg"), dict(export_id="chosen"),
                       dict(format="../other"), dict(format="csv", fields=["private"]),
                       dict(attribution=""), dict(fields=["código", "código"]), dict(fields=["missing"]),
                       dict(dataset_id="../survey"), dict(conversion_id="../other")):
            self.rejected("export_results", **{**self.args, **change})
        with patch.object(exports, "LIMIT", 10):
            self.rejected("export_results", **self.args)
        self.assertEqual(list(self.outputs.iterdir()), [])
        first = self.export()
        reference = (self.path / first["output"]).read_bytes()
        with patch.object(exports, "uuid4", return_value=UUID(hex=first["export_id"])):
            self.rejected("export_results", **self.args)
        second = self.export()
        self.assertNotEqual(first["export_id"], second["export_id"])
        self.assertEqual((self.path / first["output"]).read_bytes(), reference)

    def test_page_arguments_and_project_isolation(self):
        m = self.export(fields=[])
        self.assertEqual(m["columns"], ["source_row"])
        query = dict(dataset_id="survey", export_id=m["export_id"])
        other = self.db.create("Other")["project_id"]
        for change in (dict(export_id="../other"), dict(path="any"), dict(offset=-1), dict(limit=101),
                       dict(limit=False), dict(offset=2), dict(dataset_id="other"), dict(project_id=other),
                       dict(mode="bytes", limit=1), dict(mode="raw")):
            self.rejected("read_result_page", **{**query, **change})
        self.call("select_project", project_id=other)
        self.rejected("read_result_page", project_id=other, **query)

    def test_readiness_and_changed_use_rules(self):
        status = self.call("check_analysis_readiness", operation="export_results", arguments=self.args)
        ready = status["operations"]["export_results"]
        self.assertTrue(ready["ready"])
        self.assertEqual(list(self.outputs.iterdir()), [])
        manifest = self.export()
        policy = self.path / "inputs/use-restrictions.json"
        for denied in ("export_results", "validate_dataset"):
            policy.write_text(json.dumps(dict(schema_version=1, deny={"survey": [denied]})), encoding="utf8")
            self.rejected("export_results", **self.args)
            self.rejected("read_result_page", dataset_id="survey", export_id=manifest["export_id"])
            status = self.call("check_analysis_readiness", operation="export_results", arguments=self.args)
            self.assertEqual(status["operations"]["export_results"]["blockers"][0]["code"], "use_restriction")

    def test_geojson_polygon_orientation_and_geopackage_crosswalk(self):
        staging = self.path / "inputs/staging"
        shape = shapely.Polygon([(-75.2, 44.8), (-75, 45.2), (-74.8, 44.8), (-75.2, 44.8)])
        raw.write(staging / "zones.gpkg", shapely.to_wkb([shape]), [np.array(["Área 1"])], ["zone"],
                  layer="zones", driver="GPKG", geometry_type="Polygon", crs="EPSG:4326")
        self.call("import_dataset", dataset_id="zones", filename="zones.gpkg",
                  source_id="Synthetic zones", license="Example")
        args = dict(self.args, dataset_id="zones", fields=["zone"], format="geojson")
        manifest = self.call("export_results", **args)["manifest"]
        feature = json.loads((self.path / manifest["output"]).read_bytes())["features"][0]
        self.assertEqual(feature["properties"], dict(source_row=1, source_fid=1, zone="Área 1"))
        reopened = shapely.geometry.shape(feature["geometry"])
        self.assertTrue(reopened.equals(shape))
        self.assertTrue(reopened.exterior.is_ccw)

    def test_row_byte_budget_never_skips_rows(self):
        staging = self.path / "inputs/staging"
        content = "x,y,label" + chr(10) + ("-75,45," + "é" * 2500 + chr(10)) * 3
        (staging / "long.csv").write_bytes(content.encode())
        self.call("import_dataset", filename="long.csv", dataset_id="long", license="Example only",
                  source_id="Synthetic long labels", coordinates=dict(x="x", y="y", crs="EPSG:4326"))
        args = dict(self.args, dataset_id="long", fields=["label"], format="csv")
        key = self.call("export_results", **args)["manifest"]["export_id"]
        offset = 0
        seen = []
        while offset is not None:
            page = self.call("read_result_page", dataset_id="long", export_id=key, offset=offset, limit=100)["page"]
            self.assertEqual(len(page["rows"]), 1)
            seen.append(page["rows"][0]["source_row"])
            offset = page["next_offset"]
        self.assertEqual(seen, [1, 2, 3])

    def test_output_directory_link_is_rejected(self):
        elsewhere = self.root / "other"
        elsewhere.mkdir()
        self.outputs.rmdir()
        try:
            self.outputs.symlink_to(elsewhere, target_is_directory=True)
        except OSError:
            self.skipTest("Directory links unavailable")
        self.rejected("export_results", **self.args)
        self.assertEqual(list(elsewhere.iterdir()), [])
