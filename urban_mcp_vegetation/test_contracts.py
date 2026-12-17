"""Synthetic diagnostic/integrity regressions; these are not municipal observations."""
import copy
import hashlib
import io
import json
import math
import os
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch
import warnings
import zipfile

import numpy as np

from . import atlas, data, districts, engine, patches, radius


class AtlasContracts(unittest.TestCase):
    def test_band_edges_and_symbolic_height(self):
        for pixels, band in [(0, 0), (19, 0), (20, 1), (40, 2), (60, 3), (80, 4), (100, 4)]:
            result = atlas.symbol("a", "a", pixels, 100)
            self.assertEqual(result["band"], band)
            self.assertEqual(result["display_m"], 20*pixels)
        self.assertEqual(atlas.symbol("a", "a", 199999999, 1000000000)["band"], 0)

    def test_no_land_is_distinct_from_zero_vegetation(self):
        empty = atlas.symbol("a", "a", 0, 0)
        zero = atlas.symbol("b", "b", 0, 10)
        self.assertIsNone(empty["percent"])
        self.assertIsNone(empty["display_m"])
        self.assertNotEqual(empty["color"], zero["color"])
        self.assertEqual(atlas.lowest({"a": empty, "b": zero}), [zero])

    def test_invalid_counts_and_coordinates(self):
        for counts in ((True, 1), (-1, 10), (2, 1), (1, 0)):
            with self.assertRaises(ValueError):
                atlas.symbol("x", "x", *counts)
        for xy in ((True, 0), (0, -91), (float("nan"), 0), (181, 50)):
            with self.assertRaisesRegex(ValueError, "WGS84"):
                atlas.at_point("helsinki", *xy)

    def test_hole_multipart_and_source_text(self):
        import geopandas as gpd
        from shapely.geometry import Polygon, MultiPolygon, box
        shell = Polygon([(1, 1), (5, 1), (5, 5), (1, 5)], [[(2, 2), (2, 3), (3, 3), (3, 2)]])
        zones = gpd.GeoDataFrame({"zone_id": ["x"]}, crs=4326,
                                 geometry=[MultiPolygon([shell, box(7, 1, 8, 2)])])
        records = {"x": atlas.symbol("x", "A & B <area>", 0, 0)}
        meta = {"title": "Synthetic", "analysis_crs": "EPSG:3857", "legend": [], "limits": "",
                "credits": [], "source": {"captured_at": "2026-12-17"}}
        svg = ET.fromstring(atlas.render_svg(zones.to_crs(3857), records, meta))
        self.assertEqual(svg.find("{*}path").attrib["d"].count("M"), 3)
        kml = ET.fromstring(atlas.render_kml(zones, records, meta))
        self.assertEqual(len(kml.findall(".//{*}Polygon")), 2)
        self.assertEqual(len(kml.findall(".//{*}innerBoundaryIs")), 1)
        self.assertTrue(all(x.text == "0" for x in kml.findall(".//{*}extrude")))
        self.assertIn("A & B <area>", kml.findtext(".//{*}Placemark/{*}name"))


