"""Manual counts, projection checks and immutable exports for synthetic municipal services."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from launcher.urban_mcp_launcher.projects import Projects

INVENTORY = "service_inventory"
NEAREST = "nearest_service"
COMMON = dict(dataset_id="places", category_field="tipo", category="biblioteca", service_id_field="clave",
              access_field="acceso")
COUNT = dict(COMMON, districts_id="zones", district_id_field="zona", population_field="habitantes")
DIST = dict(COMMON, origins_id="homes", origin_id_field="home", distance_crs="EPSG:32618",
            access_policy="all_registered")
SERVICES = """x,y,clave,tipo,acceso
-75.8,45,A,biblioteca,open
-75.7,45,B,biblioteca,
-75.1,45,C,biblioteca,closed
-75.5,45,D,biblioteca,open
-74.3,45,E,biblioteca,open
-75.8,45,F,biblioteca,open
-75.1,45,F,biblioteca,open
-74.2,45,G,clínica,open
-73.9,45,H,biblioteca,open
-75.8,45,,biblioteca,open
-75.8,45,I,,open
-75.8,44.5,J,biblioteca,open
"""


def box(west, east, south=44.5, north=45.5):
    return dict(type="Polygon", coordinates=[[[west, south], [east, south], [east, north],
                                               [west, north], [west, south]]])


AREA = dict(name="Synthetic survey", source_id="Synthetic area", crs="EPSG:4326", units="degree",
            geometry=box(-76, -74, 44, 46))


class ProjectServices(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(root)
        self.pid = self.db.create("Survey")["project_id"]
        self.path = root / self.pid
        self.stage = self.path / "inputs/staging"
        self.stage.mkdir()
        self.ok("select_project")
        self.ok("set_study_area", boundary=AREA)
        self.points("places", SERVICES)
        self.points("homes", "x,y,home\n-75.7,45,001\n-75.1,45,002\n-73,45,003\n")
        self.zones("zones", [("01", -76, -75.5, 4000), ("02", -75.5, -75, None), ("03", -75, -74.5, 0)])

    def ok(self, operation, **kwargs):
        result = self.db.call(operation, dict(project_id=self.pid, **kwargs))
        self.assertNotIn("isError", result)
        return result["structuredContent"]

    def blocked(self, operation, **args):
        result = self.db.call(operation, dict(project_id=self.pid, **args))
        self.assertTrue(result.get("isError"), result)
        self.assertNotIn(str(self.path), str(result))

    def points(self, key, text, crs="EPSG:4326"):
        filename = key + ".csv"
        (self.stage / filename).write_text(text, encoding="utf8")
        self.ok("import_dataset", dataset_id=key, filename=filename, source_id="Synthetic points",
                license="Example", coordinates=dict(x="x", y="y", crs=crs))

    def zones(self, key, rows):
        features = [dict(type="Feature", geometry=box(left, right), properties=dict(zona=name, habitantes=count))
                    for name, left, right, count in rows]
        filename = key + ".geojson"
        (self.stage / filename).write_bytes(json.dumps(dict(type="FeatureCollection", features=features)).encode())
        self.ok("import_dataset", dataset_id=key, filename=filename, source_id="Synthetic zones", license="Example")

    def test_manual_count_export_and_paging(self):
        args = dict(COUNT, export_csv=True)
        checked = self.db.call(
            "check_analysis_readiness", dict(project_id=self.pid, operation=INVENTORY, arguments=args))
        entry = checked["structuredContent"]["operations"][INVENTORY]
        self.assertTrue(entry["ready"])
        self.assertEqual(list((self.path / "outputs").iterdir()), [])
        result = self.ok(INVENTORY, **args)
        rows = result["rows"]
        self.assertEqual([(r["district_id"], r["registered"], r["population"], r["per_10000"]) for r in rows],
                         [("01", 2, 4000, 5), ("02", 1, None, None), ("03", 0, 0, None)])
        self.assertEqual(rows[0]["unknown_access"], 1)
        summary = result["report"]["summary"]
        self.assertEqual((summary["source_rows"], summary["category_rows"], summary["eligible_rows"]), (12, 10, 6))
        self.assertEqual(summary["service_status"], dict(assigned=3, ambiguous=1, boundary=1, unmatched=1,
                         duplicate_id=2, outside_study=1, missing_id=1, other_category=1, missing_category=1))
        self.assertEqual(summary["missing_population"], 1)
        self.assertEqual(summary["zero_population"], 1)
        page = self.ok(INVENTORY, **COUNT, offset=result["next_offset"])
        self.assertIsNone(page["next_offset"])
        audit = result["service_audit"] + page["service_audit"]
        self.assertEqual([r["service_id"] for r in audit if r["duplicate"]], ["F", "F"])
        export = result["report"]["export"]
        folder = self.path / export["directory"]
        for name, digest in export["sha256"].items():
            self.assertEqual(sha256((folder / name).read_bytes()).hexdigest(), digest)
        with (folder / "results.csv").open(encoding="utf8", newline="") as stream:
            data = list(csv.DictReader(stream))
        self.assertEqual([r["registered"] for r in data], ["2", "1", "0"])
        self.assertEqual(data[1]["per_10000"], "")
        self.assertEqual(data[0]["district_id"], "01")
        manifest = json.loads((folder / "manifest.json").read_bytes())
        self.assertEqual(manifest["summary"], summary)
        self.assertEqual(len(manifest["sources"]), 2)
        self.assertEqual(len((folder / "services.csv").read_text().splitlines()), 13)

    def test_optional_population_and_access(self):
        args = {k: v for k, v in COUNT.items() if k not in ("access_field", "population_field")}
        result = self.ok(INVENTORY, **args)
        self.assertTrue(all(r["population"] is None and r["per_10000"] is None for r in result["rows"]))
        self.assertEqual(result["report"]["summary"]["eligible_unknown_access"], 6)

    def test_nearest_exact_location_access_and_no_match(self):
        result = self.ok(NEAREST, **DIST)
        first, second, third = result["rows"]
        self.assertEqual((first["service_id"], first["distance_m"], first["access"]), ("B", 0, "unknown"))
        self.assertEqual(second["access"], "closed")
        self.assertEqual(third["status"], "outside_study")
        self.assertIsNone(third["distance_m"])
        view = self.ok(NEAREST, **dict(DIST, access_policy="open_only", export_csv=True))
        self.assertEqual(view["rows"][0]["service_id"], "A")
        self.assertAlmostEqual(view["rows"][0]["distance_m"], 7882, delta=5)
        self.assertEqual(view["rows"][0]["candidates"], 4)
        self.assertEqual(view["report"]["summary"]["origins_in_study"], 2)
        none = self.ok(NEAREST, **dict(DIST, category="clinic"))
        self.assertEqual(none["rows"][0]["status"], "no_candidate")
        self.assertIsNone(none["rows"][0]["distance_m"])

    def test_tie_is_not_broken_by_input_order(self):
        self.points("shared", "x,y,clave,tipo,acceso\n-75.7,45,A,1,open\n-75.7,45,B,1,open\n")
        result = self.ok(NEAREST, **dict(DIST, dataset_id="shared", category="1"))
        row = result["rows"][0]
        self.assertEqual((row["status"], row["tied_services"], row["distance_m"]), ("tie", 2, 0))
        self.assertIsNone(row["service_id"])

    def test_bad_mappings_scope_and_population(self):
        for case in (dict(districts_id="../"), dict(districts_id="places"), dict(category_field="missing"),
                     dict(population_field="absent"), dict(export_csv=1), dict(unexpected=True)):
            self.blocked(INVENTORY, **dict(COUNT, **case))
        for key, rows in (("suppressed", [("01", -76, -75, -1)]), ("outside", [("a", -77, -75, 2)]),
                          ("duplicates", [("a", -76, -75, 2), ("a", -75, -74, 3)])):
            self.zones(key, rows)
            self.blocked(INVENTORY, **dict(COUNT, districts_id=key))
        for code in ("EPSG:4326", "EPSG:32614", "EPSG:3857"):
            self.blocked(NEAREST, **dict(DIST, distance_crs=code))
        self.points("utm", "x,y,home\n500000,4980000,a\n", "EPSG:32618")
        self.blocked(NEAREST, **dict(DIST, origins_id="utm"))

    def test_secondary_layer_restrictions_and_storage_corruption(self):
        policy = self.path / "inputs/use-restrictions.json"
        for key, rule, name, args in (("zones", INVENTORY, INVENTORY, COUNT), ("homes", "transform_coordinates",
                                     NEAREST, DIST), ("places", "export_results", INVENTORY, COUNT)):
            policy.write_bytes(json.dumps(dict(schema_version=1, deny={key: [rule]})).encode())
            self.blocked(name, **args, export_csv=True)
            entry = self.db.call("check_analysis_readiness", dict(project_id=self.pid, operation=name,
                                 arguments=dict(args, export_csv=True)))["structuredContent"]["operations"][name]
            self.assertFalse(entry["ready"])
            self.assertIn("use_restriction", str(entry))
        policy.unlink()
        (self.path / "inputs/datasets/ds-zones/source.geojson").write_bytes(b"{}")
        self.blocked(INVENTORY, **COUNT)
        self.assertFalse(list((self.path / "outputs").iterdir()))

    def test_spreadsheet_formula_prevents_publication(self):
        self.zones("unsafe", [("=FORMULA()", -76, -75, 1)])
        self.blocked(INVENTORY, **dict(COUNT, districts_id="unsafe", export_csv=True))
        self.assertFalse(list((self.path / "outputs").iterdir()))

    def test_projected_study_exact_distance_and_missing_origins(self):
        area = dict(AREA, crs="EPSG:32618", units="m", geometry=box(500000, 501000, 4980000, 4981000))
        self.ok("set_study_area", boundary=area)
        self.points("utm", "x,y,home\n500000,4980000,a\n", "EPSG:32618")
        self.points("utm_sites", "x,y,clave,tipo,acceso\n500003,4980004,p,1,open\n", "EPSG:32618")
        query = dict(DIST, dataset_id="utm_sites", origins_id="utm", category="1")
        self.assertEqual(self.ok(NEAREST, **query)["rows"][0]["distance_m"], 5)
        query["origins_id"] = "absent"
        view = self.db.call("check_analysis_readiness", dict(project_id=self.pid, operation=NEAREST, arguments=query))
        entry = view["structuredContent"]["operations"][NEAREST]
        self.assertEqual(entry["blockers"][0]["code"], "missing_data")

    def test_long_unicode_identifiers_page_without_losing_rows(self):
        names = ["🏞" * 120 + str(i) for i in range(14)]
        self.points("parks", "x,y,clave,tipo,acceso\n" + "".join(
            f"-75.7,45,{key},park,open\n" for key in names))
        args = dict(COUNT, dataset_id="parks", category="park")
        page = self.ok(INVENTORY, **args)
        self.assertLessEqual(page["next_offset"], 10)
        rows = page["service_audit"]
        while page["next_offset"] is not None:
            page = self.ok(INVENTORY, **args, offset=page["next_offset"])
            rows.extend(page["service_audit"])
        self.assertEqual([r["service_id"] for r in rows], names)
