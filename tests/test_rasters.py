"""Synthetic, self-contained project rasters. No external datasets or geospatial services."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import rasterio
from rasterio.transform import from_origin

from launcher.urban_mcp_launcher import rasters
from launcher.urban_mcp_launcher.projects import Projects

CODES = np.array([[0, 1, 2, 3], [255, 1, 0, 2], [1, 5, 0, 4]], dtype="uint8")
MASK = np.array([[0, 1, 1, 1], [1, 1, 1, 0], [1, 1, 1, 1]], dtype=bool)
GRID = from_origin(500000, 2000000, 30, 30)
COVER = dict(role="cover", semantics="categorical")
HEIGHT = dict(role="height_m", semantics="continuous")


class RasterTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(self.root)
        pid = self.db.create("Synthetic grid")["project_id"]
        self.project = dict(project_id=pid)
        self.args = dict(self.project, dataset_id="land")
        self.path = self.root / pid
        self.file = self.path / "inputs/staging/grid.tif"
        self.file.parent.mkdir()
        self.source = self.path / "inputs/datasets/ds-land/source.tif"
        self.outputs = self.path / "prepared/rasters"
        self.db.call("select_project", self.project)

    def write(self, values=CODES, mask=MASK, nodata=255, crs="EPSG:32614", transform=GRID):
        data = values[np.newaxis] if values.ndim == 2 else values
        count, height, width = data.shape
        with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
            with rasterio.open(self.file, "w", driver="GTiff", width=width, height=height, count=count,
                               dtype=data.dtype, transform=transform, crs=crs, nodata=nodata) as dst:
                dst.write(data)
                if mask is not None:
                    dst.write_mask(mask)

    def ingest(self, **options):
        args = dict(self.args, filename="grid.tif", source_id="Synthetic v1", license="Example", bands=[COVER])
        return self.db.call("import_raster", {**args, **options})

    def crop(self, **options):
        args = dict(self.args, col=1, row=1, width=3, height=2, band=1, method="none")
        return self.db.call("crop_raster", {**args, **options})

    def rejected(self, result):
        self.assertTrue(result.get("isError"), result)
        self.assertNotIn("structuredContent", result)
        self.assertNotIn(str(self.root), str(result))

    def test_import_and_reopen_with_nodata_and_internal_mask(self):
        self.write()
        report = self.ingest()["structuredContent"]["layer"]
        self.assertEqual(report["pixel_count"], 12)
        self.assertEqual(report["resolution"], [30, 30])
        self.assertEqual(report["resolution_unit"], "metre")
        self.assertEqual(report["crs"], "EPSG:32614")
        self.assertEqual(report["bounds"], [500000, 1999910, 500120, 2000000])
        self.assertEqual(report["sha256"], sha256(self.file.read_bytes()).hexdigest())
        band = report["bands"][0]
        self.assertEqual((band["masked_pixels"], band["nodata_or_nonfinite_pixels"]), (2, 1))
        self.assertEqual((band["missing_pixels"], band["valid_pixels"], band["valid_zero_pixels"]), (3, 9, 2))
        self.assertEqual(band["class_counts"], {"0": 2, "1": 3, "2": 1, "3": 1, "4": 1, "5": 1})
        self.file.unlink()
        self.db = Projects(self.root)
        self.rejected(self.crop())
        self.db.call("select_project", self.project)
        listing = self.db.call("list_project_layers", self.project)["structuredContent"]
        self.assertEqual(listing["layers"], [report])
        boundary = dict(name="Synthetic", source_id="Test", crs="EPSG:32614", units="m",
                        geometry=dict(type="Polygon", coordinates=[[[500000, 2000000], [501000, 2000000],
                                                                   [500000, 1999000], [500000, 2000000]]]))
        self.db.call("set_study_area", dict(self.project, boundary=boundary))["structuredContent"]
        result = self.db.call("validate_dataset", dict(self.args, axis_order="xy", x_unit="m", y_unit="m"))
        validation = result["structuredContent"]["validation"]
        self.assertFalse(validation["planar_measurements_allowed"])
        self.assertIn("vector", validation["blockers"][0])

    def test_aligned_crop_exact_ids_mask_affine_and_receipt(self):
        self.write()
        self.ingest()
        original = self.source.read_bytes()
        receipt = self.crop()["structuredContent"]["receipt"]
        result = receipt["result"]
        band = result["bands"][0]
        self.assertEqual((result["pixel_count"], band["valid_pixels"], band["missing_pixels"]), (6, 5, 1))
        self.assertEqual(band["class_counts"], {"0": 2, "1": 1, "4": 1, "5": 1})
        path = self.path / receipt["output"]
        self.assertEqual(sha256(path.read_bytes()).hexdigest(), receipt["output_sha256"])
        self.assertEqual(sha256(original).hexdigest(), receipt["source_sha256"])
        self.assertEqual(json.loads((path.parent / "receipt.json").read_bytes()), receipt)
        with rasterio.open(path) as output:
            self.assertEqual(output.transform, from_origin(500030, 1999970, 30, 30))
            self.assertEqual(output.nodata, 255)
            np.testing.assert_array_equal(output.read(1), CODES[1:, 1:])
            np.testing.assert_array_equal(output.read_masks(1) != 0, MASK[1:, 1:])
        self.assertEqual(self.source.read_bytes(), original)
        self.assertNotEqual(receipt["output"], self.crop()["structuredContent"]["receipt"]["output"])

    def test_resize_categorical_nearest_preserves_codes_and_mask(self):
        self.write()
        self.ingest()
        self.rejected(self.crop(method="bilinear", out_width=6, out_height=4))
        self.assertFalse(self.outputs.exists())
        receipt = self.crop(method="nearest", out_width=6, out_height=4)["structuredContent"]["receipt"]
        band = receipt["result"]["bands"][0]
        self.assertEqual((band["valid_pixels"], band["missing_pixels"], band["valid_zero_pixels"]), (20, 4, 8))
        self.assertEqual(band["class_counts"], {"0": 8, "1": 4, "4": 4, "5": 4})
        self.assertEqual(receipt["result"]["resolution"], [15, 15])
        with rasterio.open(self.path / receipt["output"]) as dst:
            self.assertEqual(dst.dtypes, ("uint8",))
            enlarged = MASK[1:, 1:].repeat(2, axis=0).repeat(2, axis=1)
            np.testing.assert_array_equal(dst.read_masks(1) != 0, enlarged)

    def test_continuous_bilinear_respects_band_role_and_missing_cells(self):
        self.write(np.stack([CODES, CODES * 2]), nodata=None)
        self.ingest(bands=[COVER, HEIGHT])["structuredContent"]
        self.rejected(self.crop(method="bilinear", band=1, out_width=6, out_height=4))
        receipt = self.crop(method="bilinear", band=2, out_width=6, out_height=4)["structuredContent"]["receipt"]
        band = receipt["result"]["bands"][0]
        self.assertEqual((band["role"], band["dtype"], band["nodata"]), ("height_m", "float64", "nan"))
        self.assertNotIn("class_counts", band)
        with rasterio.open(self.path / receipt["output"]) as dst:
            values = dst.read(1, masked=True)
            self.assertTrue(values.mask[0, -1])
            self.assertAlmostEqual(values[0, 1], 1.5)
            self.assertLessEqual(values.max(), 10)

    def test_mask_overlap_counted_once_and_declared_zero_is_missing(self):
        self.write(mask=None, nodata=0)
        band = self.ingest()["structuredContent"]["layer"]["bands"][0]
        self.assertEqual((band["masked_pixels"], band["nodata_or_nonfinite_pixels"]), (3, 3))
        self.assertEqual((band["missing_pixels"], band["valid_zero_pixels"]), (3, 0))
        self.assertNotIn("0", band["class_counts"])
        self.assertEqual(band["class_counts"]["255"], 1)

    def test_floating_nodata_and_nonfinite_never_form_classes(self):
        self.write(np.array([[0, 1], [np.nan, np.inf]], dtype="float32"), None, np.nan)
        self.rejected(self.ingest())
        layer = self.ingest(bands=[HEIGHT])["structuredContent"]["layer"]
        band = layer["bands"][0]
        self.assertEqual((band["valid_pixels"], band["valid_zero_pixels"], band["missing_pixels"]), (2, 1, 2))
        json.dumps(layer, allow_nan=False)

    def test_invalid_windows_and_implicit_resampling(self):
        self.write()
        self.ingest()
        for options in (dict(width=0), dict(col=-1), dict(row=2), dict(height=1.2), dict(width=True),
                        dict(band=2), dict(method="nearest"), dict(out_width=1), dict(method="cubic"),
                        dict(method="nearest", out_width=8192, out_height=8192), dict(filename="other.tif")):
            self.rejected(self.crop(**options))
        self.rejected(self.db.call("crop_raster", dict(self.args, col=0, row=0, width=1, height=1, band=1)))
        self.assertFalse(self.outputs.exists())

    def test_invalid_declarations_sidecars_and_storage(self):
        self.write()
        for options in (dict(bands=[]), dict(bands=[COVER, HEIGHT]), dict(bands=[dict(COVER, role="")]),
                        dict(bands=[dict(COVER, semantics="auto")]), dict(filename="../grid.tif"),
                        dict(license=""), dict(filename="NUL.tif"), dict(source_id=None)):
            self.rejected(self.ingest(**options))
        sidecar = self.file.with_suffix(".tif.msk")
        sidecar.write_bytes(b"external")
        self.rejected(self.ingest())
        sidecar.unlink()
        self.ingest()["structuredContent"]
        self.rejected(self.ingest())
        self.rejected(self.crop(dataset_id="../land"))
        self.source.write_bytes(b"changed")
        self.rejected(self.crop())
        self.assertFalse(self.outputs.exists())

    def test_missing_crs_rotated_fake_and_oversized_rasters(self):
        self.write(crs=None)
        self.rejected(self.ingest())
        self.write(transform=GRID * GRID.rotation(15))
        self.rejected(self.ingest())
        self.write()
        with patch.object(rasters, "SAMPLES", 11):
            self.rejected(self.ingest())
        self.file.write_bytes(b"invalid raster")
        self.rejected(self.ingest())
        self.assertEqual(list((self.path / "inputs/datasets").iterdir()), [])

    def test_all_missing_and_large_integer_ids(self):
        classes = np.array([[0, 4294967295], [255, 255]], dtype="uint32")
        self.write(classes, mask=None)
        self.ingest()["structuredContent"]
        empty = self.crop(col=0, row=1, width=2, height=1)["structuredContent"]["receipt"]
        band = empty["result"]["bands"][0]
        self.assertEqual((band["valid_pixels"], band["missing_pixels"], band["class_counts"]), (0, 2, {}))
        result = self.crop(col=0, row=0, width=2, height=2, method="nearest", out_width=4, out_height=4)
        band = result["structuredContent"]["receipt"]["result"]["bands"][0]
        self.assertEqual(band["class_counts"], {"0": 4, "4294967295": 4})
        self.assertEqual(band["missing_pixels"], 8)

    def test_optional_dependency_and_vector_isolation(self):
        with patch.object(rasters, "available", return_value=False):
            names = {tool["name"] for tool in self.db.catalog()["tools"]}
            self.assertFalse(names & {"import_raster", "crop_raster"})
            self.assertIn("import_dataset", names)
            self.rejected(self.ingest())
        self.file.with_suffix(".csv").write_bytes(b"x,y\n1,2\n")
        args = dict(self.args, filename="grid.csv", source_id="Fixture", license="Example",
                    coordinates=dict(x="x", y="y", crs="EPSG:4326"))
        self.db.call("import_dataset", args)["structuredContent"]
        self.rejected(self.crop())
