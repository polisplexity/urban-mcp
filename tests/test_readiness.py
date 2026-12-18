"""Exercise real project preflights and follow-up calls against disposable synthetic data."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import rasterio
from rasterio.transform import from_origin

from launcher.urban_mcp_launcher import rasters, study_area
from launcher.urban_mcp_launcher.projects import Projects

BOUNDARY = dict(name="Synthetic survey", source_id="Synthetic", crs="EPSG:4326", units="degree",
                geometry=dict(type="Polygon", coordinates=[[[-76, 44], [-74, 44], [-74, 46], [-76, 46], [-76, 44]]]))
SOURCE = dict(dataset_id="points", axis_order="xy", x_unit="degree", y_unit="degree")
PROJECT = dict(SOURCE, target_crs="EPSG:32618", target_unit="m")
CROP = dict(dataset_id="cover", band=1, col=0, row=0, width=2, height=2, method="none")


def codes(entry):
    return {reason["code"] for reason in entry["blockers"]}


class ReadinessTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(self.root)
        self.pid = self.db.create("Pilot")["project_id"]
        self.path = self.root / self.pid
        self.stage = self.path / "inputs/staging"
        self.policy = self.path / "inputs/use-restrictions.json"
        self.call("select_project")

    def request(self, name, **kwargs):
        return self.db.call(name, {"project_id": self.pid, **kwargs})

    def call(self, name, **kwargs):
        result = self.request(name, **kwargs)
        self.assertIn("structuredContent", result)
        return result["structuredContent"]

    def check(self, name, **params):
        return self.call("check_analysis_readiness", operation=name, arguments=params)["operations"][name]

    def ingest(self, key="points", point="-75,45"):
        self.stage.mkdir(exist_ok=True)
        (self.stage / "survey.csv").write_text(f"x,y,field\n{point},private-value\n", encoding="utf8")
        self.call("import_dataset", dataset_id=key, filename="survey.csv", source_id="Synthetic points",
                  license="Example only", coordinates=dict(x="x", y="y", crs="EPSG:4326"))

    def raster(self):
        self.stage.mkdir(exist_ok=True)
        with rasterio.open(self.stage / "classes.tif", "w", driver="GTiff", count=1, width=2, height=2,
                           crs="EPSG:32618", dtype="uint8", transform=from_origin(500000, 4983000, 30, 30)) as dst:
            dst.write(np.array([[0, 1], [1, 2]], dtype="uint8"), 1)
        self.call("import_raster", dataset_id="cover", filename="classes.tif", source_id="Synthetic grid",
                  license="Example only", bands=[dict(role="cover", semantics="categorical")])

    def restrict(self, rules):
        self.policy.write_text(json.dumps(dict(schema_version=1, deny=rules)), encoding="utf8")

    def test_empty_project_reports_missing_data_and_runtime_without_optional_modules(self):
        with patch.object(study_area, "available", return_value=False):
            names = {t["name"] for t in self.db.catalog()["tools"]}
            self.assertIn("check_analysis_readiness", names)
            self.assertNotIn("transform_coordinates", names)
            result = self.call("check_analysis_readiness")
            self.assertEqual(result["available_layers"], [])
            self.assertEqual(result["runtime"], {"vector": False, "raster": False})
            self.assertTrue(all(not entry["ready"] for entry in result["operations"].values()))
            entry = result["operations"]["transform_coordinates"]
            self.assertTrue({"missing_data", "missing_runtime"} <= codes(entry))
            self.assertTrue(all(b["action"] for b in entry["blockers"]))
            self.assertIn("set_study_area", str(entry))
            self.assertIn("import_dataset", str(entry))
        self.assertEqual(list((self.path / "inputs").iterdir()), [])
        self.assertEqual(list((self.path / "prepared").iterdir()), [])

    def test_partially_provisioned_project_and_recovery(self):
        self.ingest()
        before = self.check("transform_coordinates", **PROJECT)
        self.assertEqual(codes(before), {"missing_data"})
        self.assertIn("set_study_area", str(before))
        attempt = self.request("transform_coordinates", **PROJECT)
        self.assertTrue(attempt["isError"])
        self.assertIn("study area", attempt["content"][0]["text"].lower())
        self.call("set_study_area", boundary=BOUNDARY)
        view = self.call("check_analysis_readiness")
        self.assertEqual(view["operations"]["transform_coordinates"]["status"], "needs_parameters")
        self.assertEqual(view["available_layers"][0]["dataset_id"], "points")
        self.assertNotIn("private-value", str(view))
        self.assertNotIn(str(self.root), str(view))
        self.assertFalse(self.check("validate_dataset", **SOURCE)["planar_measurements_allowed"])
        ready = self.check("transform_coordinates", **PROJECT)
        self.assertTrue(ready["ready"])
        self.assertTrue(ready["planar_measurements_allowed"])
        self.assertEqual(ready["blockers"], [])
        self.assertFalse((self.path / "prepared/coordinates").exists())
        call = ready["next_call"]
        receipt = self.db.call(call["name"], call["arguments"])["structuredContent"]["receipt"]
        self.assertTrue((self.path / receipt["output"]).is_file())

    def test_scope_and_calibration_cannot_be_satisfied_by_reference_cases(self):
        self.call("set_study_area", boundary=BOUNDARY)
        self.ingest()
        self.raster()
        operations = self.call("check_analysis_readiness")["operations"]
        for name in ("service_inventory", "nearest_service"):
            self.assertIn("missing_parameters", codes(operations[name]))
            self.assertFalse(operations[name]["ready"])
            self.assertNotIn("next_call", operations[name])
            self.assertEqual(operations[name]["type_matches_on_page"], {"points": ["points"]})
        self.assertIn("missing_data", codes(operations["service_inventory"]))
        self.assertEqual(operations["land_cover"]["status"], "needs_parameters")
        self.assertTrue({"missing_data", "missing_runtime"} <= codes(operations["sumo_scenario"]))
        entry = operations["swmm_scenario"]
        self.assertTrue({"missing_data", "missing_runtime"} <= codes(entry))
        self.assertFalse(entry["ready"])
        self.assertNotIn("next_call", entry)
        self.assertEqual(operations["land_cover"]["type_matches_on_page"], {"classified_grids": ["cover"]})
        self.assertTrue({"missing_runtime", "missing_data"} <= codes(operations["walking"]))
        self.assertFalse(operations["walking"]["ready"])
        self.assertEqual(operations["walking"]["type_matches_on_page"], {"points": ["points"]})
        self.restrict({"walking": ["walking"], "points": ["walking"]})
        result = self.call("check_analysis_readiness", operation="walking")
        self.assertEqual(result["operations"]["walking"]["type_matches_on_page"], {})
        self.assertIn("use_restriction", codes(result["operations"]["walking"]))
        for name in ("sumo_scenario", "swmm_scenario"):
            self.assertEqual(operations[name]["interpretation_blockers"][0]["code"], "missing_calibration")

    def test_geography_and_bad_arguments_are_distinct(self):
        self.call("set_study_area", boundary=BOUNDARY)
        self.ingest(point="-80,45")
        for name, args in (("validate_dataset", SOURCE), ("transform_coordinates", PROJECT)):
            self.assertEqual(codes(self.check(name, **args)), {"unsupported_geography"})
        self.assertEqual(codes(self.check("transform_coordinates", **dict(PROJECT, y_unit="m"))),
                         {"invalid_parameters"})
        self.assertEqual(codes(self.check("transform_coordinates", **dict(PROJECT, dataset_id="missing"))),
                         {"missing_data"})
        self.assertFalse((self.path / "prepared/coordinates").exists())

    def test_raster_checks_run_the_real_window_and_mask_path_without_writing(self):
        self.raster()
        with patch.object(rasters, "available", return_value=False):
            report = self.check("crop_raster", **CROP)
            self.assertEqual(codes(report), {"missing_runtime"})
        resized = dict(CROP, method="bilinear", out_width=4, out_height=4)
        entry = self.check("crop_raster", **resized)
        self.assertEqual(codes(entry), {"invalid_parameters"})
        self.assertIn("nearest", str(entry))
        attempt = self.request("crop_raster", **resized)
        self.assertTrue(attempt["isError"])
        self.assertIn("nearest", str(attempt))
        ready = self.check("crop_raster", **CROP)
        self.assertTrue(ready["ready"])
        self.assertFalse((self.path / "prepared/rasters").exists())
        call = ready["next_call"]
        receipt = self.db.call(call["name"], call["arguments"])["structuredContent"]["receipt"]
        self.assertEqual(receipt["result"]["pixel_count"], 4)

    def test_restrictions_apply_to_direct_calls_and_after_successful_preflight(self):
        self.ingest()
        self.call("set_study_area", boundary=BOUNDARY)
        ready = self.check("transform_coordinates", **PROJECT)
        self.restrict({"points": ["transform_coordinates"]})
        self.assertTrue(self.check("validate_dataset", **SOURCE)["ready"])
        self.assertEqual(codes(self.check("transform_coordinates", **PROJECT)), {"use_restriction"})
        call = ready["next_call"]
        rejected = self.db.call(call["name"], call["arguments"])
        self.assertTrue(rejected["isError"])
        self.assertIn("operator", str(rejected))
        self.assertFalse((self.path / "prepared/coordinates").exists())
        self.restrict({"*": ["*"]})
        self.assertTrue(self.request("validate_dataset", **SOURCE)["isError"])
        self.assertIn("use_restriction", codes(self.call("check_analysis_readiness")["operations"]["walking"]))

    def test_malformed_policy_fails_closed(self):
        self.raster()
        for content in ('{"deny":{}}', '{"schema_version":1,"deny":{"cover":["unknown"]}}',
                        '{"schema_version":1,"deny":{},"deny":{}}', "x" * 16385):
            self.policy.write_text(content, encoding="utf8")
            entry = self.check("crop_raster", **CROP)
            self.assertEqual(codes(entry), {"use_restriction"})
            self.assertTrue(self.request("crop_raster", **CROP)["isError"])
        self.assertFalse((self.path / "prepared/rasters").exists())

    def test_paging_does_not_bind_the_wrong_dataset(self):
        self.call("set_study_area", boundary=BOUNDARY)
        for index in range(11):
            self.ingest(key=f"layer{index:02}")
        report = self.call("check_analysis_readiness")
        self.assertEqual(report["next_offset"], 10)
        more = self.call("check_analysis_readiness", offset=10)
        self.assertEqual([item["dataset_id"] for item in more["available_layers"]], ["layer10"])
        self.assertIsNone(more["next_offset"])
        ready = self.check("transform_coordinates", **dict(PROJECT, dataset_id="layer10"))
        self.assertTrue(ready["ready"])
        self.assertEqual(ready["next_call"]["arguments"]["dataset_id"], "layer10")

    def test_selection_and_integrity(self):
        self.ingest()
        other = self.db.create("Unrelated")["project_id"]
        for invalid in (dict(project_id=other), dict(operation="other"), dict(operation="walking", arguments={}),
                        dict(operation="validate_dataset", arguments=dict(project_id=other)), dict(offset=True),
                        dict(arguments={}), dict(path="another"), dict(operation="validate_dataset", arguments=[])):
            self.assertTrue(self.request("check_analysis_readiness", **invalid)["isError"])
        self.call("select_project", project_id=other)
        self.assertEqual(self.call("check_analysis_readiness", project_id=other)["available_layers"], [])
        self.call("select_project")
        (self.path / "inputs/datasets/ds-points/source.csv").write_bytes(b"changed")
        self.assertTrue(self.request("check_analysis_readiness")["isError"])
        self.assertTrue(self.request("transform_coordinates", **PROJECT)["isError"])
