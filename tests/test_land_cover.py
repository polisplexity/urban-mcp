"""Compare project land cover against independent Rasterio masks and known cell areas."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from pyproj import Geod, Transformer
import rasterio
from rasterio.features import geometry_mask
from rasterio.transform import from_origin

from launcher.urban_mcp_launcher.projects import Projects

CLASSES = [dict(code=0, kind="tree", label="Trees", color="#008844"),
           dict(code=1, kind="water", label="Water", color="#3366cc"),
           dict(code=2, kind="other", label="Bare", color="#ffaa33")]
REQUEST = dict(dataset_id="grid", band=1, vintage="Synthetic 2020", classes=CLASSES)
UTM = "EPSG:32618"
GEO = "EPSG:4326"


def box(x, y, w, h):
    return dict(type="Polygon", coordinates=[[[x, y], [x+w, y], [x+w, y+h], [x, y+h], [x, y]]])


class LandCover(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(root)
        self.pid = self.db.create("Study")["project_id"]
        self.path = root / self.pid
        self.stage = self.path / "inputs/staging"
        self.stage.mkdir()
        self.ok("select_project")
        self.raster("grid", UTM, from_origin(500000, 4983000, 30, 20))
        self.study(box(500000, 4982940, 120, 60))

    def ok(self, name, **kwargs):
        result = self.db.call(name, dict(project_id=self.pid, **kwargs))
        self.assertNotIn("isError", result)
        return result["structuredContent"]

    def study(self, geometry, crs=UTM):
        self.ok("set_study_area", boundary=dict(name="Test", source_id="Fixture", crs=crs,
                                                units="m" if crs == UTM else "degree", geometry=geometry))

    def raster(self, key, crs, transform, semantics="categorical"):
        file = self.stage / (key + ".tif")
        with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
            with rasterio.open(file, "w", driver="GTiff", count=1, width=4, height=3, dtype="uint8",
                               crs=crs, transform=transform, nodata=255) as dst:
                dst.write(np.array([[0, 0, 1, 1], [255, 2, 2, 1], [1, 0, 2, 1]], dtype="uint8"), 1)
                dst.write_mask(np.array([[0, 1, 1, 1], [1, 1, 0, 1], [1, 1, 1, 1]], dtype=bool))
        self.ok("import_raster", dataset_id=key, filename=file.name, source_id="Test raster", license="Example",
                bands=[dict(role="classes", semantics=semantics)])

    def zones(self, rows):
        features = [dict(type="Feature", properties=dict(name=name), geometry=geometry) for name, geometry in rows]
        (self.stage / "zones.geojson").write_bytes(json.dumps(dict(type="FeatureCollection", features=features)).encode())
        self.ok("import_dataset", dataset_id="zones", filename="zones.geojson", source_id="Zones", license="Example")

    def check(self, args):
        return self.ok("check_analysis_readiness", operation="land_cover", arguments=args)["operations"]["land_cover"]

    def blocked(self, **changes):
        args = dict(REQUEST, **changes)
        entry = self.check(args)
        self.assertFalse(entry["ready"])
        result = self.db.call("land_cover", dict(args, project_id=self.pid))
        self.assertTrue(result.get("isError"), result)
        self.assertNotIn(str(self.path), str(result))
        self.assertFalse(list((self.path / "outputs").iterdir()))
        return {b["code"] for b in entry["blockers"]}

    def test_two_boundary_revisions_match_native_masks_and_areas(self):
        hole = box(500000, 4982940, 120, 60)
        hole["coordinates"].extend(box(500030, 4982960, 60, 20)["coordinates"])
        revisions = set()
        for geometry, expected in [(hole, [2, 5, 1]), (box(500030, 4982940, 60, 60), [2, 1, 2])]:
            self.study(geometry)
            result = self.ok("land_cover", **REQUEST)
            revisions.add(result["report"]["study_sha256"])
            total = result["total"]
            with rasterio.open(self.stage / "grid.tif") as src:
                inside = geometry_mask([geometry], (src.height, src.width), src.transform, invert=True)
                data = src.read(1)
                valid = inside & (src.read_masks(1) != 0) & (data != src.nodata)
                counts = np.bincount(data[valid]).tolist()
                self.assertEqual(counts, expected)
                self.assertEqual([x["pixels"] for x in total["classes"]], counts)
                self.assertEqual([x["area_m2"] for x in total["classes"]], [n * 600 for n in counts])
                self.assertEqual(total["valid_area_m2"], valid.sum() * abs(src.transform.determinant))
                self.assertEqual(total["missing_pixels"], (inside & ~valid).sum())
                self.assertEqual(total["classes"][0]["share_valid"], counts[0] / sum(counts))
                self.assertEqual(total["tree_share_nonwater"], counts[0] / (counts[0] + counts[2]))
        self.assertEqual(len(revisions), 2)

    def test_aligned_map_round_trip_and_hashes(self):
        self.study(box(500030, 4982940, 60, 60))
        args = dict(REQUEST, window=dict(col=1, row=1, width=3, height=2), export_map=True)
        self.assertTrue(self.check(args)["ready"])
        self.assertFalse(list((self.path / "outputs").iterdir()))
        result = self.ok("land_cover", **args)
        self.assertFalse(result["report"]["window_covers_study"])
        export = result["report"]["export"]
        root = self.path / export["directory"]
        manifest = (root / "manifest.json").read_bytes()
        self.assertEqual(sha256(manifest).hexdigest(), export["manifest_sha256"])
        self.assertEqual(json.loads(manifest)["total"], result["total"])
        file = root / "cover.tif"
        self.assertEqual(sha256(file.read_bytes()).hexdigest(), export["sha256"]["cover.tif"])
        with rasterio.open(file) as src:
            self.assertEqual(src.transform, from_origin(500030, 4982980, 30, 20))
            self.assertEqual(src.crs.to_epsg(), 32618)
            self.assertEqual(src.read(1).tolist(), [[4, 1, 0], [2, 4, 0]])
            self.assertEqual(src.colormap(1)[2][:3], (0, 136, 68))
            self.assertEqual(src.read_masks(1).tolist(), [[255, 255, 0]] * 2)

    def test_geographic_named_zones_water_missing_overlap_paging(self):
        self.raster("geo", GEO, from_origin(-75, 45, .1, .1))
        self.study(box(-75, 44.7, .4, .3), GEO)
        rows = [("Water", box(-74.7, 44.7, .1, .3)), ("Gap", box(-75, 44.8, .1, .2)),
                ("Outside", box(-74, 44, 1, 1))] + [(str(i), box(-75, 44.7, .4, .3)) for i in range(20)]
        self.zones(rows)
        args = dict(REQUEST, dataset_id="geo", zones_id="zones", zone_field="name")
        result = self.ok("land_cover", **args)
        water, gap, outside = result["rows"][:3]
        self.assertEqual(water["water_pixels"], 3)
        self.assertIsNone(water["tree_share_nonwater"])
        self.assertEqual(gap["missing_pixels"], 2)
        self.assertIsNone(gap["classes"][0]["share_valid"])
        self.assertEqual(outside["selected_pixels"], 0)
        self.assertEqual(result["total"]["valid_pixels"], 9)
        self.assertEqual(result["total"]["missing_pixels"], 3)
        geod = Geod(ellps="WGS84")
        expected = 0
        for i in range(3):
            y = 45 - i * .1
            expected += abs(geod.polygon_area_perimeter([-74.7, -74.6, -74.6, -74.7], [y, y, y-.1, y-.1])[0])
        self.assertAlmostEqual(water["valid_area_m2"], expected, places=3)
        page = self.ok("land_cover", **args, offset=result["next_offset"])
        self.assertIsNone(page["next_offset"])
        self.assertEqual([r["zone"] for r in result["rows"] + page["rows"]], [name for name, _ in rows])

    def test_vector_projection_and_use_restrictions(self):
        transform = Transformer.from_crs(UTM, GEO, always_xy=True)
        x, y = transform.transform(500000, 4982940)
        geometry = box(x, y, .002, .001)
        self.study(geometry, GEO)
        self.zones([("All", geometry)])
        args = dict(zones_id="zones", zone_field="name")
        result = self.ok("land_cover", **REQUEST, **args)
        self.assertEqual(result["rows"][0]["valid_pixels"], 9)
        self.assertTrue(result["report"]["coordinate_operation"])
        for key, action in [("zones", "land_cover"), ("grid", "crop_raster"), ("zones", "transform_coordinates"),
                            ("zones", "export_results"), ("grid", "export_results"), ("zones", "validate_dataset")]:
            policy = dict(schema_version=1, deny={key: [action]})
            (self.path / "inputs/use-restrictions.json").write_bytes(json.dumps(policy).encode())
            self.assertIn("use_restriction", self.blocked(**args, export_map=True,
                                                         window=dict(col=0, row=0, width=4, height=3)))

    def test_uncut_antimeridian_zone_and_web_mercator_blocked(self):
        self.raster("web", "EPSG:3857", from_origin(-8348962, 5621521, 30, 30))
        self.assertIn("unsupported_geography", self.blocked(dataset_id="web"))
        self.study(box(-75, 44, 1, 1), GEO)
        self.zones([("Unsplit", box(-179, 44, 358, 1))])
        self.assertIn("unsupported_geography", self.blocked(zones_id="zones", zone_field="name"))

    def test_bad_classes_windows_and_tampering(self):
        self.raster("continuous", UTM, from_origin(500000, 4983000, 30, 20), "continuous")
        self.blocked(dataset_id="continuous")
        self.blocked(classes=CLASSES[:2], window=dict(col=3, row=0, width=1, height=1))
        self.blocked(classes=CLASSES + CLASSES[:1])
        self.blocked(classes=[dict(c, color="#808080") for c in CLASSES])
        self.blocked(window=dict(col=2, row=0, width=3, height=2))
        self.blocked(zones_id="zones")
        self.study(box(501000, 4982940, 120, 60))
        self.assertIn("unsupported_geography", self.blocked())
        (self.path / "inputs/datasets/ds-grid/source.tif").write_bytes(b"modified")
        for name, args in [("check_analysis_readiness", dict(operation="land_cover", arguments=REQUEST)),
                           ("land_cover", REQUEST)]:
            result = self.db.call(name, dict(args, project_id=self.pid))
            self.assertTrue(result.get("isError"), result)
