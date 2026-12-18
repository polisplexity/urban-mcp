"""Reject incomplete or divergent compatibility evidence."""
import json
from pathlib import Path
import tempfile
import unittest

from tools.check_mcp_clients import FAMILIES, canonical, compare, discover, exchanges


class CompatibilityEvidence(unittest.TestCase):
    def setUp(self):
        self.trace = Path(self.enterContext(tempfile.TemporaryDirectory())) / "session.jsonl"

    def parse(self, data):
        self.trace.write_bytes(data)
        return exchanges(self.trace)

    def test_sequential_wire_requires_complete_exchanges(self):
        start = [dict(jsonrpc="2.0", id=1, method="initialize"), dict(jsonrpc="2.0", id=1, result={}),
                 dict(jsonrpc="2.0", method="notifications/initialized")]
        tail = [dict(jsonrpc="2.0", id=2, method="ping"), dict(jsonrpc="2.0", id=2, result={})]

        def wire(messages):
            return b"".join(canonical(m) + b"\n" for m in messages)

        full = wire(start + tail)
        self.assertEqual(len(self.parse(full)), 2)
        for bad in (full[:-1], wire(start + tail[:1]), wire(start[:2] + tail), full + wire(tail),
                    wire(start + [tail[0], dict(tail[1], id="2")]),
                    wire(start + [tail[0], dict(tail[1], error={})])):
            with self.subTest(data=bad), self.assertRaises(ValueError):
                self.parse(bad)

    def restart(self, version, pid):
        hello = dict(protocolVersion=version, capabilities={}, serverInfo={}, instructions="")
        pairs = [(dict(method="initialize", params=dict(protocolVersion=version)), dict(result=hello))]
        project = dict(name="Río", project_id=pid, created_utc="2026-01-01T00:00:00Z")
        for name, value in (("list_projects", dict(projects=[project])), ("select_project", dict(project=project)),
                            ("starter_load_summary", dict(peak=8, series=[1, 2, 3]))):
            request = dict(method="tools/call", params=dict(name=name))
            result = dict(content=[dict(type="text", text=json.dumps(value))], structuredContent=value)
            pairs.append((request, dict(result=result)))
        return pairs

    def test_full_reply_differences_survive_matching_summary(self):
        first = self.restart("2025-11-25", "a")
        second = self.restart("2025-06-18", "b")
        self.assertEqual(compare(first, second, "restart")["identical_payloads"], 1)
        with self.assertRaisesRegex(ValueError, "Truncated"):
            compare(first[:-1], second[:-1], "restart")
        second[-1][1]["result"]["structuredContent"]["series"].pop()
        with self.assertRaisesRegex(ValueError, "Different complete reply"):
            compare(first, second, "restart")

    def test_mismatched_protocol_or_project_text_fails(self):
        first = self.restart("2025-11-25", "a")
        with self.assertRaisesRegex(ValueError, "protocol"):
            compare(first, first, "restart")
        second = self.restart("2025-06-18", "b")
        second[1][1]["result"]["content"][0]["text"] = "{}"
        with self.assertRaisesRegex(ValueError, "project data"):
            compare(first, second, "restart")


class DiscoveryValidation(unittest.IsolatedAsyncioTestCase):
    async def test_rejects_repeated_cursor_skipped_page_and_duplicate_names(self):
        for defect in ("cursor", "gap", "duplicate"):
            async def rpc(method, **params):
                if method in FAMILIES:
                    key, field = FAMILIES[method]
                    if defect == "cursor":
                        return {key: [], "nextCursor": "stuck"}
                    return {key: [{field: "first"}, {field: "second"}]}
                if method in ("resources/subscribe", "ping"):
                    return {}
                page = dict(match_count=2, tool_count=2, next_offset=2 if defect == "gap" else None,
                            operations=[dict(name="first")] * (1 if defect == "gap" else 2))
                return dict(content=[dict(text=json.dumps(page))], structuredContent=page)

            with self.subTest(defect=defect), self.assertRaises(ValueError):
                await discover(rpc)