class VegetationContracts(unittest.TestCase):
    def test_radius_centre_inclusive_and_tangent_excluded(self):
        from rasterio.transform import from_origin

        transform = from_origin(0, 10, 10, 10)
        hit = radius.masks(transform, (1, 4), 5, 5, 10)
        self.assertEqual(hit["centre"].tolist(), [[True, True, False, False]])
        hit = radius.masks(transform, (1, 4), 5, 5, 15)
        self.assertEqual(hit["positive_overlap"].tolist(), [[True, True, False, False]])
        hit = radius.masks(transform, (1, 4), 5, 5, 16)
        self.assertEqual(hit["positive_overlap"].tolist(), [[True, True, True, False]])
        with self.assertRaises(ValueError):
            radius.masks(from_origin(0, 10, 10, 5), (1, 4), 5, 5, 16)

    def test_radius_separates_missing_water_and_outside_cells(self):
        pixels = np.array([[10, 10, 80, 0, 50]])
        labels = np.array([[0, 2, 3, 3, 3]])
        selected = np.ones_like(labels, dtype=bool)
        r = radius.summarize(pixels, labels, selected, data.recipe())
        self.assertEqual((r["tree_class_grid_m2"], r["outside_district_cells"], r["valid_land_pixels"]),
                         (100, 1, 2))
        self.assertEqual(r["tree_class_share_of_valid_land"], 0.5)
        self.assertEqual(r["vegetation_share_of_valid_all"], 1/3)
        for subset in (pixels == 80, pixels == 0, labels == 0):
            self.assertIsNone(radius.summarize(pixels, labels, subset, data.recipe())["tree_class_share_of_valid_land"])

    def test_radius_invalid_arguments_precede_data_access(self):
        for args in [(True, 60, 500), (24, math.nan, 500), (24, 60, 10.5), (24, 60, True)]:
            with self.assertRaises(ValueError):
                radius.profile("helsinki", *args)

    def test_district_bounds_crs_and_pages(self):
        args = ["helsinki", "EPSG:3067", [1, 2, 3, 4], 0, 25]
        districts.validate(*args)
        for index, bad in [(0, "unknown"), (1, "EPSG:28992"), (2, [0, 1, 2]),
                           (2, [0, 0, math.inf, 1]), (2, [0, 0, True, 1]),
                           (2, [0, 0, 100001, 1]), (3, True), (4, 0), (4, 26)]:
            with self.subTest(index=index, value=bad), self.assertRaises(ValueError):
                districts.validate(*args[:index], bad, *args[index+1:])

    def test_district_source_rejects_partial_or_unrelated_pages(self):
        row = {"properties": {"gemeentecode": "GM0363", "jaar": 2025, "wijkcode": "A"}}
        wfs = {"features": [row], "numberMatched": 1,
               "crs": {"properties": {"name": "urn:ogc:def:crs:EPSG::28992"}}}
        self.assertEqual(districts.source_ids("amsterdam", wfs), {"A"})
        for bad in [{"links": [{"rel": "next"}]}, {"numberMatched": 2}, {"numberReturned": 0},
                    {"crs": {"properties": {"name": "EPSG:4326"}}},
                    {"features": [row, row], "numberMatched": 2},
                    {"features": [{"properties": {"gemeentecode": "GM0363", "jaar": 2024}}]}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                districts.source_ids("amsterdam", {**wfs, **bad})
        page = {"count": 1, "results": [{"municipality": "helsinki", "origin_id": 101}],
                "next": None, "previous": None}
        self.assertEqual(districts.source_ids("helsinki", page), {"101"})
        for bad in [{"next": "page2"}, {"previous": "page1"}, {"count": 2}]:
            with self.assertRaises(ValueError):
                districts.source_ids("helsinki", {**page, **bad})

    def test_window_excludes_touch_and_uses_union_for_overlaps(self):
        import geopandas as gpd
        from shapely.geometry import box

        zones = gpd.GeoDataFrame({"zone_id": ["B", "A", "C"], "name": ["two", "one", "touch"],
                                  "population": [10, math.nan, 0]},
                                 geometry=[box(0, 0, 2, 2), box(1, 0, 4, 2), box(3, 0, 5, 1)])
        first, last = [districts.intersect(zones, [0, 0, 3, 3], i, 1) for i in (0, 1)]
        self.assertEqual((first["matched"], first["next_offset"], last["next_offset"]), (2, 1, None))
        self.assertEqual((first["covered_m2"], first["outside_districts_m2"]), (6, 3))
        self.assertEqual(first["results"][0]["zone_id"], "A")
        self.assertIsNone(first["results"][0]["whole_district_population"])
        self.assertFalse(first["results"][0]["whole_district"])
        self.assertTrue(last["results"][0]["whole_district"])
        self.assertEqual(last["results"][0]["whole_district_population"], 10)

    def test_diagonal_adjacency_changes_patches_without_changing_land_share(self):
        pixels = np.array([[10, 80, 0], [50, 40, 50], [0, 80, 30]], dtype="uint8")
        result = patches.measure(pixels, np.ones_like(pixels, dtype=bool))
        self.assertEqual((result["water_pixels"], result["nodata_pixels"]), (2, 2))
        self.assertEqual(result["vegetation_share_of_valid_land"], 3/5)
        self.assertEqual(result["edge"]["patches"], 3)
        self.assertEqual(result["edge_or_corner"]["largest_pixels"], 3)
        self.assertEqual(result["edge_or_corner"]["largest_share_of_vegetation"], 1)

    def test_patch_holes_zone_edges_and_one_hectare_equality(self):
        pixels = np.full((10, 11), 10, dtype="uint8")
        inside = np.ones_like(pixels, dtype=bool)
        inside[:, -1] = False
        self.assertEqual(patches.measure(pixels, inside)["edge"]["patches_at_least_one_ha"], 1)
        pixels[3, 2] = 80
        result = patches.measure(pixels, inside)
        self.assertEqual(result["edge"]["largest_ha"], .99)
        self.assertEqual(result["edge"]["patches_at_least_one_ha"], 0)
        inside[:, 4] = False
        self.assertEqual(patches.measure(pixels, inside)["edge_or_corner"]["patches"], 2)

    def test_no_land_is_unknown_but_valid_bare_land_has_zero_patches(self):
        for code in (80, 0, 60):
            pixels = np.full((2, 2), code, dtype="uint8")
            result = patches.measure(pixels, np.ones_like(pixels, dtype=bool))
            for rule in ("edge", "edge_or_corner"):
                self.assertIsNone(result[rule]["largest_share_of_vegetation"])
                self.assertEqual(result[rule]["patches"], 0 if code == 60 else None)
                self.assertEqual(result[rule]["largest_share_of_valid_land"], 0 if code == 60 else None)

    def test_water_does_not_dilute_the_land_denominator(self):
        result = engine.counts_to_metrics({10: 2, 50: 2, 80: 6, 0: 2}, [10, 20, 30, 40, 90, 95, 100])
        self.assertEqual(result["vegetation_share_of_valid_land"], .5)
        self.assertEqual(result["vegetation_share_of_valid_all"], .2)
        self.assertEqual(result["valid_fraction_of_zone_pixels"], 10/12)

    def test_no_valid_land_is_unknown_not_zero_vegetation(self):
        for counts in [{80: 10}, {0: 10}, {}]:
            with self.subTest(counts=counts):
                result = engine.counts_to_metrics(counts, [10, 20, 30, 40, 90, 95, 100])
                self.assertIsNone(result["vegetation_share_of_valid_land"])
                self.assertIsNone(result["tree_class_share_of_valid_land"])

    def test_cropland_is_explicitly_included_and_tree_class_is_separate(self):
        result = engine.counts_to_metrics({10: 2, 40: 4, 50: 4}, data.recipe()["vegetation_classes"])
        self.assertEqual(result["vegetation_share_of_valid_land"], .6)
        self.assertEqual(result["tree_class_share_of_valid_land"], .2)

    def test_unknown_or_negative_class_counts_are_rejected(self):
        for counts in [{11: 1}, {50: -1}]:
            with self.assertRaisesRegex(ValueError, "Invalid class counts"):
                engine.counts_to_metrics(counts, data.recipe()["vegetation_classes"])

    def test_unknown_city_and_unsafe_run_identifiers_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown city"):
            data.city_config("../../../outside")
        for value in ["../outside", "", "a"*49]:
            with self.assertRaisesRegex(ValueError, "run_id"):
                engine.token(value)

    def test_manifest_requires_exact_recipe_and_required_files(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            manifest = {"city": "helsinki", "case": data.recipe()["id"], "recipe_sha256": data.sha(data.CASE/"recipe.json"), "source_tiles": [], "files": {}}
            data.dump(base/"manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "required files"):
                data.verify("helsinki", base)
            manifest["recipe_sha256"] = "0"*64
            data.dump(base/"manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                data.verify("helsinki", base)

    def test_input_content_tampering_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            for name in ["zones.geojson", "requests.json", "source-test.tif"]:
                (base/name).write_bytes(b"original fixture")
            manifest = {"city": "helsinki", "case": data.recipe()["id"], "recipe_sha256": data.sha(data.CASE/"recipe.json"), "source_tiles": [{"file": "source-test.tif"}], "files": {name: {"bytes": (base/name).stat().st_size, "sha256": data.sha(base/name)} for name in ["zones.geojson", "requests.json", "source-test.tif"]}}
            data.dump(base/"manifest.json", manifest)
            data.verify("helsinki", base)
            (base/"source-test.tif").write_bytes(b"tampered fixture")
            with self.assertRaisesRegex(ValueError, "integrity failure"):
                data.verify("helsinki", base)

    def test_threshold_is_bounded_before_missing_data_is_read(self):
        for threshold in [float("nan"), float("inf"), -0.1, 1.1, True, False]:
            with self.assertRaisesRegex(ValueError, "threshold"):
                engine.analyze("helsinki", "fixture-only", threshold)

    def test_report_distinguishes_adjacent_thresholds(self):
        summary = dict(city="helsinki", population_date="2025-12-31", landcover_year=2021,
                       eligible_zone_count=2, low_vegetation_zone_count=0, low_zones_with_unknown_population=[],
                       population_in_low_vegetation_zones=0, threshold=.2, limits=[])
        self.assertIn("strictly below 20% in 0 of 2 zones", engine.report_text(summary))
        summary.update(threshold=math.nextafter(.2, 1), low_vegetation_zone_count=1)
        self.assertIn("strictly below 20.000000000000004% in 1 of 2 zones", engine.report_text(summary))
        self.assertIn("the one zone below the threshold", engine.report_text(summary))

    def test_report_distinguishes_unknown_population_from_published_zero(self):
        summary = dict(city="amsterdam", population_date="2025-01-01", landcover_year=2021,
                       eligible_zone_count=2, low_vegetation_zone_count=2, low_zones_with_unknown_population=["A", "B"],
                       population_in_low_vegetation_zones=0, threshold=.4, limits=[])
        text = engine.report_text(summary)
        self.assertIn("Population is unknown for A, B.", text)
        self.assertIn("No published population total", text)
        self.assertNotIn("0 residents", text)
        summary.update(low_zones_with_unknown_population=["A"])
        self.assertIn("1 of the 2 zones below the threshold totals 0 residents.", engine.report_text(summary))

    def restore_fixture(self, entries, expected_error, corrupt_hash=False):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            case = base/"case"
            case.mkdir()
            (case/"recipe.json").write_bytes((data.CASE/"recipe.json").read_bytes())
            stream = io.BytesIO()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(stream, "w") as z:
                    for name, payload in entries:
                        z.writestr(name, payload)
            payload = stream.getvalue()
            lock = {"url": "https://example.invalid/synthetic-snapshot.zip", "bytes": len(payload), "sha256": "0"*64 if corrupt_hash else hashlib.sha256(payload).hexdigest(), "manifest_sha256": "0"*64}
            data.dump(case/"snapshot.lock.json", {"helsinki": lock})
            with patch.dict(os.environ, {"URBAN_MCP_DATA": str(base/"workspace")}), patch.object(data, "CASE", case), patch.object(data, "urlopen", return_value=io.BytesIO(payload)):
                with self.assertRaisesRegex(ValueError, expected_error):
                    data.restore("helsinki")

    def test_snapshot_traversal_is_rejected(self):
        self.restore_fixture([("../outside", b"synthetic")], "Unsafe snapshot member")

    def test_snapshot_duplicate_members_are_rejected(self):
        self.restore_fixture([("duplicate", b"a"), ("duplicate", b"b")], "member/count/expansion")

    def test_snapshot_symlink_is_rejected(self):
        info = zipfile.ZipInfo("link")
        info.external_attr = 0o120777 << 16
        self.restore_fixture([(info, b"../outside")], "Unsafe snapshot member")

    def test_snapshot_hash_is_checked_before_extraction(self):
        self.restore_fixture([("anything", b"synthetic")], "size/hash mismatch", corrupt_hash=True)


if __name__ == "__main__":
    unittest.main()
