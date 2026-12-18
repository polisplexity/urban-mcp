# tools/check_staging.py
"""
Reproducible provider-neutral remote-style HTTPS staging rehearsal.
Synthetic data, local loopback only.
"""
from __future__ import annotations

import asyncio
import hashlib
import http.client
import json
import os
import pathlib
import ssl
import subprocess
import sys
import tempfile
import tomllib
from typing import Any

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

_SCRIPT_DIR = pathlib.Path(__file__).parent.resolve()
_CONFIG_PATH = _SCRIPT_DIR.parent / "docs" / "staging.toml"

def load_config(path: pathlib.Path | None = None) -> dict[str, Any]:
    target = path or _CONFIG_PATH
    with open(target, "rb") as fh:
        raw = tomllib.load(fh)
    return raw


def validate_config(cfg):
    import socket
    import ipaddress
    _loopback = socket.inet_ntoa(
        ipaddress.IPv4Address(2130706433).packed
    )
    expected = {
        "staging": {
            "description": (str, "Urban MCP local loopback HTTPS staging rehearsal"),
            "version": (str, "1.0"),
        },
        "tls": {
            "floor_version": (str, "TLSv1.2"),
            "cert_ref": (str, "ephemeral:cert"),
            "key_ref": (str, "ephemeral:key"),
        },
        "server": {
            "bind": (str, _loopback),
            "port": (int, 0),
            "path": (str, "/mcp"),
            "backlog": (int, 32),
            "limit": (int, 16384),
        },
        "grants": {
            "source": (str, "in-memory"),
        },
    }
    if not isinstance(cfg, dict):
        raise TypeError("cfg must be a dict")
    extra_tables = set(cfg.keys()) - set(expected.keys())
    if extra_tables:
        raise ValueError("unexpected tables: " + str(sorted(extra_tables)))
    missing_tables = set(expected.keys()) - set(cfg.keys())
    if missing_tables:
        raise ValueError("missing tables: " + str(sorted(missing_tables)))
    for table, keys in expected.items():
        section = cfg[table]
        if not isinstance(section, dict):
            raise TypeError("table " + table + " must be a dict")
        extra_keys = set(section.keys()) - set(keys.keys())
        if extra_keys:
            raise ValueError(
                "unexpected keys in " + table + ": " + str(sorted(extra_keys))
            )
        missing_keys = set(keys.keys()) - set(section.keys())
        if missing_keys:
            raise ValueError(
                "missing keys in " + table + ": " + str(sorted(missing_keys))
            )
        for key, (expected_type, expected_value) in keys.items():
            actual = section[key]
            if isinstance(actual, bool):
                raise TypeError(
                    table + "." + key + " must not be bool"
                )
            if not isinstance(actual, expected_type):
                raise TypeError(
                    table + "." + key + " expected "
                    + expected_type.__name__
                    + " got " + type(actual).__name__
                )
            if actual != expected_value:
                raise ValueError(
                    table + "." + key + " expected "
                    + repr(expected_value)
                    + " got " + repr(actual)
                )


# ---------------------------------------------------------------------------
# TLS helpers
# ---------------------------------------------------------------------------

def _build_ephemeral_tls(tmpdir: str):
    cert_path = os.path.join(tmpdir, "cert.pem")
    key_path = os.path.join(tmpdir, "key.pem")
    result = subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-days", "1",
            "-keyout", key_path,
            "-out", cert_path,
            "-subj", "/CN=localhost",
            "-addext", "subjectAltName=IP:127.0.0.1",
        ],
        capture_output=True,
        timeout=30,
        shell=False,
    )
    if result.returncode != 0:
        raise RuntimeError("openssl cert generation failed (non-zero exit)")
    if not os.path.isfile(cert_path) or not os.path.isfile(key_path):
        raise RuntimeError("openssl did not produce expected files")
    return cert_path, key_path


def _make_server_ssl(cert_path: str, key_path: str) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert_path, key_path)
    return ctx


