"""Project-bound discovery with synthetic areas, no network or ingestion."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from launcher.urban_mcp_launcher.projects import Projects

NAME = "discover_data_sources"
AREA = dict(name="León", source_id="Synthetic triangle only", crs="EPSG:4326", units="degree",
            geometry=dict(type="Polygon", coordinates=[[[-101.7, 21.1], [-101.6, 21.1],
                                                        [-101.7, 21.2], [-101.7, 21.1]]]))
SOURCE = dict(source_id="local-parks", provider="Synthetic town", title="Espaces verts")


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(self.root)
        self.pid = self.db.create("Test")["project_id"]
        self.area = self.root / self.pid / "prepared/study-areas/00000001/area.json"
        self.file = self.root / self.pid / "inputs/sources.json"
        self.success("select_project")

    def success(self, name, **kwargs):
        result = self.db.call(name, dict(project_id=self.pid, **kwargs))
        self.assertNotIn("isError", result)
        return result["structuredContent"]

    def discover(self, country="MX"):
        return self.success(NAME, country_code=country)

    def save(self, **kwargs):
        record = self.success("set_study_area", boundary=dict(AREA, **kwargs))["study_area"]
        self.manifest = dict(schema_version=1, country_code="MX", record_sha256=record["record_sha256"],
                             sources=[SOURCE])
        return record

    def write(self, **kwargs):
        self.file.write_text(json.dumps(dict(self.manifest, **kwargs)), encoding="utf8")

    def reject(self, **overrides):
        result = self.db.call(NAME, dict({"country_code": "MX", "project_id": self.pid}, **overrides))
        self.assertTrue(result.get("isError"), result)
        self.assertNotIn("private-example", str(result))
        self.assertNotIn(str(self.root), str(result))

    def snapshot(self):
        return {p: p.read_bytes() if p.is_file() else None for p in self.root.rglob("*")}

    def test_leon_is_an_offline_lead_not_an_admission(self):
        record = self.save(municipal_code="11020")
        before = self.snapshot()
        with patch("socket.socket", side_effect=AssertionError("Network access")):
            result = self.discover()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(result["record_sha256"], record["record_sha256"])
        self.assertEqual(result["mx_selector"], dict(state="11", municipality="020"))
        rows = {row["source_id"]: row for row in result["candidates"]}
        self.assertEqual(set(rows), {"inegi-boundaries", "inegi-census", "inegi-denue", "sic-libraries",
                                     "osm", "landcover"})
        for row in rows.values():
            for key in ("coverage", "access", "use_restrictions", "required_fields", "catalog_url"):
                self.assertTrue(row[key])
            self.assertIsNone(row["size_bytes"])
            self.assertIn("size_bytes", row["missing_fields"])
            self.assertFalse(row["admitted"] or row["downloaded"] or row["coverage_verified"])
        self.assertEqual(rows["landcover"]["vintage"], "2021 v200")
        self.assertEqual(rows["osm"]["license"], "ODbL-1.0")
        self.assertIn("license", rows["sic-libraries"]["missing_fields"])
        self.assertIn("token", rows["inegi-denue"]["access"])

    def test_other_country_does_not_inherit_mexico_by_code(self):
        self.save(municipal_code="11020")
        view = self.discover("CA")
        self.assertEqual({r["source_id"] for r in view["candidates"]}, {"osm", "landcover"})
        self.assertIn("no_builtin_national_catalog", view["gaps"])
        self.assertIn("no_supplied_sources", view["gaps"])
        self.assertIsNone(view["mx_selector"])
        parks = dict(SOURCE, size_bytes=271, required_fields=["park ID", "polygon"], coverage="District 1")
        self.write(country_code="CA", sources=[parks])
        view = self.discover("CA")
        row = view["candidates"][-1]
        self.assertEqual(row["origin"], "operator")
        self.assertEqual(row["size_bytes"], 271)
        self.assertFalse(row["admitted"])
        self.assertEqual(set(row["missing_fields"]), {"vintage", "license", "access", "use_restrictions"})
        self.assertEqual(view["gaps"], ["no_builtin_national_catalog"])

    def test_no_guessing_from_name_or_malformed_code(self):
        self.save()
        self.assertIn("missing_municipal_code", self.discover()["gaps"])
        self.save(municipal_code="1020")
        self.assertIsNone(self.discover()["mx_selector"])
        self.assertIn("missing_or_invalid_mx_municipal_code", self.discover()["gaps"])
        self.save(municipal_code="01001")
        self.assertEqual(self.discover()["mx_selector"], dict(state="01", municipality="001"))

    def test_requires_selected_current_project_and_explicit_country(self):
        self.reject()
        self.save()
        for country in (None, True, "mx", "MX ", "11020", ["MX"]):
            self.reject(country_code=country)
        self.assertTrue(self.db.call(NAME, dict(project_id=self.pid))["isError"])
        self.reject(download=True)
        self.reject(project_id=self.db.create("Other")["project_id"])
        record = json.loads(self.area.read_bytes())
        record["boundary"]["municipal_code"] = "99999"
        self.area.write_bytes(json.dumps(record).encode())
        self.reject()

    def test_manifest_must_bind_to_country_and_revision(self):
        self.save()
        self.write()
        self.reject(country_code="CA")
        self.save()
        self.reject()
        self.write()
        self.assertEqual(self.discover()["candidates"][-1]["source_id"], "local-parks")

    def test_invalid_metadata_cannot_override_candidates_or_supply_commands(self):
        self.save()
        for changes in (dict(source_id="osm"), dict(size_bytes=True), dict(size_bytes=-1),
                        dict(required_fields=[]), dict(required_fields=["a"] * 13), dict(license="a" * 121),
                        dict(url="private-example"), dict(admitted=True), dict(access="one\ntwo")):
            self.write(sources=[dict(SOURCE, **changes)])
            self.reject()
        for changes in (dict(schema_version=True), dict(sources=[SOURCE] * 2), dict(sources=[None]),
                        dict(sources=[dict(SOURCE, source_id=f"local-{n}") for n in range(6)])):
            self.write(**changes)
            self.reject()

    def test_manifest_is_bounded_and_unlinked(self):
        self.save()
        for data in (b'{"key":1,"key":"private-example"}', b'\xff', b'[' * 9000):
            self.file.write_bytes(data)
            self.reject()
        self.write()
        (self.file.parent / "alias").hardlink_to(self.file)
        self.reject()

    def test_bound_escaped_mcp_size(self):
        self.save()
        row = dict(SOURCE, required_fields=["界" * 96] * 12)
        self.file.write_text(json.dumps(dict(self.manifest, sources=[row, dict(row, source_id="local-2")]),
                                        ensure_ascii=False), encoding="utf8")
        self.assertLess(self.file.stat().st_size, 8192)
        self.reject()
