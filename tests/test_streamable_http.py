"""Exercise the HTTP listener with real sockets and observable router lifetimes."""
import asyncio
from contextlib import closing
from http.client import HTTPConnection
import json
import secrets
import unittest
from unittest.mock import Mock, patch

from launcher import urban_mcp_launcher
from launcher.urban_mcp_launcher.http_auth import Grants, LocalIssuer, DISCOVER, RUN, READ, WRITE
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
        self.received = []
        self.calls = 0
        self.closed = 0

    async def request(self, method, params):
        self.received.append(method)
        if method != "tools/call" or params.get("name") != "starter_load_summary":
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

        issuer = LocalIssuer()
        self.bearer = "Bearer " + issuer.issue("alpha", "first", [DISCOVER, RUN])
        self.read = "Bearer " + issuer.issue("beta", "second", [DISCOVER, READ])
        self.discovery = "Bearer " + issuer.issue("alpha", "first", [DISCOVER])
        self.write = "Bearer " + issuer.issue("gamma", "third", [DISCOVER, WRITE])
        self.grants = Grants(issuer.snapshot())
        self.listener = http.listen(factory, grants=self.grants)
        self.server = await self.listener.__aenter__()
        self.port = self.server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        if self.listener:
            await self.listener.__aexit__(None, None, None)
        self.assertTrue(all(r.closed == 1 for r in self.routers))

    async def exchange(self, method="POST", path="/mcp", body=None, sid=None, headers=None, port=None):
        fields = {"Accept": ACCEPT, "Content-Type": "application/json", "Authorization": self.bearer}
        if sid:
            fields["Mcp-Session-Id"] = sid
        fields.update(headers or {})
        if fields["Authorization"] is None:
            del fields["Authorization"]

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

    async def test_healthz_alive_no_session(self):
        status, hdrs, body = await self.exchange(
            method="GET", path="/healthz",
            headers={"Authorization": self.discovery},
        )
        self.assertEqual(status, 200)
        import json
        data = json.loads(body)
        self.assertTrue(data.get("alive"))
        self.assertNotIn("Mcp-Session-Id", hdrs)
        self.assertNotIn("mcp-session-id", (body.decode() if body else ""))

    async def test_readyz_no_ready_attribute_fails_closed(self):
        # Default factory is Observer which has NO ready attribute
        status, hdrs, body = await self.exchange(
            method="GET", path="/readyz",
            headers={"Authorization": self.discovery},
        )
        self.assertEqual(status, 503)
        import json
        data = json.loads(body)
        self.assertFalse(data["ready"])
        self.assertEqual(data["starter"], "unavailable")
        self.assertFalse(data["qualified"])

    async def test_readyz_healthy_listener(self):
        class ReadyObserver(http.Observer if hasattr(http, "Observer") else type(
            "ReadyObserver", (), {})):
            _healthy = True
            @staticmethod
            def ready():
                return ReadyObserver._healthy

        async with http.listen(ReadyObserver, grants=self.grants) as local:
            port = local.sockets[0].getsockname()[1]
            status, _, body = await self.exchange(
                method="GET", path="/readyz",
                headers={"Authorization": self.discovery},
                port=port,
            )
            import json
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["ready"])

            ReadyObserver._healthy = False
            status2, _, body2 = await self.exchange(
                method="GET", path="/readyz",
                headers={"Authorization": self.discovery},
                port=port,
            )
            self.assertEqual(status2, 503)
            self.assertFalse(json.loads(body2)["ready"])

            ReadyObserver._healthy = True
            status3, _, body3 = await self.exchange(
                method="GET", path="/readyz",
                headers={"Authorization": self.discovery},
                port=port,
            )
            self.assertEqual(status3, 200)
            self.assertTrue(json.loads(body3)["ready"])

    async def test_healthz_independent_of_readyz(self):
        # liveness always 200 even when readyz would 503
        status, _, body = await self.exchange(
            method="GET", path="/healthz",
            headers={"Authorization": self.discovery},
        )
        self.assertEqual(status, 200)
        import json
        self.assertIn("alive", json.loads(body))

    async def test_get_mcp_still_405(self):
        status, _, _ = await self.exchange(method="GET", path="/mcp")
        self.assertEqual(status, 405)

    async def test_probe_no_auth_denied(self):
        status, _, _ = await self.exchange(
            method="GET", path="/healthz",
            headers={"Authorization": None},
        )
        self.assertIn(status, (401, 403))

    async def test_probe_post_method_rejected(self):
        status, _, _ = await self.exchange(
            method="POST", path="/healthz",
            headers={"Authorization": self.discovery},
            body=b"",
        )
        self.assertEqual(status, 404)

    async def test_probe_transfer_encoding_rejected(self):
        status, _, _ = await self.exchange(
            method="GET", path="/healthz",
            headers={
                "Authorization": self.discovery,
                "transfer-encoding": "chunked",
            },
        )
        self.assertEqual(status, 400)

    async def test_probe_query_string_rejected(self):
        status, _, _ = await self.exchange(
            method="GET", path="/healthz?foo=1",
            headers={"Authorization": self.discovery},
        )
        self.assertIn(status, (400, 404))

    async def test_no_sessions_created_by_probes(self):
        before = len(self.routers) if hasattr(self, "routers") else 0
        await self.exchange(
            method="GET", path="/healthz",
            headers={"Authorization": self.discovery},
        )
        await self.exchange(
            method="GET", path="/readyz",
            headers={"Authorization": self.discovery},
        )
        after = len(self.routers) if hasattr(self, "routers") else 0
        self.assertEqual(before, after)

    async def test_response_no_leaked_fields(self):
        import json
        for path in ("/healthz", "/readyz"):
            _, hdrs, body = await self.exchange(
                method="GET", path=path,
                headers={"Authorization": self.discovery},
            )
            text = body.decode(errors="replace")
            for bad in ("Exception", "Traceback", "Error", "/healthz",
                        "/readyz", "127.0.0.", "localhost"):
                self.assertNotIn(bad, text)
            self.assertIn("no-store", hdrs.get("Cache-Control", ""))

    async def test_probe_bad_headers_rejected(self):
        async with http.listen(Observer, grants=self.grants) as local:
            port = local.sockets[0].getsockname()[1]
            base = {"Authorization": self.discovery}

            for bad_header, value in [
                ("Mcp-Session-Id", "sess-abc123"),
                ("Content-Length", "00"),
                ("Content-Length", "1"),
                ("Expect", "100-continue"),
                ("Upgrade", "websocket"),
                ("Content-Encoding", "gzip"),
            ]:
                s, _, _ = await self.exchange(
                    method="GET", path="/healthz",
                    headers={**base, bad_header: value}, port=port,
                )
                assert s == 400, f"Expected 400 for {bad_header}: {value!r}, got {s}"

            s_host, _, _ = await self.exchange(
                method="GET", path="/healthz",
                headers={**base, "Host": "attacker.example.com"}, port=port,
            )
            assert s_host == 403, f"Expected 403 for wrong Host, got {s_host}"

            s_origin, _, _ = await self.exchange(
                method="GET", path="/healthz",
                headers={**base, "Origin": "https://evil.example.net"}, port=port,
            )
            assert s_origin == 403, f"Expected 403 for wrong Origin, got {s_origin}"

    async def test_restart_after_readiness_failure(self):
        import contextlib
        import io

        class Broken(Observer):
            @staticmethod
            def ready():
                raise RuntimeError("fake-marker")

        class Working(Observer):
            @staticmethod
            def ready():
                return True

        buf = io.StringIO()
        async with http.listen(Broken, grants=self.grants) as local:
            port = local.sockets[0].getsockname()[1]
            with contextlib.redirect_stderr(buf):
                status, _, body = await self.exchange(method="GET", path="/readyz", headers={"Authorization": self.discovery}, port=port)
            self.assertEqual(status, 503)
            self.assertEqual(json.loads(body), {"ready": False, "starter": "unavailable", "qualified": False})
            stderr_text = buf.getvalue()
            self.assertIn("starter-unavailable", stderr_text)
            self.assertNotIn("fake-marker", stderr_text)
            self.assertNotIn("fake-marker", body.decode() if isinstance(body, (bytes, bytearray)) else body)
            buf2 = io.StringIO()
            with contextlib.redirect_stderr(buf2):
                h_status, _, h_body = await self.exchange(method="GET", path="/healthz", headers={"Authorization": self.discovery}, port=port)
            self.assertEqual(h_status, 200)
            self.assertEqual(json.loads(h_body), {"alive": True})

        async with http.listen(Working, grants=self.grants) as local2:
            port2 = local2.sockets[0].getsockname()[1]
            w_status, _, w_body = await self.exchange(method="GET", path="/readyz", headers={"Authorization": self.discovery}, port=port2)
            self.assertEqual(w_status, 200)
            self.assertEqual(json.loads(w_body), {"ready": True, "starter": "available", "qualified": False})

    def test_record_bounded_stderr(self):
        import contextlib
        import io

        endpoint = http.Endpoint(Observer, None, self.grants)
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            endpoint._record(401, None)
            endpoint._record(403, None)
            endpoint._record(503, {"starter": "unavailable"})
            endpoint._record(503, None)
            endpoint._record(500, None)
            endpoint._record(200, {"error": "fake-marker"})
            endpoint._record(200, {"result": {"isError": True, "content": "fake-marker"}})
            endpoint._record(200, {"result": {"isError": False}})
            for _ in range(20):
                endpoint._record(500, None)

        lines = buf.getvalue().splitlines()
        expected_events = (
            ["authentication-failure", "access-denied", "starter-unavailable"]
            + ["server-error"] * 2
            + ["mcp-error"] * 2
            + ["server-error"] * 9
        )
        self.assertEqual(len(lines), len(expected_events))
        for line, event in zip(lines, expected_events):
            self.assertIn("event=" + event, line)
        total_bytes = len(buf.getvalue().encode("utf-8"))
        self.assertLessEqual(total_bytes, 1024)
        self.assertNotIn("fake-marker", buf.getvalue())

    async def test_missing_invalid_and_expired_grants_do_not_dispatch(self):
        for value in (None, "Bearer invalid", "Basic invalid", "Bearer " + secrets.token_urlsafe(32)):
            status, headers, body = await self.rpc("initialize", params=INIT, headers={"Authorization": value})
            self.assertEqual((status, body), (401, b""))
            challenge = headers["WWW-Authenticate"]
            self.assertEqual("invalid_token" in challenge, value is not None)
            self.assertFalse(self.bearer in str(headers))
        self.assertEqual(self.routers, [])
        sid = await self.start()
        router = self.routers[0]
        before = list(router.received)
        with patch("launcher.urban_mcp_launcher.http_auth.time") as clock:
            clock.time.return_value = 2**50
            for result in (await self.rpc("tools/list", sid),
                           await self.rpc("tools/call", sid, dict(name="starter_load_summary")),
                           await self.exchange("DELETE", sid=sid)):
                self.assertEqual((result[0], result[2]), (401, b""))
                self.assertIn("invalid_token", result[1]["WWW-Authenticate"])
        self.assertEqual(router.received, before)
        self.assertEqual((await self.rpc("ping", sid))[0], 200)

    async def test_untrusted_issuer_audience_and_inactive_records(self):
        issuer = LocalIssuer()
        token = issuer.issue("observer", "client", [DISCOVER])
        for update in (dict(aud=LocalIssuer().audience), dict(iss="https://other.invalid"),
                       dict(active=False), dict(exp=0)):
            data = json.loads(issuer.snapshot())
            data["grants"][0].update(update)
            grants = Grants(json.dumps(data).encode())
            factory = Mock(side_effect=AssertionError)
            async with http.listen(factory, grants=grants) as server:
                status, fields, body = await self.rpc("initialize", params=INIT, port=server.sockets[0].getsockname()[1],
                                                      headers={"Authorization": "Bearer " + token})
            factory.assert_not_called()
            self.assertEqual((status, body), (401, b""))
            self.assertIn("invalid_token", fields["WWW-Authenticate"])
            self.assertFalse(token in str(fields))

    async def test_scope_matrix_fails_before_router_dispatch(self):
        for token, allowed in ((self.discovery, set()), (self.read, {"list_projects", "select_project"}),
                               (self.write, {"create_project"}), (self.bearer, {"starter_load_summary"})):
            headers = {"Authorization": token}
            _, fields, _ = await self.rpc("initialize", params=INIT, headers=headers)
            sid = fields["Mcp-Session-Id"]
            await self.rpc("notifications/initialized", sid, ident=None, headers=headers)
            router = self.routers[-1]
            router.release.set()
            for name in ("list_projects", "select_project", "create_project", "starter_load_summary",
                         "urban_catalog", "download_open_data", "future_tool"):
                before = len(router.received)
                status, fields, body = await self.rpc("tools/call", sid, dict(name=name), headers=headers)
                if name in allowed or name == "urban_catalog":
                    self.assertEqual((status, len(router.received)), (200, before + 1))
                else:
                    self.assertEqual((status, len(router.received), body), (403, before, b""))
                    self.assertIn("insufficient_scope", fields["WWW-Authenticate"])
                self.assertFalse(token in str(fields))
        self.assertEqual((await self.rpc("prompts/get", sid, dict(name="future")))[0], 403)
        self.assertEqual((await self.rpc("resources/read", sid, dict(uri="future://layer")))[0], 403)

    async def test_another_grant_cannot_use_cancel_or_close_a_session(self):
        sid = await self.start()
        router = self.routers[0]
        request = asyncio.create_task(self.rpc("tools/call", sid, {"name": "starter_load_summary"}))
        await asyncio.wait_for(router.started.wait(), 5)
        for token in (self.read, self.discovery):
            headers = {"Authorization": token}
            self.assertEqual((await self.rpc("ping", sid, headers=headers))[0], 404)
            reply = await self.rpc("notifications/cancelled", sid, dict(requestId="a"), ident=None, headers=headers)
            self.assertEqual(reply[0], 404)
            self.assertEqual((await self.exchange("DELETE", sid=sid, headers=headers))[0], 404)
        self.assertFalse(router.finished.is_set())
        router.release.set()
        self.assertEqual((await request)[0], 200)

    async def test_no_configuration_no_listener(self):
        with self.assertRaises(ValueError), patch.object(asyncio, "start_server") as start:
            async with http.listen(Observer, grants=None):
                self.fail("Missing issuer enabled a listener")
        start.assert_not_called()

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
        requests = [asyncio.create_task(self.rpc("tools/call", key, {"name": "starter_load_summary"})) for key in (left, right)]
        await asyncio.wait_for(asyncio.gather(a.started.wait(), b.started.wait()), 5)
        self.assertEqual((await self.rpc("tools/call", left, {"name": "starter_load_summary"}))[0], 400)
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
        request = asyncio.create_task(self.rpc("tools/call", sid, {"name": "starter_load_summary"}))
        await asyncio.wait_for(self.routers[0].started.wait(), 5)
        self.assertEqual((await self.exchange("DELETE", sid=sid))[0], 204)
        self.assertEqual((await request)[0], 204)
        self.assertTrue(self.routers[0].finished.is_set())
        sid = await self.start()
        request = asyncio.create_task(self.rpc("tools/call", sid, {"name": "starter_load_summary"}))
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
        msg = json.dumps(dict(jsonrpc="2.0", method="tools/call", params=dict(name="starter_load_summary"), id=7)).encode()
        headers = ["POST /mcp HTTP/1.1", f"Host: {http.BIND}:{self.port}", f"Accept: {ACCEPT}",
                   "Content-Type: application/json", f"Mcp-Session-Id: {sid}", f"Content-Length: {len(msg)}",
                   f"Authorization: {self.bearer}"]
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
        async with http.listen(Observer, origin=origin, grants=self.grants) as local:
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