def _make_client_ssl(cert_path: str) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_verify_locations(cert_path)
    return ctx


# ---------------------------------------------------------------------------
# HTTP helpers (called via asyncio.to_thread)
# ---------------------------------------------------------------------------

def _https_request(
    port: int,
    client_ctx: ssl.SSLContext,
    method: str,
    path: str,
    headers: dict[str, str],
    body: bytes | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPSConnection(
        "127.0.0.1", port, context=client_ctx, timeout=timeout
    )
    try:
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        status = resp.status
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        data = resp.read()
        return status, resp_headers, data
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Staging runner
# ---------------------------------------------------------------------------

def _check_version() -> None:
    from importlib.metadata import version
    if version("urban-mcp") != "0.9.0.dev5":
        raise RuntimeError(
            "urban-mcp version must be exactly 0.9.0.dev5"
        )


def _jrpc(id_val: int | str, method: str, params: dict) -> bytes:
    return json.dumps(
        {"jsonrpc": "2.0", "id": id_val, "method": method, "params": params}
    ).encode()


def _jrpc_notif(method: str, params: dict) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "method": method, "params": params}).encode()


def _base_headers(token: str, session_id: str | None = None) -> dict[str, str]:
    h = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-11-25",
    }
    if session_id:
        h["Mcp-Session-Id"] = session_id
    return h


def _extract_json(data: bytes) -> Any:
    text = data.decode("utf-8")
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload:
                return json.loads(payload)
        if line.startswith("{"):
            return json.loads(line)
    return json.loads(text)


def _rpc_post(port, ctx, path, token, session_id, body_bytes, rid):
    h = _base_headers(token, session_id)
    status, hdrs, data = _https_request(port, ctx, "POST", path, h, body_bytes)
    if status == 200:
        envelope = _extract_json(data)
        if "error" in envelope:
            raise AssertionError(f"Unexpected JSON-RPC error id={rid}")
        assert envelope.get("id") == rid, f"id mismatch: {envelope.get('id')} != {rid}"
        return envelope, hdrs
    raise AssertionError(f"POST {path} returned {status} expected 200")


