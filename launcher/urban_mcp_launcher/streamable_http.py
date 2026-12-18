"""Opt-in, loopback-only Streamable HTTP with one JSON response per request."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from http import HTTPStatus
import json
import re
import secrets
import time

from . import unified_mcp as mcp
from .http_auth import Denied, Grants
from .storage import unique_fields


BIND = "127.0.0.1"
MAX_BODY = 1024 * 1024
MAX_SESSIONS = 16
IDLE_SECONDS = 600
VERSIONS = (mcp.VERSION, "2025-06-18", "2025-03-26")


class Reject(Exception):
    """Status only. Never return request input or local exception text."""


def validate(bind, port, origin):
    if bind != BIND or type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("Use 127.0.0.1 and a port from 0 to 65535.")
    if origin is not None:
        match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})", origin)
        if not match or int(match[1]) > 65535:
            raise ValueError("Use one exact http://127.0.0.1:PORT origin or omit --origin.")


async def read_request(reader, authority, origin):
    # Single, fixed-length HTTP/1.1 message. Never forward or reuse a connection.
    head = await reader.readuntil(b"\r\n\r\n")
    first, *lines = head[:-4].decode("ascii").split("\r\n")
    match = re.fullmatch(r"([A-Z]+) ([!-~]+) HTTP/1\.1", first)
    if not match or len(lines) > 64:
        raise Reject(400)
    method, target = match.groups()
    headers = {}
    for line in lines:
        key, sep, value = line.partition(":")
        key = key.lower()
        if (not sep or not re.fullmatch(r"[a-z0-9_-]+", key) or key in headers
                or not re.fullmatch(r"[\t -~]*", value)):
            raise Reject(400)
        headers[key] = value.strip()
    if headers.get("host") != authority or ("origin" in headers and headers["origin"] != origin):
        raise Reject(403)
    _PROBE_PATHS = frozenset({"/healthz", "/readyz"})

    if target in _PROBE_PATHS:
        if method != "GET":
            raise Reject(404)
        for bad in ("transfer-encoding", "content-encoding", "upgrade",
                    "expect", "mcp-session-id"):
            if bad in headers:
                raise Reject(400)
        cl = headers.get("content-length", "0")
        if cl != "0":
            raise Reject(400)
        return headers, target

    if target != "/mcp":
        raise Reject(404)
    if method not in ("POST", "DELETE"):
        raise Reject(405)
    if headers.keys() & {"transfer-encoding", "content-encoding", "upgrade", "expect"}:
        raise Reject(400)
    length = headers.get("content-length", "0")
    if not re.fullmatch(r"[0-9]{1,10}", length):
        raise Reject(400)
    if int(length) > MAX_BODY:
        raise Reject(413)
    if method == "DELETE":
        if int(length):
            raise Reject(400)
        return headers, None
    if "content-length" not in headers:
        raise Reject(411)
    if not re.fullmatch(r'application/json(?:\s*;\s*charset=(?:"utf-8"|utf-8))?', headers.get("content-type", "").lower()):
        raise Reject(415)
    accept = {v.strip().lower() for v in headers.get("accept", "").split(",")}
    if not {"application/json", "text/event-stream"} <= accept:
        raise Reject(406)
    raw = await reader.readexactly(int(length))
    message = json.loads(raw.decode("utf8"), object_pairs_hook=unique_fields,
                         parse_constant=mcp.finite_number, parse_float=mcp.finite_number)
    if (not isinstance(message, dict) or message.get("jsonrpc") != "2.0"
            or not isinstance(message.get("method"), str) or not message["method"]
            or not isinstance(message.get("params", {}), dict)
            or ("id" in message and type(message["id"]) not in (str, int))
            or message.keys() - {"id", "method", "params", "jsonrpc"}):
        raise Reject(400)
    return headers, message


@dataclass
class Session:
    router: object
    version: str
    grant: object = field(repr=False)
    initialized: bool = False
    pending: dict = field(default_factory=dict)
    touched: float = field(default_factory=time.monotonic)

    async def close(self):
        tasks = list(self.pending.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.router.close()

    async def post(self, msg):
        method, params = msg["method"], msg.get("params", {})
        if "id" not in msg:
            if method == "notifications/initialized":
                if self.initialized:
                    raise Reject(400)
                self.initialized = True
            elif not self.initialized or not method.startswith("notifications/"):
                raise Reject(400)
            elif method == "notifications/cancelled":
                ident = params.get("requestId")
                if type(ident) not in (int, str):
                    raise Reject(400)
                if ident in self.pending:
                    self.pending[ident].cancel()
            return 202, None, None
        ident = msg["id"]
        if (method.startswith("notifications/") or ident in self.pending
                or (not self.initialized and method != "ping")):
            raise Reject(400)
        if len(self.pending) >= 4:
            raise Reject(429)
        task = asyncio.create_task(mcp.client_request(self.router, method, params))
        self.pending[ident] = task
        try:
            reply = await task
            return 200, dict(jsonrpc="2.0", id=ident, **reply), None
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            return 204, None, None
        finally:
            self.pending.pop(ident)
            self.touched = time.monotonic()


class Endpoint:
    def __init__(self, factory, origin, grants):
        if not isinstance(grants, Grants):
            raise ValueError("Local issuer configuration required.")
        self.grants = grants
        self.factory = factory
        self.origin = origin
        self.sessions = {}
        self.connections = set()

    async def dispatch(self, headers, msg):
        grant = self.grants.authenticate(headers)
        if isinstance(msg, str):
            grant.authorize(None)
            if msg == "/healthz":
                return (200, {"alive": True}, None)
            # /readyz
            _ready = False
            try:
                _ready = self.factory.ready() is True
            except Exception:
                _ready = False
            _starter = "available" if _ready else "unavailable"
            return (
                200 if _ready else 503,
                {"ready": _ready, "starter": _starter, "qualified": False},
                None,
            )

        sid = headers.get("mcp-session-id")
        version = headers.get("mcp-protocol-version")
        if version is not None and version not in VERSIONS:
            raise Reject(400)
        if msg is not None and msg["method"] == "initialize":
            grant.authorize(msg)
            params = msg.get("params", {})
            info = params.get("clientInfo")
            if (sid is not None or "id" not in msg or not isinstance(params.get("protocolVersion"), str)
                    or not isinstance(params.get("capabilities"), dict) or not isinstance(info, dict)
                    or not all(isinstance(info.get(k), str) for k in ("name", "version"))):
                raise Reject(400)
            if len(self.sessions) >= MAX_SESSIONS:
                raise Reject(503)
            router = self.factory()
            # HTTP was introduced after the earliest protocol supported by stdio.
            if params["protocolVersion"] not in VERSIONS:
                params = dict(params, protocolVersion=mcp.VERSION)
            reply = await mcp.client_request(router, "initialize", params)
            if "error" in reply:
                await router.close()
                return 200, dict(jsonrpc="2.0", id=msg["id"], **reply), None
            sid = secrets.token_hex(32)
            self.sessions[sid] = Session(router, reply["result"]["protocolVersion"], grant)
            return 200, dict(jsonrpc="2.0", id=msg["id"], **reply), sid
        if not sid:
            raise Reject(400)
        session = self.sessions.get(sid)
        if session is None or session.grant is not grant:
            raise Reject(404)
        if not grant.authorize(msg):
            if "id" not in msg:
                raise Reject(400)
            return 200, dict(jsonrpc="2.0", id=msg["id"], error=mcp.protocol_failure(-32601)), None
        if not session.pending and time.monotonic() - session.touched >= IDLE_SECONDS:
            await self.sessions.pop(sid).close()
            raise Reject(404)
        if version is not None and version != session.version:
            raise Reject(400)
        if msg is None:
            await self.sessions.pop(sid).close()
            return 204, None, None
        session.touched = time.monotonic()
        return await session.post(msg)

    def _record(self, status, result):
        import sys
        count = getattr(self, "_event_count", 0)
        if count >= 16:
            return
        event = None
        if status == 401:
            event = "authentication-failure"
        elif status == 403:
            event = "access-denied"
        elif status == 503:
            if isinstance(result, dict) and result.get("starter") == "unavailable":
                event = "starter-unavailable"
            else:
                event = "server-error"
        elif status and status >= 500:
            event = "server-error"
        elif status == 200 and isinstance(result, dict):
            if "error" in result:
                event = "mcp-error"
            elif isinstance(result.get("result"), dict) and result["result"].get("isError"):
                event = "mcp-error"
        if event is None:
            return
        line = f"event={event}\n"
        try:
            sys.stderr.write(line)
            sys.stderr.flush()
        except Exception:
            pass
        self._event_count = count + 1

    async def handle(self, reader, writer):
        challenge = None
        try:
            if len(self.connections) > 32:
                raise Reject(503)
            authority = f"{BIND}:{writer.get_extra_info('sockname')[1]}"
            async with asyncio.timeout(10):
                headers, msg = await read_request(reader, authority, self.origin)
            status, result, sid = await self.dispatch(headers, msg)
            body = mcp.encode(result) if result is not None else b""
        except Denied as exc:
            status, body, sid = exc.status, b"", None
            challenge = exc.challenge
        except Reject as exc:
            status, body, sid = exc.args[0], b"", None
        except (ValueError, RecursionError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            status, body, sid = 400, b"", None
        except TimeoutError:
            status, body, sid = 408, b"", None
        except Exception:
            status, body, sid = 500, b"", None
        self._record(status, locals().get("result"))

        fields = [f"HTTP/1.1 {status} {HTTPStatus(status).phrase}", "Connection: close", "Cache-Control: no-store"]
        if challenge:
            fields.append("WWW-Authenticate: " + challenge)
        if status != 204:
            fields.append(f"Content-Length: {len(body)}")
        if body:
            fields.append("Content-Type: application/json")
        if sid:
            fields.append("Mcp-Session-Id: " + sid)
        if status == 405:
            fields.append("Allow: POST, DELETE")
        writer.write(("\r\n".join(fields) + "\r\n\r\n").encode("ascii") + body)
        await asyncio.wait_for(writer.drain(), 10)

    def accept(self, reader, writer):
        async def connection():
            try:
                await self.handle(reader, writer)
            except OSError:
                pass

        task = asyncio.create_task(connection())
        self.connections.add(task)

        def finished(done):
            # Also close a socket cancelled before its coroutine got to run.
            writer.close()
            self.connections.discard(done)

        task.add_done_callback(finished)

    async def expire(self):
        while True:
            await asyncio.sleep(30)
            for sid in list(self.sessions):
                session = self.sessions.get(sid)
                if session and not session.pending and time.monotonic() - session.touched >= IDLE_SECONDS:
                    await self.sessions.pop(sid).close()

    async def close(self):
        tasks = list(self.connections)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*(s.close() for s in self.sessions.values()))
        self.sessions.clear()


@asynccontextmanager
async def listen(factory, *, grants, bind=BIND, port=0, origin=None):
    validate(bind, port, origin)
    endpoint = Endpoint(factory, origin, grants)
    server = await asyncio.start_server(endpoint.accept, bind, port, limit=16384, backlog=32)
    expiry = asyncio.create_task(endpoint.expire())
    try:
        yield server
    finally:
        # Stop accepting first. Drain active calls before waiting for sockets to close.
        server.close()
        expiry.cancel()
        await asyncio.gather(expiry, return_exceptions=True)
        await endpoint.close()
        await server.wait_closed()


async def serve(factory, **options):
    async with listen(factory, **options) as server:
        print(f"http://{BIND}:{server.sockets[0].getsockname()[1]}/mcp", flush=True)
        # start_server is already accepting connections. Ctrl+C cancels this wait.
        await asyncio.Event().wait()
