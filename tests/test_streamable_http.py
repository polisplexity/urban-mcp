"""Exercise the HTTP listener with real sockets and observable router lifetimes."""
import asyncio
from contextlib import closing
from http.client import HTTPConnection
import json
import unittest
from unittest.mock import patch

from launcher import urban_mcp_launcher
from tools import unified_mcp as mcp

# The wheel maps tools/unified_mcp.py into the launcher's own package.
with patch.object(urban_mcp_launcher, "unified_mcp", mcp, create=True):
    from launcher.urban_mcp_launcher import streamable_http as http


INIT = dict(protocolVersion="2025-06-18", capabilities={}, clientInfo=dict(name="observer", version="1"))
ACCEPT = "text/event-stream, application/json"


class Observer(mcp.Gateway):
    def __init__(self):
        super().__init__({}, ())
        self.started = asyncio.Event()
        self.finished = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = 0
        self.closed = 0

    async def request(self, method, params):
        if method != "test/slow":
            return await super().request(method, params)
        self.calls += 1
        self.started.set()
        try:
            await self.release.wait()
            return {}
        finally:
            self.finished.set()

    async def close(self):
        self.closed += 1
        await super().close()


class LoopbackTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.routers = []

        def factory():
            self.routers.append(Observer())
            return self.routers[-1]

        self.listener = http.listen(factory)
        self.server = await self.listener.__aenter__()
        self.port = self.server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        if self.listener:
            await self.listener.__aexit__(None, None, None)
        self.assertTrue(all(r.closed == 1 for r in self.routers))

    async def exchange(self, method="POST", path="/mcp", body=None, sid=None, headers=None, port=None):
        fields = {"Accept": ACCEPT, "Content-Type": "application/json"}
        if sid:
            fields["Mcp-Session-Id"] = sid
        fields.update(headers or {})

        def send():
            with closing(HTTPConnection(http.BIND, port or self.port, timeout=5)) as connection:
                connection.request(method, path, body, fields)
                reply = connection.getresponse()
                return reply.status, dict(reply.getheaders()), reply.read()

        return await asyncio.to_thread(send)

    async def rpc(self, method, sid=None, params=None, ident="a", **options):
        msg = dict(jsonrpc="2.0", method=method, params={} if params is None else params)
        if ident is not None:
            msg["id"] = ident
        return await self.exchange(sid=sid, body=json.dumps(msg).encode(), **options)

    async def start(self):
        status, fields, body = await self.rpc("initialize", params=INIT)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["result"]["protocolVersion"], INIT["protocolVersion"])
        sid = fields["Mcp-Session-Id"]
        self.assertRegex(sid, "^[a-f0-9]{64}$")
        self.assertEqual((await self.rpc("notifications/initialized", sid, ident=None))[0], 202)
        return sid

    async def test_lifecycle_and_negotiation(self):
        self.assertEqual((await self.rpc("tools/list"))[0], 400)
        self.assertEqual((await self.rpc("initialize", params={}))[0], 400)
        self.assertEqual((await self.rpc("initialize", params=INIT, ident=None))[0], 400)
        status, fields, body = await self.rpc("initialize", params=dict(INIT, protocolVersion="unknown"))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["result"]["protocolVersion"], mcp.VERSION)
        sid = fields["Mcp-Session-Id"]
        self.assertEqual((await self.rpc("initialize", sid, INIT))[0], 400)
        self.assertEqual((await self.rpc("tools/list", sid))[0], 400)
        self.assertEqual((await self.rpc("notifications/initialized", sid, ident=None))[0], 202)
        self.assertEqual((await self.rpc("notifications/initialized", sid, ident=None))[0], 400)
        for version in ("bogus", "2025-06-18"):
            self.assertEqual((await self.rpc("ping", sid, headers={"MCP-Protocol-Version": version}))[0], 400)
        status, _, body = await self.rpc("unsupported", sid)
        self.assertEqual((status, json.loads(body)["error"]["code"]), (200, -32601))
        self.assertEqual((await self.rpc("ping", sid))[0], 200)
        self.assertEqual((await self.exchange("DELETE", sid=sid))[0], 204)
        self.assertEqual((await self.rpc("ping", sid))[0], 404)
        self.assertEqual(self.routers[0].closed, 1)
        self.assertNotEqual(sid, await self.start())

    async def test_cancel_targets_one_session_only_and_never_replays(self):
        left, right = await self.start(), await self.start()
        a, b = self.routers
        requests = [asyncio.create_task(self.rpc("test/slow", key)) for key in (left, right)]
        await asyncio.wait_for(asyncio.gather(a.started.wait(), b.started.wait()), 5)
        self.assertEqual((await self.rpc("test/slow", left))[0], 400)
        status, _, body = await self.rpc("notifications/cancelled", left, {"requestId": "a"}, ident=None)
        self.assertEqual((status, body), (202, b""))
        self.assertEqual((await requests[0])[0], 204)
        self.assertTrue(a.finished.is_set())
        self.assertFalse(b.finished.is_set())
        b.release.set()
        self.assertEqual((await requests[1])[0], 200)
        self.assertEqual((a.calls, b.calls), (1, 1))
        self.assertEqual((await self.rpc("ping", left))[0], 200)

    async def test_delete_and_server_shutdown_drain_pending_calls(self):
        sid = await self.start()
        request = asyncio.create_task(self.rpc("test/slow", sid))
        await asyncio.wait_for(self.routers[0].started.wait(), 5)
        self.assertEqual((await self.exchange("DELETE", sid=sid))[0], 204)
        self.assertEqual((await request)[0], 204)
        self.assertTrue(self.routers[0].finished.is_set())
        sid = await self.start()
        request = asyncio.create_task(self.rpc("test/slow", sid))
        await asyncio.wait_for(self.routers[1].started.wait(), 5)
        await self.listener.__aexit__(None, None, None)
        self.listener = None
        with self.assertRaises(OSError):
            await request
        self.assertTrue(self.routers[1].finished.is_set())
        self.assertFalse(self.server.is_serving())

    async def test_idle_expiry_and_unannounced_socket_loss(self):
        sid = await self.start()
        _, writer = await asyncio.open_connection(http.BIND, self.port)
        msg = json.dumps(dict(jsonrpc="2.0", method="test/slow", id=7)).encode()
        headers = ["POST /mcp HTTP/1.1", f"Host: {http.BIND}:{self.port}", f"Accept: {ACCEPT}",
                   "Content-Type: application/json", f"Mcp-Session-Id: {sid}", f"Content-Length: {len(msg)}"]
        writer.write(("\r\n".join(headers) + "\r\n\r\n").encode() + msg)
        await writer.drain()
        router = self.routers[0]
        await asyncio.wait_for(router.started.wait(), 5)
        writer.close()
        await writer.wait_closed()
        self.assertFalse(router.finished.is_set())
        router.release.set()
        await asyncio.wait_for(router.finished.wait(), 5)
        self.assertEqual((await self.rpc("ping", sid))[0], 200)
        self.assertEqual(router.calls, 1)
        with patch.object(http, "IDLE_SECONDS", 0):
            self.assertEqual((await self.rpc("ping", sid))[0], 404)
        self.assertEqual(router.closed, 1)

    async def test_origin_and_authority_checked_before_dispatch(self):
        for bind in ("0.0.0.0", "localhost", "::", "192.0.2.1"):
            with self.assertRaises(ValueError):
                http.validate(bind, 0, None)
        for value in ("*", "null", "", "https://example.org", "http://127.0.0.1:1/",
                      "http://127.0.0.1:65536", "http://127.0.0.1:0", "http://127.0.0.1:3@other"):
            with self.assertRaises(ValueError):
                http.validate(http.BIND, 0, value)
        origin = "http://127.0.0.1:8080"
        for headers in ({"Host": "other.invalid"}, {"Origin": origin}, {"Origin": "null"}):
            self.assertEqual((await self.rpc("initialize", params=INIT, headers=headers))[0], 403)
        async with http.listen(Observer, origin=origin) as local:
            port = local.sockets[0].getsockname()[1]
            for candidate, code in ((origin, 200), (origin + "1", 403)):
                reply = await self.rpc("initialize", params=INIT, headers={"Origin": candidate}, port=port)
                self.assertEqual(reply[0], code)
        self.assertFalse(self.routers)

    async def test_envelopes_and_http_limits(self):
        for verb in ("GET", "PUT", "OPTIONS", "PATCH"):
            status, fields, body = await self.exchange(verb)
            self.assertEqual((status, fields["Allow"], body), (405, "POST, DELETE", b""))
        self.assertEqual((await self.exchange(path="/other"))[0], 404)
        for data in (b'[]', b'{"a": NaN}', b'{"jsonrpc":"2.0","method":"ping","id":1,"id":2}',
                     b'{"jsonrpc":"2.0","method":"ping","id":true}', b'{"method":"ping"}', b'\xff'):
            self.assertEqual((await self.exchange(body=data))[0], 400)
        for header, value, code in (("Accept", "application/json", 406), ("Content-Type", "text/plain", 415),
                                    ("Transfer-Encoding", "chunked", 400), ("Content-Length", "1048577", 413)):
            self.assertEqual((await self.exchange(body=b"{}", headers={header: value}))[0], code)
        self.assertFalse(self.routers)
        with patch.object(http, "MAX_SESSIONS", 1):
            sid = await self.start()
            self.assertEqual((await self.rpc("initialize", params=INIT))[0], 503)
            self.assertEqual((await self.exchange("DELETE", sid=sid))[0], 204)
            await self.start()