async def run_staging() -> bool:
    _check_version()
    cfg = load_config()
    validate_config(cfg)

    ok = True
    tmpdir_obj = tempfile.TemporaryDirectory(prefix="staging_tls_")
    analyst_dir_obj = tempfile.TemporaryDirectory(prefix="staging_analyst_")
    try:
        tmpdir = tmpdir_obj.name
        analyst_dir = analyst_dir_obj.name
        cert_path, key_path = _build_ephemeral_tls(tmpdir)
        server_ctx = _make_server_ssl(cert_path, key_path)
        client_ctx = _make_client_ssl(cert_path)

        # -- Lazy imports inside function --
        from urban_mcp_launcher import streamable_http as http_mod
        from urban_mcp_launcher.cli import ScratchStarter, Starter
        from urban_mcp_launcher.http_auth import LocalIssuer, Grants

        mcp_path = "/mcp"

        # ---- BASELINE Starter ----
        print("[stage] baseline Starter")
        base_issuer = LocalIssuer()
        base_tok = base_issuer.issue("analyst", "client-a",
                                     ["discovery", "projects:read"])
        base_grants = Grants(base_issuer.snapshot())
        base_factory = Starter
        base_ep = http_mod.Endpoint(base_factory, None, base_grants)
        base_server = await asyncio.start_server(
            base_ep.accept, "127.0.0.1", 0,
            ssl=server_ctx, limit=16384, backlog=32,
        )
        base_port = base_server.sockets[0].getsockname()[1]
        base_expiry = asyncio.ensure_future(base_ep.expire())
        try:
            status, _, data = await asyncio.to_thread(
                _https_request, base_port, client_ctx, "GET", "/readyz",
                _base_headers(base_tok), None
            )
            assert status == 200, f"baseline /readyz status {status}"
            body = json.loads(data)
            assert body.get("ready") is True, "baseline ready != true"
            assert body.get("qualified") is False, "baseline qualified != false"
            print("[ok] baseline /readyz 200 ready=true qualified=false")
        finally:
            base_server.close()
            base_expiry.cancel()
            await asyncio.gather(base_expiry, return_exceptions=True)
            await base_ep.close()
            await base_server.wait_closed()
        print("[ok] baseline stopped")

        # ---- CANDIDATE ScratchStarter ----
        print("[stage] candidate ScratchStarter")
        issuer = LocalIssuer()
        analyst_token = issuer.issue(
            "analyst", "client-a",
            ["discovery", "projects:read", "projects:write", "jobs:run"],
        )
        reader_token = issuer.issue(
            "reader", "client-b",
            ["discovery", "projects:read"],
        )
        grants = Grants(issuer.snapshot())

        ep = http_mod.Endpoint(ScratchStarter, None, grants)
        server = await asyncio.start_server(
            ep.accept, "127.0.0.1", 0,
            ssl=server_ctx, limit=16384, backlog=32,
        )
        port = server.sockets[0].getsockname()[1]
        expiry = asyncio.ensure_future(ep.expire())

        try:
            # 401 without token
            status, _, _ = await asyncio.to_thread(
                _https_request, port, client_ctx, "GET", "/readyz", {}, None
            )
            assert status == 401, f"expected 401 got {status}"
            print("[ok] unauthenticated /readyz => 401")

            # Analyst initialize
            body = _jrpc(1, "initialize", {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "staging-analyst", "version": "1.0"},
            })
            env, hdrs = await asyncio.to_thread(
                _rpc_post, port, client_ctx, mcp_path, analyst_token, None, body, 1
            )
            analyst_session = hdrs.get("mcp-session-id")
            assert analyst_session, "no analyst session id"
            print("[ok] analyst initialized session acquired")

            # notifications/initialized (no id, expect 202)
            notif = _jrpc_notif("notifications/initialized", {})
            h2 = _base_headers(analyst_token, analyst_session)
            status, _, _ = await asyncio.to_thread(
                _https_request, port, client_ctx, "POST", mcp_path, h2, notif
            )
            assert status == 202, f"notifications/initialized expected 202 got {status}"
            print("[ok] analyst notifications/initialized => 202")

            # Reader initialize
            rbody = _jrpc(1, "initialize", {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "staging-reader", "version": "1.0"},
            })
            renv, rhdrs = await asyncio.to_thread(
                _rpc_post, port, client_ctx, mcp_path, reader_token, None, rbody, 1
            )
            reader_session = rhdrs.get("mcp-session-id")
            assert reader_session, "no reader session id"
            rnotif = _jrpc_notif("notifications/initialized", {})
            rh = _base_headers(reader_token, reader_session)
            status, _, _ = await asyncio.to_thread(
                _https_request, port, client_ctx, "POST", mcp_path, rh, rnotif
            )
            assert status == 202, f"reader notifications/initialized expected 202"
            print("[ok] reader initialized")

            # create_project
            tc_body = _jrpc(2, "tools/call", {
                "name": "create_project",
                "arguments": {"name": "Study"},
            })
            env2, _ = await asyncio.to_thread(
                _rpc_post, port, client_ctx, mcp_path, analyst_token, analyst_session,
                tc_body, 2
            )
            sc = env2["result"]["structuredContent"]
            assert not env2["result"].get("isError"), "create_project isError"
            pid = sc["project"]["project_id"]
            print(f"[ok] create_project project_id obtained")

            # select_project
            sel_body = _jrpc(3, "tools/call", {
                "name": "select_project",
                "arguments": {"project_id": pid},
            })
            env3, _ = await asyncio.to_thread(
                _rpc_post, port, client_ctx, mcp_path, analyst_token, analyst_session,
                sel_body, 3
            )
            assert not env3["result"].get("isError"), "select_project isError"
            print("[ok] select_project succeeded")

            # run_load_calculation
            profile = {
                "start_utc": "2026-01-01T00:00:00Z",
                "unit": "W",
                "interval_minutes": 60,
                "series": {"a": [1000, 2000], "b": [2000, 0]},
            }
            calc_body = _jrpc(4, "tools/call", {
                "name": "run_load_calculation",
                "arguments": {"project_id": pid, "profile": profile},
            })
            env4, _ = await asyncio.to_thread(
                _rpc_post, port, client_ctx, mcp_path, analyst_token, analyst_session,
                calc_body, 4
            )
            sc4 = env4["result"]["structuredContent"]
            assert not env4["result"].get("isError"), "run_load_calculation isError"
            receipt = sc4.get("receipt", sc4)
            print("[ok] run_load_calculation completed")

            # resources/read
            rr_body = _jrpc(5, "resources/read", {"uri": receipt["uri"]})
            env5, _ = await asyncio.to_thread(
                _rpc_post, port, client_ctx, mcp_path, analyst_token, analyst_session,
                rr_body, 5
            )
            contents = env5["result"]["contents"][0]["text"]
            contents_bytes = contents.encode("utf-8")
            actual_hash = hashlib.sha256(contents_bytes).hexdigest()
            assert actual_hash == receipt["receipt_hash"], "receipt hash mismatch"
            payload = json.loads(contents)
            assert payload["energy_kwh"] == 5, f"energy_kwh {payload['energy_kwh']} != 5"
            assert payload["coincident_peak_kw"] == 3, \
                f"coincident_peak_kw {payload['coincident_peak_kw']} != 3"
            print("[ok] resources/read hash verified energy_kwh=5 coincident_peak_kw=3")

            # Export to analyst private dir (exclusive create)
            export_path = os.path.join(analyst_dir, "receipt.json")
            fd = os.open(export_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                os.write(fd, contents_bytes)
            finally:
                os.close(fd)
            with open(export_path, "rb") as fv:
                disk_bytes = fv.read()
            assert disk_bytes == contents_bytes, "disk export mismatch"
            print("[ok] exclusive export verified from disk")

            # Reader tries same URI: must get error envelope (not contents)
            rr2_body = _jrpc(6, "resources/read", {"uri": receipt["uri"]})
            rh2 = _base_headers(reader_token, reader_session)
            r_status, _, r_data = await asyncio.to_thread(
                _https_request, port, client_ctx, "POST", mcp_path, rh2, rr2_body
            )
            assert r_status == 200, f"reader resources/read status {r_status}"
            r_env = _extract_json(r_data)
            has_top_error = "error" in r_env
            has_is_error = r_env.get("result", {}).get("isError") is True
            has_contents = "contents" in r_env.get("result", {})
            assert has_top_error or has_is_error, "reader must receive error envelope"
            assert not has_contents, "reader must NOT receive contents"
            print("[ok] reader gets error envelope not contents")

            # Reader uses analyst session header -> 404
            rr3_body = _jrpc(7, "resources/read", {"uri": receipt["uri"]})
            rh3 = _base_headers(reader_token, analyst_session)
            r3_status, _, _ = await asyncio.to_thread(
                _https_request, port, client_ctx, "POST", mcp_path, rh3, rr3_body
            )
            assert r3_status == 404, f"reader+analyst session expected 404 got {r3_status}"
            print("[ok] reader with analyst session => 404")

            # DELETE sessions
            for tok, sid, label in [
                (analyst_token, analyst_session, "analyst"),
                (reader_token, reader_session, "reader"),
            ]:
                dh = {"Authorization": f"Bearer {tok}", "Mcp-Session-Id": sid}
                d_status, _, _ = await asyncio.to_thread(
                    _https_request, port, client_ctx, "DELETE", mcp_path, dh
                )
                assert d_status == 204, f"DELETE {label} expected 204 got {d_status}"
                print(f"[ok] DELETE {label} session => 204")

        finally:
            server.close()
            expiry.cancel()
            await asyncio.gather(expiry, return_exceptions=True)
            await ep.close()
            await server.wait_closed()
        print("[ok] candidate stopped")

        # ---- ROLLBACK: fresh baseline Starter with FRESH grants ----
        print("[stage] rollback fresh Starter")
        fresh_issuer = LocalIssuer()
        fresh_tok = fresh_issuer.issue("analyst", "client-a",
                                       ["discovery", "projects:read"])
        fresh_grants = Grants(fresh_issuer.snapshot())
        roll_ep = http_mod.Endpoint(Starter, None, fresh_grants)
        roll_server = await asyncio.start_server(
            roll_ep.accept, "127.0.0.1", 0,
            ssl=server_ctx, limit=16384, backlog=32,
        )
        roll_port = roll_server.sockets[0].getsockname()[1]
        roll_expiry = asyncio.ensure_future(roll_ep.expire())
        try:
            # Old candidate analyst_token rejected on fresh grants
            old_body = _jrpc(1, "initialize", {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "old", "version": "1"},
            })
            old_h = _base_headers(analyst_token)
            o_status, _, _ = await asyncio.to_thread(
                _https_request, roll_port, client_ctx, "POST", mcp_path, old_h, old_body
            )
            assert o_status == 401, f"old token expected 401 got {o_status}"
            print("[ok] old candidate token rejected 401 on fresh Starter")

            # Fresh token accepted
            fresh_body = _jrpc(1, "initialize", {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "fresh", "version": "1"},
            })
            fenv, fhdrs = await asyncio.to_thread(
                _rpc_post, roll_port, client_ctx, mcp_path, fresh_tok, None,
                fresh_body, 1
            )
            fresh_session = fhdrs.get("mcp-session-id")
            assert fresh_session, "no fresh session"
            fnotif = _jrpc_notif("notifications/initialized", {})
            fn_h = _base_headers(fresh_tok, fresh_session)
            fn_status, _, _ = await asyncio.to_thread(
                _https_request, roll_port, client_ctx, "POST", mcp_path, fn_h, fnotif
            )
            assert fn_status == 202
            print("[ok] fresh token accepted on rollback Starter")

            # tools/list: create_project must be absent
            tl_body = _jrpc(2, "tools/list", {})
            tl_env, _ = await asyncio.to_thread(
                _rpc_post, roll_port, client_ctx, mcp_path, fresh_tok, fresh_session,
                tl_body, 2
            )
            tools = tl_env["result"].get("tools", [])
            names = [t["name"] for t in tools]
            assert "create_project" not in names, \
                f"create_project must be absent in Starter, found: {names}"
            print(f"[ok] tools/list create_project absent in Starter")

            # DELETE fresh session
            dh = {"Authorization": f"Bearer {fresh_tok}", "Mcp-Session-Id": fresh_session}
            d_status, _, _ = await asyncio.to_thread(
                _https_request, roll_port, client_ctx, "DELETE", mcp_path, dh
            )
            assert d_status == 204
            print("[ok] fresh session deleted")

        finally:
            roll_server.close()
            roll_expiry.cancel()
            await asyncio.gather(roll_expiry, return_exceptions=True)
            await roll_ep.close()
            await roll_server.wait_closed()
        print("[ok] rollback complete")

    except Exception:
        ok = False
    finally:
        tmpdir_obj.cleanup()
        analyst_dir_obj.cleanup()

    if ok:
        print("[PASS] staging rehearsal complete")
    else:
        print("[FAIL] staging rehearsal failed", file=sys.stderr)
    return ok


def main() -> None:
    if not __debug__:
        sys.exit(1)
    try:
        result = asyncio.run(run_staging())
    except SystemExit:
        raise
    except Exception:
        sys.exit(1)
    if result is True:
        sys.exit(0)
    sys.exit(1)


if __name__ == "__main__":
    main()
