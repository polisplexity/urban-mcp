"""Exercise JSON-RPC recovery without Docker, network access or private inputs."""
import asyncio
import json
from queue import Queue
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from tools import unified_mcp as gateway

PRIVATE = r"C:\private\model.inp /home/owner/data?token=synthetic-private"
PARAMS = dict(name="store", arguments={})


class RecoveryTests(IsolatedAsyncioTestCase):
    def setUp(self):
        tool = dict(name="store", inputSchema={}, annotations={"readOnlyHint": False})
        data = dict(tools=[tool], instructions="", server={}, resources=[], prompts=[], resourceTemplates=[])
        self.server = gateway.Gateway.from_catalog({"walking": data}, ("walking",))
        self.worker = self.server.services["walking"]
        self.worker.start = AsyncMock()
        self.worker.listing = AsyncMock(return_value=[tool])
        self.worker.stop = AsyncMock()
        self.worker.rpc = AsyncMock()

    def check_safe(self, reply, code):
        data = gateway.encode(reply)
        self.assertLess(len(data), 1024)
        for token in (b"private", b"model.inp", b"owner", b"token="):
            self.assertNotIn(token, data)
        if "error" in reply:
            info = reply["error"]["data"]
        else:
            result = reply["result"]
            self.assertTrue(result["isError"])
            self.assertNotIn("structuredContent", result)
            info = result["_meta"][gateway.ERROR_KEY]
            self.assertIn(info["next_action"], result["content"][0]["text"])
        self.assertEqual(info["code"], code)
        self.assertFalse(info["automatic_retry"])
        self.assertTrue(info["next_action"])

    async def call(self):
        return await gateway.client_request(self.server, "tools/call", PARAMS)

    async def test_backend_diagnostics_are_bounded_and_not_reflected(self):
        for text, code in (("Unknown city", "unsupported_region"), ("File not found", "missing_data"),
                           ("Invalid argument", "invalid_input"), ("Unknown session id", "session_disconnected"),
                           ("Timed out", "timeout"), ("Unexpected failure", "backend_error")):
            with self.subTest(code=code):
                self.worker.rpc.return_value = dict(isError=True, content=[dict(text=text + PRIVATE * 500)],
                                                    structuredContent=dict(details=PRIVATE), _meta=dict(secret=PRIVATE))
                self.check_safe(await self.call(), code)
        self.worker.rpc.return_value = dict(structuredContent=dict(success=False, error="Timeout " + PRIVATE))
        self.check_safe(await self.call(), "timeout")
        self.worker.rpc.return_value = dict(isError=True, content=[dict(text="city must be helsinki or amsterdam")])
        detail = (await self.call())["result"]["_meta"][gateway.ERROR_KEY]
        self.assertEqual(detail["diagnostic"], "city must be helsinki or amsterdam")
        successful = dict(structuredContent=dict(warnings=["Model continuity warning"], value=5))
        self.worker.rpc.return_value = successful
        self.assertEqual((await self.call())["result"], successful)

    async def test_protocol_errors_and_unknown_names_are_safe(self):
        self.worker.rpc.side_effect = gateway.RemoteError(dict(code=-32602, message=PRIVATE, data={"raw": PRIVATE}))
        reply = await self.call()
        self.check_safe(reply, "invalid_input")
        self.assertEqual(reply["error"]["code"], -32602)
        for params in (None, {}, {"name": PRIVATE}, {"name": "store", "arguments": []}):
            reply = await gateway.client_request(self.server, "tools/call", params)
            self.check_safe(reply, "invalid_input")
        self.worker.rpc.assert_awaited_once()

    async def test_disconnect_never_replays_a_write(self):
        self.worker.rpc.side_effect = [BrokenPipeError(PRIVATE), {"content": [{"type": "text", "text": "ok"}]}]
        self.check_safe(await self.call(), "session_disconnected")
        self.worker.rpc.assert_awaited_once()
        self.assertIn("result", await self.call())
        self.assertEqual(self.worker.rpc.await_count, 2)
        self.assertEqual(self.worker.start.await_count, 2)

    async def test_real_timeout_after_dispatch(self):
        async def pending(*args):
            await asyncio.Future()

        self.worker.rpc.side_effect = pending
        timer = asyncio.timeout
        with patch.object(gateway.asyncio, "timeout", lambda seconds: timer(0.05)):
            self.check_safe(await self.call(), "timeout")
        self.worker.rpc.assert_awaited_once()
        self.assertFalse(self.worker.lock.locked())

    async def test_stdio_cancel_then_recover(self):
        entered, cancelled = asyncio.Event(), asyncio.Event()
        lines, answers = Queue(), asyncio.Queue()

        async def pending(*args):
            entered.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

        def send(method, **values):
            lines.put(gateway.encode(dict(jsonrpc="2.0", method=method, **values)))

        async def read():
            return json.loads(await asyncio.wait_for(answers.get(), 3))

        self.worker.rpc.side_effect = pending
        streams = SimpleNamespace(
            stdin=SimpleNamespace(buffer=SimpleNamespace(readline=lines.get)),
            stdout=SimpleNamespace(buffer=SimpleNamespace(write=answers.put_nowait, flush=lambda: None)))
        with patch.object(gateway, "sys", streams):
            serving = asyncio.create_task(gateway.serve_stdio(self.server))
            try:
                lines.put(b"bad-json\n")
                self.check_safe(await read(), "invalid_input")
                lines.put(b'{"jsonrpc":"2.0","method":"tools/call","id":1,"params":{"x":NaN}}\n')
                self.assertEqual((await read())["error"]["code"], -32700)
                send("tools/call", id=1, params=PARAMS)
                await asyncio.wait_for(entered.wait(), 3)
                send("notifications/cancelled", params={"requestId": True})
                send("ping", id=2)
                self.assertEqual((await read())["result"], {})
                self.assertFalse(cancelled.is_set())
                send("notifications/cancelled", params={"requestId": 1})
                await asyncio.wait_for(cancelled.wait(), 3)
                send("tools/call", id=3, params={"name": "urban_catalog"})
                result = await read()
                self.assertEqual(result["id"], 3)
                self.assertIn("modules", result["result"]["structuredContent"])
                self.worker.rpc.assert_awaited_once()
                self.assertFalse(self.worker.lock.locked())
            finally:
                lines.put(b"")
                await asyncio.wait_for(serving, 3)
        self.assertTrue(answers.empty())
