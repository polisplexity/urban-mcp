"""Test the project prompt through the same gateway used by stdio."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from launcher.urban_mcp_launcher.projects import Projects
from tools.check_launcher import check_gis_workflow
from tools.unified_mcp import Gateway, client_request


class ProjectWorkflow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(self.root)
        self.gateway = Gateway({}, (), self.db)
        self.addAsyncCleanup(self.gateway.close)

    async def rpc(self, method, **params):
        return await self.gateway.request(method, params)

    async def guide(self, **params):
        args = dict({"goal": "inventory", "language": "es"}, **params)
        reply = await self.rpc("prompts/get", name="project_gis_export", arguments=args)
        message, = reply["messages"]
        self.assertEqual(message["role"], "user")
        return message["content"]["text"]

    async def test_qualified_examples_match_reopened_files(self):
        await check_gis_workflow(self.rpc, self.root)
        pid = self.db.selected
        for lang, phrases in [("es", ("no acreditan acceso público", "tasas nulas", "Nunca sustituyas")),
                              ("en", ("do not establish public access", "null rates", "Never substitute"))]:
            args = dict(project_id=pid, language=lang, study_revision="1")
            plan = await self.guide(**args, goal="layer")
            for phrase in phrases:
                self.assertIn(phrase, plan)
            self.assertNotIn("service_inventory", plan)
            self.assertIn("export_results", plan)
            self.assertNotIn("Synthetic districts", plan)
            self.assertNotIn("export_results", await self.guide(project_id=pid, language=lang, study_revision="2"))
        rules = self.root / pid / "inputs/use-restrictions.json"
        rules.write_text(json.dumps(dict(schema_version=1, deny={"zones": ["export_results"]})), encoding="utf8")
        restricted = await self.guide(project_id=pid, study_revision="1", language="en")
        self.assertIn("restrictions", restricted)
        self.assertNotIn("export_csv", restricted)
        self.assertEqual(len(list((self.root / pid / "outputs").iterdir())), 2)

    async def test_no_project_or_geo_no_routes(self):
        with patch("launcher.urban_mcp_launcher.readiness.available_tools", return_value=[]):
            for db in (None, self.db):
                gateway = Gateway({}, (), db)
                self.assertFalse(gateway.public["resources"])
                self.assertFalse(gateway.public["prompts"])
                await gateway.close()

    async def test_selection_boundary_and_policy_stop_before_export(self):
        first = self.db.create("Private label")["project_id"]
        other = self.db.create("Second project")["project_id"]
        self.db.call("select_project", dict(project_id=first))
        with patch.object(self.db, "selected_directory", side_effect=AssertionError):
            for params in ({}, dict(project_id=other)):
                self.assertIn("select_project", await self.guide(**params))
        self.assertEqual(self.db.selected, first)
        self.assertIn("jurisdicción", await self.guide(project_id=first))
        boundary = dict(name="Private boundary", source_id="Hidden", crs="EPSG:4326", units="degree",
                        geometry=dict(type="Polygon", coordinates=[[[0, 0], [1, 0], [1, 1], [0, 0]]]))
        self.db.call("set_study_area", dict(project_id=first, boundary=boundary))
        unconfirmed = await self.guide(project_id=first)
        self.assertIn("study_revision", unconfirmed)
        self.assertNotIn("Hidden", unconfirmed)
        args = dict(project_id=first, study_revision="1")
        self.assertIn("polígonos", await self.guide(**args))
        self.assertIn("vector", await self.guide(**args, goal="layer"))
        rules = self.root / first / "inputs/use-restrictions.json"
        rules.write_text(json.dumps(dict(schema_version=1, deny={"*": ["service_inventory"]})), encoding="utf8")
        blocked = await self.guide(**args)
        self.assertIn("restricciones", blocked)
        self.assertNotIn("export_csv", blocked)
        self.assertFalse(list((self.root / first / "outputs").iterdir()))

    async def test_invalid_requests_cannot_inject_text_or_dispatch_tools(self):
        args = dict(goal="layer", language="en")
        for update in (dict(language="fr"), dict(goal="demo"), dict(study_revision="1"), dict(language=[]),
                       dict(project_id="private input"), dict(project_id="a" * 32, study_revision=1),
                       dict(filename="private input")):
            reply = await client_request(self.gateway, "prompts/get",
                                         dict(name="project_gis_export", arguments={**args, **update}))
            self.assertEqual(reply["error"]["code"], -32602)
            self.assertNotIn("private input", str(reply))
        for method, params in (("prompts/get", dict(name="create_project", arguments=dict(name="test"))),
                               ("tools/call", dict(name="project_gis_export", arguments=args)),
                               ("resources/read", dict(uri="urban://projects/gis-export/en?path=private"))):
            self.assertIn("error", await client_request(self.gateway, method, params))
        self.assertFalse(list(self.root.iterdir()))