class LocalIssuerTests(unittest.TestCase):
    def test_snapshot_rejects_malformed_and_duplicate_records(self):
        issuer = LocalIssuer()
        token = issuer.issue("operator", "client", [DISCOVER])
        data = issuer.snapshot()
        self.assertFalse(token.encode() in data)
        self.assertFalse(token in repr(Grants(data).authenticate({"authorization": "Bearer " + token})))
        obj = json.loads(data)
        record, = obj["grants"]
        for invalid in (b"", b"{}", b'{"audience":1,"audience":2}', b"x" * 65537):
            with self.assertRaises(ValueError):
                Grants(invalid)
        for rows in ([], [record, record], [dict(record, exp=True)], [dict(record, scope="")],
                     [dict(record, scope="discovery *")], [dict(record, scope="discovery discovery")],
                     [dict(record, active=1)], [dict(record, extra=token)]):
            with self.assertRaises(ValueError) as error:
                Grants(json.dumps(dict(obj, grants=rows)).encode())
            self.assertFalse(token in str(error.exception))

    def test_only_permitted_grants_can_start_sessions(self):
        issuer = LocalIssuer()
        for scopes, lifetime in (([], 60), (["*"], 60), ([READ], 0), ([READ], 3601)):
            with self.assertRaises(ValueError):
                issuer.issue("alpha", "first", scopes, lifetime=lifetime)
        token = issuer.issue("alpha", "first", [WRITE])
        grant = Grants(issuer.snapshot()).authenticate({"authorization": "bearer " + token})
        with self.assertRaises(http.Denied) as error:
            grant.authorize(dict(method="initialize"))
        self.assertEqual(error.exception.status, 403)
        self.assertIn('scope="discovery"', error.exception.challenge)
