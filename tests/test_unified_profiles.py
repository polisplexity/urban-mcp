"""Profile selection, strict discovery and stable routing without Docker."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from tools import unified_mcp as gateway


def record(name):
    return dict(instructions="", server={}, tools=[dict(name=name, inputSchema={})],
                prompts=[], resources=[], resourceTemplates=[])


class ProfileTest(IsolatedAsyncioTestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "gateway/catalog.json"
        self.enterContext(patch.object(gateway, "CATALOG", self.path))
        self.enterContext(redirect_stdout(StringIO()))

    def test_selection_is_closed_and_canonical(self):
        self.assertEqual(gateway.profile(None), gateway.SERVICES)
        self.assertEqual(gateway.profile(",".join(reversed(gateway.SERVICES))), gateway.SERVICES)
        self.assertEqual(gateway.profile(" bim, walking "), ("walking", "bim"))
        for value in ("", " ", "bim,", "bim, bim", "BIM", "../../bim", "unknown"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                gateway.profile(value)

    async def test_refresh_and_startup_are_strict_and_isolated(self):
        modules = ("bim",)
        discovered = []

        async def discover(service):
            discovered.append(service.key)
            if service.key == "registry":
                raise FileNotFoundError
            return record(service.key)

        with patch.object(gateway.Service, "discover", discover):
            await gateway.refresh(modules)
            self.assertEqual(discovered, ["bim"])
            path = gateway.catalog_path(modules)
            saved = path.read_bytes()
            self.assertFalse(self.path.exists())
            with self.assertRaises(RuntimeError):
                gateway.load_gateway(gateway.SERVICES)
            with self.assertRaisesRegex(RuntimeError, "registry"):
                await gateway.refresh()
            self.assertEqual(path.read_bytes(), saved)
            self.assertFalse(self.path.exists())
            self.path.write_bytes(saved)
            with self.assertRaises(RuntimeError):
                gateway.load_gateway(gateway.SERVICES)
        single = gateway.load_gateway(modules)
        self.assertEqual(list(single.services), ["bim"])
        index = single.public["tools"][0]["inputSchema"]
        self.assertEqual(index["properties"]["module"]["enum"], ["bim"])
        self.assertEqual(list(single.index({})["structuredContent"]["modules"]), ["bim"])
        with self.assertRaises(ValueError):
            single.index({"module": "registry"})
        with self.assertRaises(KeyError):
            await single.request("tools/call", {"name": "catalog_search"})

    async def test_failed_refresh_preserves_working_profiles(self):
        modules = ("bim",)
        with patch.object(gateway.Service, "discover", return_value=record("sample")):
            await gateway.refresh(modules)
        path = gateway.catalog_path(modules)
        saved = path.read_bytes()
        full = {key: record(key) for key in gateway.SERVICES}
        self.path.write_bytes(gateway.encode(full))
        with patch.object(gateway.Service, "discover", side_effect=FileNotFoundError):
            for selection in (gateway.SERVICES, modules):
                with self.assertRaises(RuntimeError):
                    await gateway.refresh(selection)
        for bad in (dict(record("bim"), tools=[]), record("urban_catalog"),
                    dict(record("bim"), prompts=[{"name": ""}])):
            with patch.object(gateway.Service, "discover", return_value=bad):
                with self.assertRaises(ValueError):
                    await gateway.refresh(modules)
        self.assertEqual(path.read_bytes(), saved)
        self.assertEqual(json.loads(self.path.read_bytes()), full)
        with patch.object(gateway.Service, "discover", return_value=record("recovered")):
            await gateway.refresh(modules)
        self.assertIn("recovered", gateway.load_gateway(modules).routes["tools"])

    async def test_vegetation_aliases_are_independent_of_inventory(self):
        data = {key: record(key) for key in gateway.SERVICES}
        for key in ("municipal", "vegetation"):
            data[key] = record("raster_info")
            data[key]["prompts"] = [{"name": "justify_query_extent"}]
            data[key]["resourceTemplates"] = [{"uriTemplate": "catalog://workspace/all/{path}"}]
        veg = data["vegetation"]
        veg["tools"].append({"name": "vegetation_status", "inputSchema": {}})
        veg["resources"] = [{"uri": "vegetation://case"}]
        full = gateway.Gateway(data)
        single = gateway.Gateway({"vegetation": veg}, ("vegetation",))
        for family, table in full.routes.items():
            self.assertEqual(single.routes[family], {k: v for k, v in table.items() if v[0] == "vegetation"})
        self.assertIn("vegetation_raster_info", single.routes["tools"])
        self.assertIn("vegetation_status", single.routes["tools"])
        self.assertIn("vegetation_justify_query_extent", single.routes["prompts"])
        self.assertIn("vegetation://case", single.routes["resources"])
        raw = "catalog://workspace/all/a/b"
        single.forward = AsyncMock(return_value={"contents": [{"uri": raw}]})
        result = await single.request("resources/read", {"uri": "vegetation-" + raw})
        single.forward.assert_awaited_once_with("vegetation", "resources/read", {"uri": raw})
        self.assertEqual(result["contents"][0]["uri"], "vegetation-" + raw)
        with self.assertRaises(ValueError):
            single.resource(raw)
