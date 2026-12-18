"""Catalog search and first-use contract checks without external services."""
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from tools.unified_mcp import Gateway, SCOPES, SERVICES, schema_index


def tool(name, **extra):
    return dict(name=name, inputSchema=dict(type="object"), **extra)


def module(*items):
    return dict(tools=list(items), resources=[], resourceTemplates=[], prompts=[],
                instructions="Module instructions", server={})


class DiscoveryTests(IsolatedAsyncioTestCase):
    def test_profile_metadata_is_complete(self):
        self.assertEqual(set(SCOPES), {*SERVICES, "starter", "projects", "gateway"})
        data = dict(bim=module(tool("bim_slab_inventory", annotations={"readOnlyHint": True})))
        gateway = Gateway.from_catalog(data, ("bim",))
        view = gateway.index({"query": "research"})["structuredContent"]
        self.assertEqual(view["operations"], [])
        self.assertEqual(view["unavailable_matches"]["registry"]["kind"], "research")
        self.assertNotIn("example", view["unavailable_matches"]["registry"])
        self.assertFalse(view["modules"])
        view = gateway.index({})["structuredContent"]
        self.assertEqual(view["module_info"]["bim"]["example"], {"name": "bim_slab_inventory", "arguments": {}})
        self.assertEqual(view["modules"], {"bim": {"tools": ["bim_slab_inventory"]}})
        self.assertEqual(view["tool_count"], 2)

    def test_namespaces_and_module_filter(self):
        data = {k: module(tool("vector_buffer")) for k in ("municipal", "vegetation")}
        for item in data.values():
            item["tools"][0]["inputSchema"].update(properties={"distance": {}, "resolution": {}}, required=["distance"])
        gateway = Gateway.from_catalog(data, tuple(data))
        result = gateway.index({"query": "GDAL BUFFER"})["structuredContent"]
        self.assertEqual([r["name"] for r in result["operations"]], ["vector_buffer", "vegetation_vector_buffer"])
        one = gateway.index({"query": "vector_buffer", "module": "vegetation"})["structuredContent"]
        row, = one["operations"]
        self.assertEqual(row["module"], "vegetation")
        self.assertEqual(row["backend_name"], "vector_buffer")
        self.assertEqual(row["input_units"]["distance"], "layer CRS units")
        self.assertEqual(row["input_units"]["resolution"], "segments per quadrant")
        self.assertEqual(row["required"], ["distance"])
        self.assertEqual(row["effect"], "may_write")
        self.assertEqual(one["modules"]["vegetation"]["instructions"], "Module instructions")
        self.assertEqual(one["tool_count"], 3)
        self.assertEqual(one["match_count"], 1)

    def test_search_contract_and_paging(self):
        tools = [tool(f"operation_{i}") for i in range(14)]
        tools.extend([tool("run_cleanup"), tool("harvest_swmm_data"), tool("swmm_status")])
        gateway = Gateway.from_catalog({"swmm": module(*tools)}, ("swmm",))
        for args in ({"offset": -1}, {"offset": True}, {"query": []}, {"query": "a" * 121},
                     {"module": "noise"}, {"module": None}, {"other": ""}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                gateway.index(args)
        rows, offset = [], 0
        while offset is not None:
            page = gateway.index({"query": "", "offset": offset})["structuredContent"]
            rows.extend(page["operations"])
            offset = page["next_offset"]
            if offset is not None:
                self.assertEqual(offset, len(rows))
                self.assertLess(offset, page["match_count"])
        self.assertEqual(len(rows), len(tools) + 1)
        self.assertEqual({r["name"]: r["schema_sha256"] for r in rows}, schema_index(gateway.public["tools"]))
        self.assertEqual([r["effect"] for r in rows[-3:]], ["may_delete", "network_and_write", "read"])
        self.assertIsNone(gateway.services["swmm"].proc)

    def test_strict_schema_identity(self):
        first = tool("alpha", outputSchema={"b": 1, "a": 2})
        other = tool("beta", annotations=dict(readOnlyHint=True))
        self.assertEqual(schema_index([first, other]), schema_index([
            other, tool("alpha", outputSchema={"a": 2, "b": 1}, description="New summary")]))
        for bad in ({}, [False], [first, first], [tool(" ")], [tool("alpha", annotations=[])],
                    [tool("alpha", outputSchema={"value": [float("nan")]})], [dict(name="alpha")]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                schema_index(bad)
        self.assertNotEqual(schema_index([dict(first, inputSchema={"enum": [1, 2]})]),
                            schema_index([dict(first, inputSchema={"enum": [2, 1]})]))

    async def test_drift_stops_dispatch_and_recovers(self):
        item = tool("check", annotations=dict(readOnlyHint=True))
        gateway = Gateway.from_catalog({"bim": module(item)}, ("bim",))
        backend = gateway.services["bim"]
        backend.start = AsyncMock()
        backend.stop = AsyncMock()
        backend.rpc = AsyncMock(return_value={"ok": True})
        for live in ([item, item], [], [dict(item, annotations=dict(readOnlyHint=1))],
                     [dict(item, outputSchema={})], [dict(item, inputSchema={})], [tool("renamed")]):
            backend.listing = AsyncMock(return_value=live)
            with self.subTest(live=live), self.assertRaisesRegex(RuntimeError, "refresh|Refresh"):
                await gateway.request("tools/call", {"name": "check"})
            backend.rpc.assert_not_awaited()
        backend.listing = AsyncMock(return_value=[dict(item, description="Edited copy")])
        self.assertEqual(await gateway.request("tools/call", {"name": "check"}), {"ok": True})
        backend.rpc.assert_awaited_once()
