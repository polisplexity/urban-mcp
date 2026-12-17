"""Routing tests require neither Docker nor operator data."""
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from tools.unified_mcp import FAMILIES, Gateway, RemoteError, SERVICES


class UnifiedTest(IsolatedAsyncioTestCase):
    def setUp(self):
        data = {k: {**{f: [] for f in FAMILIES.values()}, "instructions": "", "server": {}}
                for k in SERVICES}
        for k in ("municipal", "vegetation"):
            data[k]["tools"].append({"name": "raster_info", "inputSchema": {"type": "object"}})
            data[k]["prompts"].append({"name": "justify"})
            data[k]["resourceTemplates"].append({"uriTemplate": "catalog://workspace/all/{path}"})
        self.gateway = Gateway(data)
        self.gateway.forward = AsyncMock(return_value={"isError": False})

    async def test_dispatch(self):
        for prefix, key in (("", "municipal"), ("vegetation_", "vegetation")):
            args = {"uri": "example.tif"}
            await self.gateway.request("tools/call", {"name": prefix + "raster_info", "arguments": args})
            self.gateway.forward.assert_awaited_with(key, "tools/call", {"name": "raster_info", "arguments": args})
            await self.gateway.request("prompts/get", {"name": prefix + "justify"})
            self.gateway.forward.assert_awaited_with(key, "prompts/get", {"name": "justify", "arguments": {}})

    async def test_resource_alias(self):
        uri = "catalog://workspace/all/one/two"
        self.gateway.forward.return_value = {"contents": [{"uri": uri, "text": "ok"}]}
        result = await self.gateway.request("resources/read", {"uri": "vegetation-" + uri})
        self.gateway.forward.assert_awaited_once_with("vegetation", "resources/read", {"uri": uri})
        self.assertEqual(result["contents"][0]["uri"], "vegetation-" + uri)

    async def test_closed_routes(self):
        with self.assertRaises(KeyError):
            await self.gateway.request("tools/call", {"name": "shell"})
        with self.assertRaises(RemoteError):
            await self.gateway.request("tools/execute", {})
        with self.assertRaises(ValueError):
            await self.gateway.request("resources/read", {"uri": "file:///private"})
        self.gateway.forward.assert_not_awaited()
        result = await self.gateway.request("tools/call", {"name": "urban_catalog"})
        self.assertEqual(result["structuredContent"]["tool_count"], 3)
        self.assertEqual(await self.gateway.request("ping", {}), {})
