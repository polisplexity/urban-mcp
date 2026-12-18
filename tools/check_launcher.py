"""Exercise an actual wheel in a disposable environment with no source imports."""
import argparse
import asyncio
import csv
from contextlib import asynccontextmanager, closing
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
import secrets
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tomllib
from uuid import uuid4


RECORDER = None
GEO_ACTIVE = False


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def response_result(reply, pending_id):
    """The installation check allows exactly one outstanding request at a time."""
    require(isinstance(reply, dict) and reply.get("jsonrpc") == "2.0"
            and type(reply.get("id")) is int and reply["id"] == pending_id
            and isinstance(reply.get("result"), dict) and "error" not in reply and "method" not in reply,
            "Malformed or out-of-order MCP response")
    return reply["result"]


def answer(result):
    require(result.get("isError", False) is False and isinstance(result.get("structuredContent"), dict)
            and result["structuredContent"], "Expected a successful structured tool answer")
    return result["structuredContent"]


@asynccontextmanager
async def client_session(entry, env, version, work, *, timeout=10, line_limit=65536):
    proc = await asyncio.create_subprocess_exec(
        entry["command"], *entry["args"], cwd=work, env=env,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, limit=line_limit)
    serial = 0

    _session_obj = object()
    _profile = (
        "stdio-starter"
        if "--projects-root" not in entry["args"]
        else "stdio-geo"
        if GEO_ACTIVE
        else "stdio-projects"
    )

    async def rpc(method, **params):
        nonlocal serial
        message = dict(jsonrpc="2.0", method=method, params=params)
        if not method.startswith("notifications/"):
            serial += 1
            message["id"] = serial
        proc.stdin.write((json.dumps(message) + "\n").encode())
        await proc.stdin.drain()
        if "id" in message:
            reply_raw = await asyncio.wait_for(proc.stdout.readline(), timeout)
            reply = json.loads(reply_raw)
            if RECORDER is not None:
                RECORDER.observe(_profile, _session_obj, message, 200, reply_raw)
            return response_result(reply, serial)

    try:
        hello = await rpc("initialize", protocolVersion="2025-11-25", capabilities={},
                          clientInfo={"name": "wheel-check", "version": "1"})
        require(hello["serverInfo"]["version"] == version, "Server and CLI versions differ")
        await rpc("notifications/initialized")
        names = [tool["name"] for tool in (await rpc("tools/list"))["tools"]]
        yield rpc, names
    finally:
        proc.stdin.close()
        await asyncio.wait_for(proc.wait(), timeout)
    require(proc.returncode == 0, "Server exit failed")


def check_failure(reply, code):
    info = reply["_meta"]["org.polisplexity/error"]
    require(reply.get("isError") is True and "structuredContent" not in reply
            and info["code"] == code and info["next_action"] and info["automatic_retry"] is False
            and len(json.dumps(reply).encode()) <= 1024, "Invalid recovery guidance")


def http_fixture():
    """Independently provision disposable grants without importing source into the wheel."""
    audience = uuid4().urn
    tokens, records = {}, []
    for subject, scope in (("calc", "discovery jobs:run"), ("reader", "discovery projects:read"),
                           ("editor", "discovery projects:read projects:write"),
                           ("alice", "discovery projects:read projects:write jobs:run"),
                           ("bob",   "discovery projects:read projects:write jobs:run"),
                           ("expired", "discovery"), ("other", "discovery")):
        token = secrets.token_urlsafe(32)
        tokens[subject] = token
        records.append(dict(sha256=sha256(token.encode()).hexdigest(), iss="https://issuer.urban-mcp.invalid",
                            aud=uuid4().urn if subject == "other" else audience,
                            active=True, sub=subject, client_id="wheel-check", scope=scope,
                            exp=int(time.time()) + (-60 if subject == "expired" else 300)))
    return tokens, json.dumps(dict(audience=audience, grants=records)).encode()


async def check_http(python, entry, env, version, work, *, scratch=False):
    """Compare the installed launcher across real pipes and direct loopback sockets."""
    tokens, snapshot = http_fixture()
    extra = ["--scratch-projects"] if scratch else []
    # Invoke the CLI in the child interpreter to avoid orphaned wrapper processes on Windows.
    proc = await asyncio.create_subprocess_exec(
        python, "-I", "-B", "-c", "from urban_mcp_launcher.cli import main; raise SystemExit(main())",
        "serve-http", "--grants-stdin", *extra, cwd=work, env=env, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        proc.stdin.write(snapshot)
        await proc.stdin.drain()
        proc.stdin.close()
        url = (await asyncio.wait_for(proc.stdout.readline(), 10)).decode().strip()
        prefix = "http://127.0.0.1:"
        require(url.startswith(prefix) and url.endswith("/mcp"), "Unexpected HTTP bind")
        port = int(url[len(prefix):-4])
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}

        def exchange(method, message=None, _hdrs=None, path="/mcp"):
            with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as channel:
                body = json.dumps(message).encode() if message is not None else None
                _h = headers if _hdrs is None else _hdrs
                channel.request(method, path, body, _h)
                response = channel.getresponse()
                data = response.read()
                require(all(t.encode() not in data and t not in str(response.getheaders()) for t in tokens.values()),
                        "Credential in HTTP response")
                if RECORDER is not None:
                    _obs_profile = "http-scratch" if scratch else "http-starter"
                    _obs_session = _h.get("Mcp-Session-Id")
                    RECORDER.observe(_obs_profile, _obs_session, message, response.status, data)
                return response.status, response.getheader("Mcp-Session-Id"), data

        hello = dict(jsonrpc="2.0", id=0, method="initialize", params=dict(
            protocolVersion="2025-11-25", capabilities={}, clientInfo=dict(name="wheel-check", version="1")))
        for subject in (None, "expired", "other"):
            if subject:
                headers["Authorization"] = "Bearer " + tokens[subject]
            require(await asyncio.to_thread(exchange, "POST", hello) == (401, None, b""), "Invalid grant accepted")

        async def start(subject):
            headers.pop("Mcp-Session-Id", None)
            headers["Authorization"] = "Bearer " + tokens[subject]
            probes = [
                ("/healthz", {"alive": True}),
                ("/readyz", {"ready": True, "starter": "available", "qualified": False}),
            ]
            for path, expected in probes:
                status, sid, raw = await asyncio.to_thread(
                    exchange, "GET", None, dict(headers), path)
                require(status == 200,
                        "probe endpoint returned non-200")
                require(sid is None,
                        "probe must not set session header")
                require(json.loads(raw) == expected,
                        "probe response body mismatch")

            status, sid, raw = await asyncio.to_thread(exchange, "POST", hello)
            require(status == 200 and sid and response_result(json.loads(raw), 0)["serverInfo"]["version"] == version,
                    "HTTP initialization failed")
            headers.update({"Mcp-Session-Id": sid, "MCP-Protocol-Version": "2025-11-25"})
            initialized = dict(jsonrpc="2.0", method="notifications/initialized")
            require(await asyncio.to_thread(exchange, "POST", initialized) == (202, None, b""), "Handshake failed")

        if scratch:
            async def invoke(ident, name, expected, /, **arguments):
                msg = dict(jsonrpc="2.0", id=ident, method="tools/call", params=dict(name=name, arguments=arguments))
                status, _, raw = await asyncio.to_thread(exchange, "POST", msg)
                require(status == expected, "Unexpected HTTP scope decision")
                if status == 200:
                    return answer(response_result(json.loads(raw), ident))
                require(not raw, "Unexpected denial content")

            await start("reader")
            await invoke(1, "create_project", 403, name="Prohibited")
            await invoke(2, "starter_load_summary", 403)
            require((await invoke(3, "list_projects", 200))["projects"] == [], "Denied write changed state")
            require((await asyncio.to_thread(exchange, "DELETE"))[0] == 204, "Reader disconnect failed")
            await start("editor")
            created = (await invoke(1, "create_project", 200, name="Synthetic project"))["project"]
            await invoke(2, "select_project", 200, project_id=created["project_id"])
            listing = await invoke(3, "list_projects", 200)
            require(listing["projects"] == [created] and listing["selected_project_id"] == created["project_id"],
                    "Scoped project mismatch")
            await invoke(4, "starter_load_summary", 403)
            require((await asyncio.to_thread(exchange, "DELETE"))[0] == 204, "Editor disconnect failed")

            async def _post(hdrs, msg):
                return await asyncio.to_thread(exchange, "POST", msg, hdrs)

            async def _delete(hdrs):
                return await asyncio.to_thread(exchange, "DELETE", None, hdrs)

            async def _tool(hdrs, rid, tool_name, tool_args):
                st, _, raw = await _post(hdrs,
                    dict(jsonrpc="2.0", id=rid, method="tools/call",
                         params=dict(name=tool_name, arguments=tool_args)))
                require(st == 200, "expected HTTP 200 for tools/call")
                return response_result(json.loads(raw), rid)

            async def _read_uri(hdrs, rid, uri):
                st, _, raw = await _post(hdrs,
                    dict(jsonrpc="2.0", id=rid, method="resources/read",
                         params=dict(uri=uri)))
                require(st == 200, "expected HTTP 200 for resources/read")
                return response_result(json.loads(raw), rid)

            await start("alice")
            alice_hdrs = dict(headers)

            if RECORDER is not None:
                _list_id = 9001
                _list_msg = {"jsonrpc": "2.0", "id": _list_id, "method": "tools/list", "params": {}}
                status, _, raw = await asyncio.to_thread(exchange, "POST", _list_msg, alice_hdrs)
                require(status == 200, f"receipt tools/list status {status}")
                _list_result = response_result(json.loads(raw), _list_id)
                _list_names = [t["name"] for t in (_list_result.get("tools") or [])]
                require("urban_catalog" in _list_names, "receipt: urban_catalog not advertised")

                _call_id = 9002
                _call_msg = {
                    "jsonrpc": "2.0",
                    "id": _call_id,
                    "method": "tools/call",
                    "params": {"name": "urban_catalog", "arguments": {}},
                }
                status, _, raw = await asyncio.to_thread(exchange, "POST", _call_msg, alice_hdrs)
                require(status == 200, f"receipt urban_catalog status {status}")
                _call_result = response_result(json.loads(raw), _call_id)
                require(answer(_call_result), "receipt urban_catalog empty answer")

                _sl_id = 9003
                _sl_msg = {
                    "jsonrpc": "2.0",
                    "id": _sl_id,
                    "method": "tools/call",
                    "params": {"name": "starter_load_summary", "arguments": {}},
                }
                status, _, raw = await asyncio.to_thread(exchange, "POST", _sl_msg, alice_hdrs)
                require(status == 200, f"receipt starter_load_summary status {status}")
                _sl_result = response_result(json.loads(raw), _sl_id)
                _sl_ans = answer(_sl_result)
                require(_sl_ans, "receipt starter_load_summary empty answer")
                _sl_data = (
                    _sl_ans
                    if isinstance(_sl_ans, dict)
                    else (_sl_result.get("structuredContent") or {})
                )
                require(
                    _sl_data.get("energy_kwh") == 6.5,
                    f"receipt starter energy_kwh: {_sl_data.get('energy_kwh')!r}",
                )
                require(
                    _sl_data.get("coincident_peak_kw") == 8,
                    f"receipt coincident_peak_kw: {_sl_data.get('coincident_peak_kw')!r}",
                )
            await start("bob")
            bob_hdrs = dict(headers)

            async def _setup_user(hdrs):
                r1 = await _tool(hdrs, 1, "create_project", {"name": "Study"})
                sc = answer(r1)
                pid = sc["project"]["project_id"]
                await _tool(hdrs, 2, "select_project", {"project_id": pid})
                return pid

            alice_pid, bob_pid = await asyncio.gather(
                _setup_user(alice_hdrs), _setup_user(bob_hdrs))
            require(alice_pid != bob_pid, "project_ids must be distinct")

            async def _list_own(hdrs, own_pid):
                r = await _tool(hdrs, 3, "list_projects", {})
                sc = answer(r)
                ids = [p["project_id"] for p in sc["projects"]]
                require(own_pid in ids,  "own project must appear in list")
                require(len(ids) == 1,   "must see only own project")

            await asyncio.gather(_list_own(alice_hdrs, alice_pid),
                                 _list_own(bob_hdrs,   bob_pid))

            _profile = dict(start_utc="2026-01-01T00:00:00Z", unit="W",
                            interval_minutes=60,
                            series={"a": [1000, 2000], "b": [2000, 0]})

            async def _run_calc(hdrs, pid):
                r = await _tool(hdrs, 4, "run_load_calculation",
                                {"project_id": pid, "profile": _profile})
                sc = answer(r)
                receipt = sc["receipt"] if "receipt" in sc else sc
                for k in ("project_id", "run_id", "uri", "receipt_hash"):
                    require(k in receipt, "receipt missing key " + k)
                return receipt

            a_receipt, b_receipt = await asyncio.gather(
                _run_calc(alice_hdrs, alice_pid), _run_calc(bob_hdrs, bob_pid))

            async def _get_artifact(hdrs, pid, run_id):
                r = await _tool(hdrs, 5, "get_run_artifact",
                                {"project_id": pid, "run_id": run_id})
                sc = answer(r)
                return sc["artifact"]

            a_art, b_art = await asyncio.gather(
                _get_artifact(alice_hdrs, alice_pid, a_receipt["run_id"]),
                _get_artifact(bob_hdrs,   bob_pid,   b_receipt["run_id"]))

            for art in (a_art, b_art):
                require("energy_kwh"       in art, "artifact missing energy_kwh")
                require("coincident_peak_kw" in art, "artifact missing coincident_peak_kw")
                require(art["energy_kwh"]        == 5, "energy_kwh must equal 5")
                require(art["coincident_peak_kw"] == 3, "coincident_peak_kw must equal 3")

            async def _check_uri(hdrs, receipt, art):
                r = await _read_uri(hdrs, 6, receipt["uri"])
                text = r["contents"][0]["text"]
                parsed = json.loads(text)
                require(parsed == art, "URI resource must match artifact")
                require(sha256(text.encode()).hexdigest() == receipt["receipt_hash"],
                        "sha256 of resource text must match receipt_hash")

            await asyncio.gather(_check_uri(alice_hdrs, a_receipt, a_art),
                                 _check_uri(bob_hdrs,   b_receipt, b_art))

            async def _run_repeat(hdrs, pid):
                r = await _tool(hdrs, 7, "run_load_calculation",
                                {"project_id": pid, "profile": _profile})
                sc = answer(r)
                return (sc["receipt"] if "receipt" in sc else sc)["run_id"]

            a_run2, b_run2 = await asyncio.gather(
                _run_repeat(alice_hdrs, alice_pid), _run_repeat(bob_hdrs, bob_pid))
            require(a_run2 != a_receipt["run_id"], "repeated run must have distinct run_id")
            require(b_run2 != b_receipt["run_id"], "repeated run must have distinct run_id")

            async def _extra_field_denied(hdrs, pid):
                st, _, raw = await _post(hdrs,
                    dict(jsonrpc="2.0", id=8, method="tools/call",
                         params=dict(name="run_load_calculation",
                                     arguments={"project_id": pid,
                                                "profile": _profile,
                                                "extra": "bad"})))
                require(st == 200, "expected 200 even for arg error")
                res = json.loads(raw)
                result = response_result(res, 8)
                require(result.get("isError") is True, "extra field must be denied")

            await asyncio.gather(_extra_field_denied(alice_hdrs, alice_pid),
                                 _extra_field_denied(bob_hdrs,   bob_pid))

            async def _bob_cannot_access_alice(a_pid, a_run_id, a_uri):
                async def _denied_tool(rid, name, args):
                    st, _, raw = await _post(bob_hdrs,
                        dict(jsonrpc="2.0", id=rid, method="tools/call",
                             params=dict(name=name, arguments=args)))
                    require(st == 200, "expected 200")
                    res = response_result(json.loads(raw), rid)
                    require(res.get("isError") is True,
                            name + " must be denied for non-owner")

                await _denied_tool(9,  "select_project",    {"project_id": a_pid})
                await _denied_tool(16, "get_run_artifact",  {"project_id": bob_pid, "run_id": a_run_id})
                await _denied_tool(10, "get_run_artifact",
                                   {"project_id": a_pid, "run_id": a_run_id})
                await _denied_tool(11, "delete_run_artifact",
                                   {"project_id": a_pid, "run_id": a_run_id})
                await _denied_tool(12, "delete_run_artifact",
                                   {"project_id": bob_pid, "run_id": a_run_id})

                st_uri, _, raw_uri = await _post(bob_hdrs,
                    dict(jsonrpc="2.0", id=13, method="resources/read",
                         params=dict(uri=a_uri)))
                require(st_uri == 200, "expected 200 envelope")
                parsed_uri = json.loads(raw_uri)
                if "error" not in parsed_uri:
                    res_uri = response_result(parsed_uri, 13)
                    require(res_uri.get("isError") is True,
                            "URI read must be denied for non-owner")

                stolen_hdrs = dict(bob_hdrs)
                stolen_hdrs["Mcp-Session-Id"] = alice_hdrs["Mcp-Session-Id"]
                st_cancel, _, _ = await asyncio.to_thread(exchange, "POST",
                    dict(jsonrpc="2.0", method="notifications/cancelled",
                         params=dict(requestId=1)),
                    stolen_hdrs)
                require(st_cancel == 404, "stolen session must 404 on notifications")
                st_del, _, _ = await asyncio.to_thread(exchange, "DELETE",
                                                       None, stolen_hdrs)
                require(st_del == 404, "stolen session must 404 on DELETE")

            await _bob_cannot_access_alice(alice_pid, a_receipt["run_id"],
                                           a_receipt["uri"])

            a_art_check = await _get_artifact(alice_hdrs, alice_pid,
                                              a_receipt["run_id"])
            require(a_art_check == a_art, "Alice artifact must be unchanged")

            r_del = await _tool(alice_hdrs, 14, "delete_run_artifact",
                                {"project_id": alice_pid,
                                 "run_id": a_receipt["run_id"]})
            sc_del = answer(r_del)
            require(sc_del.get("deleted") is True, "delete must return deleted True")

            st_rd, _, raw_rd = await _post(alice_hdrs,
                dict(jsonrpc="2.0", id=15, method="tools/call",
                     params=dict(name="get_run_artifact",
                                 arguments={"project_id": alice_pid,
                                            "run_id": a_receipt["run_id"]})))
            require(st_rd == 200, "expected 200")
            res_rd = response_result(json.loads(raw_rd), 15)
            require(res_rd.get("isError") is True,
                    "deleted artifact must be denied on subsequent read")

            async def _poll(hdrs, pid, jid, timeout=10.0):
                loop = asyncio.get_running_loop()
                end = loop.time() + timeout
                while loop.time() < end:
                    r = answer(await _tool(hdrs, 110, "load_job_status",
                                          {"project_id": pid, "job_id": jid}))
                    if r["state"] in ("succeeded", "timed_out", "cancelled", "failed"):
                        return r
                    await asyncio.sleep(.01)
                raise TimeoutError(f"job {jid} did not reach terminal in {timeout}s")

            small_profile = dict(start_utc="2026-01-01T00:00:00Z", unit="W",
                                 interval_minutes=60,
                                 series={"a": [1000, 2000], "b": [0, 2000]})

            sub_a = answer(await _tool(alice_hdrs, 100, "submit_load_job",
                                       {"project_id": alice_pid, "request_id": "r1",
                                        "profile": small_profile, "site": "b",
                                        "timeout_ms": 30000}))
            require("job_id" in sub_a and sub_a["state"] in ("running", "succeeded"),
                    "submit_load_job must return job_id and valid state")
            jid_a = sub_a["job_id"]

            st_a = await _poll(alice_hdrs, alice_pid, jid_a)
            require(st_a["state"] == "succeeded", "small job alice must succeed")
            require(st_a["completed"] == 2 and st_a["total"] == 2,
                    "completed and total must both be 2")

            res_a = answer(await _tool(alice_hdrs, 101, "load_job_result",
                                       {"project_id": alice_pid, "job_id": jid_a}))
            require(abs(res_a["baseline_coincident_peak_kw"] - 4.0) < 0.001,
                    "baseline peak must be 4 kW")
            require(abs(res_a["best_coincident_peak_kw"] - 3.0) < 0.001,
                    "best peak must be 3 kW")
            require(res_a["best_shift"] == 1, "best shift must be 1")
            require(abs(res_a["best_shift_energy_kwh"] - 5.0) < 0.001,
                    "shift energy must be 5 kWh")

            idem = answer(await _tool(alice_hdrs, 102, "submit_load_job",
                                      {"project_id": alice_pid, "request_id": "r1",
                                       "profile": small_profile, "site": "b",
                                       "timeout_ms": 30000}))
            require(idem["job_id"] == jid_a, "idempotent resubmit must return same job_id")

            conflict = await _tool(alice_hdrs, 103, "submit_load_job",
                                   {"project_id": alice_pid, "request_id": "r1",
                                    "profile": dict(small_profile, timeout_ms=1),
                                    "site": "b", "timeout_ms": 20000})
            require(conflict.get("isError") is True,
                    "conflicting payload same key must be denied")

            sub_b = answer(await _tool(bob_hdrs, 104, "submit_load_job",
                                       {"project_id": bob_pid, "request_id": "r1",
                                        "profile": small_profile, "site": "b",
                                        "timeout_ms": 30000}))
            jid_b = sub_b["job_id"]
            require(jid_b != jid_a,
                    "concurrent equal-key on distinct sessions must yield distinct ids")
            await _poll(bob_hdrs, bob_pid, jid_b)

            denied_status = await _tool(bob_hdrs, 105, "load_job_status",
                                        {"project_id": alice_pid, "job_id": jid_a})
            require(denied_status.get("isError") is True,
                    "cross-user status must be denied")

            denied_result = await _tool(bob_hdrs, 106, "load_job_result",
                                        {"project_id": alice_pid, "job_id": jid_a})
            require(denied_result.get("isError") is True,
                    "cross-user result must be denied")

            denied_cancel = await _tool(bob_hdrs, 107, "cancel_load_job",
                                        {"project_id": alice_pid, "job_id": jid_a})
            require(denied_cancel.get("isError") is True,
                    "cross-user cancel must be denied")

            for rpc_id, tool_name in zip(
                range(140, 143),
                ["load_job_status", "load_job_result", "cancel_load_job"],
            ):
                cross = await _tool(
                    bob_hdrs,
                    rpc_id,
                    tool_name,
                    {"project_id": bob_pid, "job_id": jid_a},
                )
                require(
                    cross.get("isError") is True,
                    "cross-user job access must be rejected",
                )

            bad_site_profile = dict(small_profile)
            bad_site_profile["site"] = "a" * 25
            bad_site_result = await _tool(
                bob_hdrs,
                143,
                "submit_load_job",
                {
                    "project_id": bob_pid,
                    "request_id": "r_badsite_01",
                    "profile": bad_site_profile,
                    "site": "a" * 25,
                    "timeout_ms": 10000,
                },
            )
            require(
                bad_site_result.get("isError") is True,
                "submit_load_job must reject site longer than 24 characters",
            )

            large_series = {c: [i * 100 + j for j in range(672)]
                            for i, c in enumerate("abcdefgh")}
            large_profile = dict(start_utc="2026-01-01T00:00:00Z", unit="W",
                                 interval_minutes=15, series=large_series)

            sub_la, sub_lb = await asyncio.gather(
                _tool(alice_hdrs, 108, "submit_load_job",
                      {"project_id": alice_pid, "request_id": "large1",
                       "profile": large_profile, "site": "b", "timeout_ms": 30000}),
                _tool(bob_hdrs, 109, "submit_load_job",
                      {"project_id": bob_pid, "request_id": "large1",
                       "profile": large_profile, "site": "b", "timeout_ms": 30000}),
            )
            la = answer(sub_la)
            lb = answer(sub_lb)
            jid_la, jid_lb = la["job_id"], lb["job_id"]

            st_la_run = answer(await _tool(alice_hdrs, 110, "load_job_status",
                                           {"project_id": alice_pid, "job_id": jid_la}))
            st_lb_run = answer(await _tool(bob_hdrs, 111, "load_job_status",
                                           {"project_id": bob_pid, "job_id": jid_lb}))
            require(st_la_run["state"] == "running" and st_lb_run["state"] == "running",
                    "both large jobs must be running initially")
            require(st_la_run["total"] == 672 and st_lb_run["total"] == 672,
                    "total must equal number of offsets")

            can_la, can_lb = await asyncio.gather(
                _tool(alice_hdrs, 112, "cancel_load_job",
                      {"project_id": alice_pid, "job_id": jid_la}),
                _tool(bob_hdrs, 113, "cancel_load_job",
                      {"project_id": bob_pid, "job_id": jid_lb}),
            )
            require(answer(can_la)["state"] == "cancelled",
                    "alice large job must be cancelled")
            require(answer(can_lb)["state"] == "cancelled",
                    "bob large job must be cancelled")

            sub_to = answer(await _tool(alice_hdrs, 114, "submit_load_job",
                                        {"project_id": alice_pid, "request_id": "timeout1",
                                         "profile": large_profile, "site": "b",
                                         "timeout_ms": 1}))
            jid_to = sub_to["job_id"]
            st_to = await _poll(alice_hdrs, alice_pid, jid_to)
            require(st_to["state"] == "timed_out",
                    "1 ms budget on large profile must time out")

            st_a_close, _, _ = await _delete(alice_hdrs)
            require(st_a_close == 204, "Alice DELETE must be 204")

            b_art_after = await _get_artifact(bob_hdrs, bob_pid,
                                              b_receipt["run_id"])
            require(b_art_after == b_art, "Bob artifact must survive Alice close")

            st_b_close, _, _ = await _delete(bob_hdrs)
            require(st_b_close == 204, "Bob DELETE must be 204")

            await start("calc")
            calc_hdrs = dict(headers)
            await start("editor")
            editor_hdrs = dict(headers)
            await start("reader")
            reader_hdrs = dict(headers)

            denied_submit_calc = await _post(calc_hdrs,
                {"jsonrpc": "2.0", "id": 200, "method": "tools/call",
                 "params": {"name": "submit_load_job",
                            "arguments": {"project_id": alice_pid, "request_id": "x",
                                          "profile": small_profile, "site": "b",
                                          "timeout_ms": 1000}}})
            require(denied_submit_calc[0] == 403,
                    "submit without WRITE (calc_hdrs) must return HTTP 403")

            denied_submit_editor = await _post(editor_hdrs,
                {"jsonrpc": "2.0", "id": 201, "method": "tools/call",
                 "params": {"name": "submit_load_job",
                            "arguments": {"project_id": alice_pid, "request_id": "x",
                                          "profile": small_profile, "site": "b",
                                          "timeout_ms": 1000}}})
            require(denied_submit_editor[0] == 403,
                    "submit without RUN (editor_hdrs) must return HTTP 403")

            denied_status_calc = await _post(calc_hdrs,
                {"jsonrpc": "2.0", "id": 202, "method": "tools/call",
                 "params": {"name": "load_job_status",
                            "arguments": {"project_id": alice_pid,
                                          "job_id": jid_a}}})
            require(denied_status_calc[0] == 403,
                    "status without READ (calc_hdrs) must return HTTP 403")

            denied_cancel_reader = await _post(reader_hdrs,
                {"jsonrpc": "2.0", "id": 203, "method": "tools/call",
                 "params": {"name": "cancel_load_job",
                            "arguments": {"project_id": alice_pid,
                                          "job_id": jid_a}}})
            require(denied_cancel_reader[0] == 403,
                    "cancel without WRITE or RUN (reader_hdrs) must return HTTP 403")

            async def _scope_denied_run(hdrs, label):
                st, _, raw = await _post(hdrs,
                    dict(jsonrpc="2.0", id=20, method="tools/call",
                         params=dict(name="run_load_calculation",
                                     arguments={"project_id": "a" * 32,
                                                "profile": _profile})))
                require(st == 403, label + " run_load_calculation must be HTTP 403")

            async def _scope_denied_delete(hdrs, label):
                st, _, raw = await _post(hdrs,
                    dict(jsonrpc="2.0", id=21, method="tools/call",
                         params=dict(name="delete_run_artifact",
                                     arguments={"project_id": "a" * 32,
                                                "run_id":     "b" * 32})))
                require(st == 403, label + " delete_run_artifact must be HTTP 403")

            await asyncio.gather(
                _scope_denied_run(calc_hdrs,   "calc"),
                _scope_denied_run(editor_hdrs, "editor"),
                _scope_denied_delete(reader_hdrs, "reader"),
            )

            for h in (calc_hdrs, editor_hdrs, reader_hdrs):
                st_c, _, _ = await _delete(h)
                require(st_c == 204, "scope session DELETE must be 204")

            require(not list(Path(env["TMP"]).glob("urban-http-*")), "Temporary project survived DELETE")
            print("Passed HTTP project reads and writes, denied execution, unchanged state and cleanup.")
            return

        await start("calc")
        profile = dict(start_utc="2026-01-01T00:00:00Z", unit="W", interval_minutes=60,
                       series={"a": [1000, 2000], "b": [2000, 0]})
        checks = [(name, {}) for name in ("tools/list", "resources/list", "resources/templates/list", "prompts/list")]
        checks.extend([("tools/call", dict(name="urban_catalog", arguments={"query": "kW"})),
                       ("tools/call", dict(name="starter_load_summary", arguments={"profile": {}})),
                       ("tools/call", dict(name="starter_load_summary", arguments={"profile": profile}))])
        async with client_session(entry, env, version, work) as (rpc, _):
            for ident, (method, params) in enumerate(checks, 1):
                msg = dict(jsonrpc="2.0", id=ident, method=method, params=params)
                status, _, raw = await asyncio.to_thread(exchange, "POST", msg)
                result = response_result(json.loads(raw), ident)
                require(status == 200 and result == await rpc(method, **params), "HTTP and stdio replies differ")
                if params.get("arguments") == {"profile": {}}:
                    check_failure(result, "invalid_input")
        values = answer(result)
        require(values["coincident_peak_kw"] == 3 and values["energy_kwh"] == 5
                and values["synthetic_example"] is False, "Wrong HTTP calculation")
        require(await asyncio.to_thread(exchange, "DELETE") == (204, None, b""), "HTTP disconnect failed")
        require(await asyncio.to_thread(exchange, "POST", msg) == (404, None, b""), "Stale HTTP session")
        print("Passed local HTTP and stdio parity, corrected input, 3 kW peak, 5 kWh and session deletion.")
    finally:
        if proc.returncode is None:
            proc.terminate()
        await asyncio.wait_for(proc.wait(), 10)
        logs = await proc.stdout.read() + await proc.stderr.read()
        require(all(t.encode() not in logs for t in tokens.values()), "Credential in launcher output")


async def session(entry, env, version, work):
    async with client_session(entry, env, version, work) as (rpc, names):
        require(names == ["urban_catalog", "starter_load_summary"], "Unexpected starter tools")
        index = answer(await rpc("tools/call", name="urban_catalog", arguments={"query": "kW"}))
        require(index["tool_count"] == len(names) and "registry" in index["unavailable_modules"]
                and index["module_info"]["starter"]["kind"] == "example"
                and any(row["name"] == "starter_load_summary" and "profile" in row["input_units"]
                        for row in index["operations"]), "Starter discovery mismatch")
        sample = await rpc("tools/call", **index["module_info"]["starter"]["example"])
        values = answer(sample)
        require(values["synthetic_example"] is True and values["coincident_peak_kw"] == 8
                and values["energy_kwh"] == 6.5, "Unexpected sample result")
        profile = dict(start_utc="2026-01-01T00:00:00Z", unit="W", interval_minutes=60,
                       series={"a": [300, 150], "b": [400, 750, 300]})
        invalid = await rpc("tools/call", name="starter_load_summary", arguments={"profile": profile})
        check_failure(invalid, "invalid_input")
        require("equal length" in invalid["content"][0]["text"], "Lost safe series diagnostic")
        profile["series"]["b"].pop()
        request = dict(name="starter_load_summary", arguments={"profile": profile})
        values = answer(await rpc("tools/call", **request))
        require(values["synthetic_example"] is False and values["coincident_peak_kw"] == 0.9
                and values["energy_kwh"] == 1.6 and values["peak_utc"] == "2026-01-01T01:00:00Z",
                "Could not recover in the same session")
    return request, values


async def check_projects(entry, env, version, work):
    async with client_session(entry, env, version, work) as (rpc, names):
        require({"create_project", "list_projects", "select_project"} <= set(names), "Missing project tools")
        info = answer(await rpc("tools/call", name="urban_catalog", arguments={"module": "projects"}))
        require(info["modules"]["projects"]["server"]["version"] == version, "Incorrect project catalog")
        results = answer(await rpc("tools/call", name="urban_catalog",
                                   arguments={"module": "projects", "query": "create_project"}))
        require(any(row["name"] == "create_project" and row["effect"] == "may_write"
                    for row in results["operations"]), "Project write effect missing")
        first = answer(await rpc("tools/call", name="create_project", arguments={"name": "Río"}))
        require(first["selected_project_id"] is None, "Implicit selection on creation")
        pid = first["project"]["project_id"]
        chosen = answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        require(chosen["selected_project_id"] == pid, "Selection failed")
        require("check_analysis_readiness" in names, "Missing readiness tool without geo dependencies")
        view = answer(await rpc("tools/call", name="check_analysis_readiness", arguments={"project_id": pid}))
        issues = view["operations"]["transform_coordinates"]["blockers"]
        require(not view["available_layers"] and {"missing_runtime", "missing_data"} <= {b["code"] for b in issues}
                and not any(op["ready"] for op in view["operations"].values()), "Empty starter was ready")
        second = answer(await rpc("tools/call", name="create_project", arguments={"name": "Hill"}))
        require(second["selected_project_id"] == pid, "Creation switched project")
        bad = await rpc("tools/call", name="select_project", arguments={"project_id": "../inputs"})
        require(bad.get("isError") is True, "Invalid ID accepted")
        listing = answer(await rpc("tools/call", name="list_projects", arguments={}))
        require(listing["selected_project_id"] == pid and len(listing["projects"]) == 2,
                "Unexpected projects after failed selection")
    async with client_session(entry, env, version, work) as (rpc, _):
        reopened = answer(await rpc("tools/call", name="list_projects", arguments={}))
        require(reopened["selected_project_id"] is None and reopened["projects"] == listing["projects"],
                "Restart changed metadata or inherited a selection")
        check_failure(await rpc("tools/call", name="check_analysis_readiness", arguments={"project_id": pid}),
                      "project_not_selected")
        again = answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        require(again == chosen, "Reopened project differs")
    print("Passed project creation, selection, invalid ID recovery and restart.")


async def check_boundaries(entry, env, version, work, storage):
    async with client_session(entry, env, version, work) as (rpc, names):
        require("set_study_area" in names, "Missing geo extra")
        listing = answer(await rpc("tools/call", name="list_projects", arguments={}))
        pid = listing["projects"][0]["project_id"]
        answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))

        async def assign(**kwargs):
            return await rpc("tools/call", name="set_study_area", arguments={"project_id": pid, **kwargs})

        west = dict(name="Valley", source_id="Synthetic west", crs="EPSG:4326", units="degree",
                    geometry=dict(type="Polygon", coordinates=[[[-75, 45], [-74, 45], [-75, 46], [-75, 45]]]))
        east = dict(name="Valley", source_id="Synthetic east", municipal_code="002", crs="EPSG:32633", units="m",
                    geometry=dict(type="Polygon", coordinates=[[[500000, 5100000], [500100, 5100000],
                                                               [500000, 5100100], [500000, 5100000]]]))
        first = answer(await assign(boundary=west))["study_area"]
        project = storage / pid
        initial = project / "prepared/study-areas/00000001/area.json"
        saved = initial.read_bytes()
        (project / "inputs/boundaries.json").write_text(json.dumps([west, east]), encoding="utf8")
        missing = {k: v for k, v in west.items() if k != "crs"}
        empty = dict(west, geometry=dict(type="Polygon", coordinates=[]))
        for invalid in ({"name": "Valley"}, {"boundary": missing}, {"boundary": empty}):
            require((await assign(**invalid)).get("isError") is True, "Invalid study area accepted")
        second = answer(await assign(municipal_code="002"))["study_area"]
        require(second["revision"] == 2 and first["boundary_sha256"] != second["boundary_sha256"]
                and second["source_id"] == east["source_id"] and initial.read_bytes() == saved,
                "Unexpected boundary history")
    async with client_session(entry, env, version, work) as (rpc, _):
        reopened = answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        require(reopened["study_area"] == second, "Restart lost the latest boundary")
    print("Passed direct polygon, ambiguous selector, invalid geometry, missing CRS, code lookup and reopen.")


async def check_datasets(entry, env, version, work, storage, python):
    async with client_session(entry, env, version, work) as (rpc, names):
        require({"import_dataset", "list_project_layers"} <= set(names), "Missing layer tools")
        projects = answer(await rpc("tools/call", name="list_projects", arguments={}))
        project = {"project_id": projects["projects"][0]["project_id"]}
        answer(await rpc("tools/call", name="select_project", arguments=project))
        staging = storage / project["project_id"] / "inputs" / "staging"
        staging.mkdir()
        absent = dict(project, dataset_id="absent", filename="absent.geojson", source_id="Synthetic", license="MIT")
        check_failure(await rpc("tools/call", name="import_dataset", arguments=absent), "missing_data")
        (staging / "a.csv").write_bytes("x,y,tag\n1,2,Río\n3,4,\n".encode())
        feature = dict(type="Feature", geometry=dict(type="Point", coordinates=[1, 2]), properties={"tag": None})
        (staging / "b.geojson").write_bytes(json.dumps(dict(type="FeatureCollection", features=[feature])).encode())
        fixture = """
import numpy as np
from pyogrio import raw
import shapely, sys
for layer in ('west', 'east'):
    raw.write(sys.argv[1], shapely.to_wkb(shapely.points([[1, 2]])), [np.array([None], dtype=object)],
              ['tag'], layer=layer, driver='GPKG', geometry_type='Point', crs='EPSG:4326')
"""
        subprocess.run([python, "-I", "-c", fixture, staging / "c.gpkg"], env=env, cwd=work, check=True, timeout=30)
        receipts = []
        for filename, options, count in (
            ("a.csv", {"coordinates": dict(x="x", y="y", crs="EPSG:4326")}, 2),
            ("b.geojson", {}, 1), ("c.gpkg", {"layer": "east"}, 1)
        ):
            args = dict(project, dataset_id=filename[0], filename=filename, source_id="Synthetic", license="Example")
            if options:
                bad = await rpc("tools/call", name="import_dataset", arguments=args)
                require(bad.get("isError") is True, "Missing coordinate mapping or ambiguous layer accepted")
            result = answer(await rpc("tools/call", name="import_dataset", arguments={**args, **options}))
            receipt = result["layer"]
            require(receipt["row_count"] == count and receipt["fields"][-1]["missing"] == 1
                    and receipt["sha256"] == sha256((staging / filename).read_bytes()).hexdigest(),
                    "Unexpected layer summary")
            receipts.append(receipt)
            (staging / filename).unlink()
    async with client_session(entry, env, version, work) as (rpc, _):
        answer(await rpc("tools/call", name="select_project", arguments=project))
        result = answer(await rpc("tools/call", name="list_project_layers", arguments=project))
        require(result["layers"] == receipts and result["next_offset"] is None, "Reopened layers differ")
    print("Passed CSV, GeoJSON and GeoPackage import, required mappings, layer selection and restart.")


async def check_coordinates(entry, env, version, work, storage):
    async with client_session(entry, env, version, work) as (rpc, names):
        require({"validate_dataset", "transform_coordinates"} <= set(names), "Missing coordinate tools")
        projects = answer(await rpc("tools/call", name="list_projects", arguments={}))
        pid = projects["projects"][0]["project_id"]
        answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        source = storage / pid / "inputs/datasets/ds-a/source.csv"
        initial = source.read_bytes()
        args = dict(project_id=pid, dataset_id="a", axis_order="xy", x_unit="degree", y_unit="degree")
        request = dict(args, target_crs="EPSG:32631", target_unit="m")
        check = dict(project_id=pid, operation="transform_coordinates",
                     arguments={k: v for k, v in request.items() if k != "project_id"})

        async def readiness():
            view = answer(await rpc("tools/call", name="check_analysis_readiness", arguments=check))
            return view["operations"]["transform_coordinates"]

        blocked = await readiness()
        require(not blocked["ready"] and "unsupported_geography" in {b["code"] for b in blocked["blockers"]},
                "Distant study area was ready")
        failed = await rpc("tools/call", name="transform_coordinates", arguments=request)
        check_failure(failed, "unsupported_region")
        require(failed.get("isError") is True and "outside" in failed["content"][0]["text"].lower(),
                "Previous distant study area should block conversion")
        area = dict(name="Synthetic survey", source_id="Synthetic", crs="EPSG:4326", units="degree",
                    geometry=dict(type="Polygon", coordinates=[[[0, 1], [5, 1], [5, 5], [0, 5], [0, 1]]]))
        answer(await rpc("tools/call", name="set_study_area", arguments=dict(project_id=pid, boundary=area)))
        checked = answer(await rpc("tools/call", name="validate_dataset", arguments=args))["validation"]
        require(checked["extent_xy"] == [1, 2, 3, 4] and not checked["planar_measurements_allowed"],
                "Geographic degrees approved for planar measurements")
        invalid = await rpc("tools/call", name="transform_coordinates", arguments=dict(request, target_crs="EPSG:999999"))
        require(invalid.get("isError") is True, "Unknown CRS accepted")
        ready = await readiness()
        require(ready["ready"] and not (storage / pid / "prepared/coordinates").exists(),
                "Preflight failed or wrote a result")
        receipt = answer(await rpc("tools/call", **ready["next_call"]))["receipt"]
        # Native PROJ UTM 31N reference in metres, 1 mm absolute tolerance per component.
        expected = [277539.363387, 221196.538750, 500000.0, 442127.390253]
        extent = receipt["result"]["extent_xy"]
        require(receipt["result"]["planar_measurements_allowed"] and
                all(abs(a - b) <= 0.001 for a, b in zip(expected, extent, strict=True)), "UTM extent differs")
        output = storage / pid / receipt["output"]
        require(source.read_bytes() == initial and receipt["origin"]["source_sha256"] == sha256(initial).hexdigest()
                and receipt["output_sha256"] == sha256(output.read_bytes()).hexdigest(), "Coordinate digest mismatch")
    async with client_session(entry, env, version, work) as (rpc, _):
        answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        args["conversion_id"] = receipt["conversion_id"]
        reread = answer(await rpc("tools/call", name="validate_dataset", arguments=args))
        require(reread["receipt"] == receipt, "Reopened conversion differs")
    print("Passed study exclusion, explicit UTM projection within 1 mm, source preservation and receipt reopen.")
    return args


async def check_exports(entry, env, version, work, storage, request):
    import base64

    pid = request["project_id"]
    source = storage / pid / "inputs/datasets/ds-a/source.csv"
    initial = source.read_bytes()
    manifests = []
    async with client_session(entry, env, version, work) as (rpc, names):
        require({"export_results", "read_result_page"} <= set(names), "Missing export tools")
        answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        for fmt in ("gpkg", "geojson", "csv"):
            args = dict(request, format=fmt, attribution="Synthetic survey · Río", fields=["tag"])
            if fmt == "geojson":
                failed = await rpc("tools/call", name="export_results", arguments=args)
                require(failed.get("isError") is True, "Projected GeoJSON accepted without conversion")
                args["to_wgs84"] = True
            result = answer(await rpc("tools/call", name="export_results", arguments=args))
            manifest = result["manifest"]
            output = storage / pid / manifest["output"]
            require(sha256(output.read_bytes()).hexdigest() == manifest["output_sha256"]
                    and sha256((output.parent / "manifest.json").read_bytes()).hexdigest() == result["manifest_sha256"]
                    and manifest["origin"]["source_sha256"] == sha256(initial).hexdigest(), "Export hashes differ")
            manifests.append(manifest)
    async with client_session(entry, env, version, work) as (rpc, _):
        answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        for manifest in manifests:
            query = dict(project_id=pid, dataset_id="a", export_id=manifest["export_id"])
            for index in (0, 1):
                part = dict(query, offset=index, limit=1)
                page = answer(await rpc("tools/call", name="read_result_page", arguments=part))["page"]
                require(page["rows"][0]["tag"] == ("Río" if index == 0 else None)
                        and page["next_offset"] == (1 if index == 0 else None), "Unexpected export row")
            digest, offset = sha256(), 0
            while offset is not None:
                part = dict(query, offset=offset, mode="bytes")
                page = answer(await rpc("tools/call", name="read_result_page", arguments=part))["page"]
                digest.update(base64.b64decode(page["base64"], validate=True))
                offset = page["next_offset"]
            require(digest.hexdigest() == manifest["output_sha256"], "Incomplete file transfer")
        try:
            source.write_bytes(initial + b" ")
            stale = await rpc("tools/call", name="read_result_page", arguments=query)
            require(stale.get("isError") is True, "Changed source did not invalidate export")
        finally:
            source.write_bytes(initial)
    print("Passed GeoPackage, GeoJSON and CSV exports, restart, UTF-8 rows, binary pages and stale rejection.")


async def check_rasters(entry, env, version, work, storage, python):
    async with client_session(entry, env, version, work) as (rpc, names):
        require({"import_raster", "crop_raster"} <= set(names),
                "Missing GeoTIFF tools. Check rasterio.warp and libexpat.so.1 on Linux.")
        projects = answer(await rpc("tools/call", name="list_projects", arguments={}))
        pid = projects["projects"][0]["project_id"]
        answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        file = storage / pid / "inputs/staging/classes.tif"
        fixture = """
import numpy as np
import rasterio, sys
from rasterio.transform import from_origin
with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
    with rasterio.open(sys.argv[1], "w", driver="GTiff", width=4, height=3, count=1, dtype="uint8",
                       transform=from_origin(500000, 2000000, 30, 30), crs="EPSG:32614", nodata=255) as dst:
        dst.write(np.array([[0,1,2,3], [255,1,0,2], [1,5,0,4]], dtype="uint8"), 1)
        dst.write_mask(np.array([[0,1,1,1], [1,1,1,0], [1,1,1,1]], dtype=bool))
"""
        subprocess.run([python, "-I", "-c", fixture, file], env=env, cwd=work, check=True, timeout=30)
        args = dict(project_id=pid, dataset_id="cover")
        request = dict(args, filename=file.name, source_id="Synthetic v1", license="Example",
                       bands=[dict(role="cover", semantics="categorical")])
        layer = answer(await rpc("tools/call", name="import_raster", arguments=request))["layer"]
        band = layer["bands"][0]
        require(layer["sha256"] == sha256(file.read_bytes()).hexdigest() and band["valid_pixels"] == 9
                and band["valid_zero_pixels"] == 2 and band["missing_pixels"] == 3, "Unexpected raster counts")
        file.unlink()
    async with client_session(entry, env, version, work) as (rpc, _):
        answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        layers = answer(await rpc("tools/call", name="list_project_layers", arguments={"project_id": pid}))
        require(layer in layers["layers"], "Reopened raster schema differs")
        window = dict(args, band=1, col=1, row=1, width=3, height=2)
        resize = dict(window, out_width=6, out_height=4)
        for invalid in (resize, dict(resize, method="bilinear")):
            bad = await rpc("tools/call", name="crop_raster", arguments=invalid)
            require(bad.get("isError") is True, "Implicit or interpolated class resampling succeeded")
        params = {k: v for k, v in window.items() if k != "project_id"}
        check = dict(project_id=pid, operation="crop_raster", arguments=dict(params, method="none"))
        policy = storage / pid / "inputs/use-restrictions.json"
        policy.write_bytes(json.dumps(dict(schema_version=1, deny={"cover": ["crop_raster"]})).encode())
        view = answer(await rpc("tools/call", name="check_analysis_readiness", arguments=check))
        blocked = await rpc("tools/call", name="crop_raster", arguments=dict(window, method="none"))
        check_failure(blocked, "restricted")
        require(view["operations"]["crop_raster"]["blockers"][0]["code"] == "use_restriction"
                and blocked.get("isError") and "operator" in blocked["content"][0]["text"],
                "Restricted crop did not explain the block")
        policy.unlink()
        view = answer(await rpc("tools/call", name="check_analysis_readiness", arguments=check))
        require(view["operations"]["crop_raster"]["ready"] and not (storage / pid / "prepared/rasters").exists(),
                "Crop preflight failed or wrote a result")
        for options, factor in ((dict(window, method="none"), 1), (dict(resize, method="nearest"), 4)):
            receipt = answer(await rpc("tools/call", name="crop_raster", arguments=options))["receipt"]
            output = storage / pid / receipt["output"]
            result = receipt["result"]
            counts = {"0": 2 * factor, "1": factor, "4": factor, "5": factor}
            require(receipt["output_sha256"] == sha256(output.read_bytes()).hexdigest()
                    and result["pixel_count"] == 6 * factor and result["bands"][0]["missing_pixels"] == factor
                    and result["bands"][0]["class_counts"] == counts, "Raster read-back or class IDs differ")
    print("Passed GeoTIFF restart, aligned crop, validity mask, class counts and explicit nearest resizing.")
    print("Passed empty, blocked and ready project checks, operator restrictions and actual follow-up calls.")


async def check_discovery(entry, env, version, work, storage):
    async with client_session(entry, env, version, work) as (rpc, names):
        require("discover_data_sources" in names, "Missing source discovery")
        listing = answer(await rpc("tools/call", name="list_projects", arguments={}))
        for project, country, name, code, x, y in zip(
                listing["projects"], ("MX", "CA"), ("León", "Synthetic North"), ("11020", "007"),
                (-101.69, -75), (21.12, 45), strict=True):
            pid = project["project_id"]
            answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
            ring = [[x, y], [x + 0.01, y], [x, y + 0.01], [x, y]]
            area = dict(name=name, municipal_code=code, source_id="Synthetic triangle", crs="EPSG:4326",
                        units="degree", geometry=dict(type="Polygon", coordinates=[ring]))
            saved = answer(await rpc("tools/call", name="set_study_area",
                                     arguments=dict(project_id=pid, boundary=area)))["study_area"]
            args = dict(project_id=pid, country_code=country)
            result = answer(await rpc("tools/call", name="discover_data_sources", arguments=args))
            require(result["record_sha256"] == saved["record_sha256"] and result["municipal_code"] == code
                    and all(not c["admitted"] and not c["downloaded"] for c in result["candidates"]),
                    "Discovery should return leads for the current study only")
            if country == "MX":
                require(result["mx_selector"] == {"state": "11", "municipality": "020"}
                        and len(result["candidates"]) == 6, "Unexpected León search scope")
            else:
                require("no_builtin_national_catalog" in result["gaps"] and len(result["candidates"]) == 2,
                        "Missing national catalog was not reported")
                manifest = dict(schema_version=1, country_code=country, record_sha256=saved["record_sha256"],
                                sources=[dict(source_id="local-bus", provider="Synthetic town", title="Stops")])
                (storage / pid / "inputs/sources.json").write_bytes(json.dumps(manifest).encode())
                updated = answer(await rpc("tools/call", name="discover_data_sources", arguments=args))
                row = updated["candidates"][-1]
                require(row["source_id"] == "local-bus" and row["license"] is None and not row["admitted"],
                        "Expected an unverified operator lead with unknown rights")
    print("Passed offline source discovery for León 11020 and a synthetic town with a supplied directory.")


async def check_downloads(entry, env, version, work, storage):
    name = "download_open_data"
    async with client_session(entry, env, version, work) as (rpc, names):
        require(name in names, "Missing download tool")
        listing = answer(await rpc("tools/call", name="list_projects", arguments={}))
        pid = listing["projects"][0]["project_id"]
        area = answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))["study_area"]
        require(area["municipal_code"] == "11020", "Unexpected fixture")
        inputs = storage / pid / "inputs"
        folder = inputs / "downloads"
        folder.mkdir()
        lock = folder / "boundary.json"
        source = folder / "boundary.bin"
        ring = [[-101.69, 21.12], [-101.68, 21.12], [-101.69, 21.13], [-101.69, 21.12]]
        feature = dict(type="Feature", geometry=dict(type="Polygon", coordinates=[ring]),
                       properties={"edition": "synthetic1"})
        old = json.dumps(dict(type="FeatureCollection", features=[feature])).encode()
        new = old.replace(b"synthetic1", b"synthetic2")

        def approve(data):
            row = dict(schema_version=1, country_code="MX", asset="boundary", transport="local",
                       license="INEGI free use", record_sha256=area["record_sha256"],
                       bytes=len(data), sha256=sha256(data).hexdigest())
            lock.write_bytes(json.dumps(row).encode())

        args = dict(project_id=pid, asset="boundary")
        approve(old)
        source.write_bytes(old)
        first = answer(await rpc("tools/call", name=name, arguments=dict(args, mode="fetch", transport="local")))
        refresh = dict(args, mode="refresh", transport="local")
        for wrong in (new, old[:-1]):
            source.write_bytes(wrong)
            rejected = await rpc("tools/call", name=name, arguments=refresh)
            require(rejected.get("isError"), "Accepted changed or incomplete response")
        approve(new)
        source.write_bytes(new)
        second = answer(await rpc("tools/call", name=name, arguments=refresh))
        require(first["snapshot_id"] != second["snapshot_id"], "Lost old version")
        source.unlink()
        lock.unlink()
    async with client_session(entry, env, version, work) as (rpc, _):
        answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        for result, data in ((first, old), (second, new)):
            replay = dict(args, mode="replay", snapshot_id=result["snapshot_id"])
            verified = answer(await rpc("tools/call", name=name, arguments=replay))
            require(not verified["network_used"] and verified["receipt"] == result["receipt"]
                    and (inputs / "staging" / verified["restored_file"]).read_bytes() == data,
                    "Replay did not recover exact locked data")
        request = dict(project_id=pid, dataset_id="recovered", filename=verified["restored_file"],
                       source_id="Synthetic polygon v2", license="Example only")
        layer = answer(await rpc("tools/call", name="import_dataset", arguments=request))["layer"]
        require(layer["row_count"] == 1 and layer["sha256"] == second["receipt"]["sha256"],
                "Restored GeoJSON did not match the separately imported polygon")
    print("Passed locked acquisition, drift and truncation rejection, refresh, replay and GeoJSON import.")
    if RECORDER is not None:
        return (pid, second["snapshot_id"], second["receipt"], new)


async def check_gis_workflow(rpc, storage):
    """Exercise both localized resources against an isolated synthetic project."""
    prompt = "project_gis_export"
    require(prompt in {p["name"] for p in (await rpc("prompts/list"))["prompts"]}, "Missing GIS prompt")
    uris = {r["uri"] for r in (await rpc("resources/list"))["resources"]}
    examples = []
    for lang in ("en", "es"):
        uri = "urban://projects/gis-export/" + lang
        require(uri in uris, "Missing workflow resource")
        item, = (await rpc("resources/read", uri=uri))["contents"]
        require(item["uri"] == uri and item["mimeType"] == "application/json", "Unexpected resource")
        example = json.loads(item["text"])["example"]
        require(example.pop("question") and example.pop("answer") and example["synthetic"], "Unlabeled example")
        examples.append(example)
    require(examples[0] == examples[1], "Examples disagree")
    sample = examples[0]

    async def tool(operation, /, **args):
        return answer(await rpc("tools/call", name=operation, arguments=args))

    pid = (await tool("create_project", name="Synthetic districts"))["project"]["project_id"]
    await tool("select_project", project_id=pid)
    project = storage / pid
    stage = project / "inputs/staging"
    stage.mkdir()

    async def guide(lang, **args):
        params = dict(language=lang, project_id=pid, goal="inventory", **args)
        message, = (await rpc("prompts/get", name=prompt, arguments=params))["messages"]
        return message["content"]["text"]

    def box(west, east):
        return dict(type="Polygon", coordinates=[[[west, 44], [east, 44], [east, 46], [west, 46], [west, 44]]])

    require("set_study_area" in await guide("es"), "Ambiguous study was accepted")
    area = dict(name="Synthetic valley", source_id="Synthetic study", crs="EPSG:4326", units="degree",
                geometry=box(-76, -74))
    study = (await tool("set_study_area", project_id=pid, boundary=area))["study_area"]
    revision = str(study["revision"])
    zones = [dict(type="Feature", geometry=box(w, w + 1), properties=dict(zone=k, people=n))
             for k, w, n in [("01", -76, "4000"), ("02", -75, None)]]
    points = ("x,y,key,kind,access\n-75.8,45,A,school,open\n-75.7,45,B,school,\n-74.2,45,C,school,closed\n"
              "-74.3,45,D,school,open\n-75.1,45,D,school,open\n-74.1,45,E,shop,open\n")
    files = {"sites.csv": points, "zones.geojson": json.dumps(dict(type="FeatureCollection", features=zones))}
    for file, data in files.items():
        require("import_dataset" in await guide("en", study_revision=revision), "Missing layer accepted")
        (stage / file).write_bytes(data.encode())
        params = dict(coordinates=dict(x="x", y="y", crs="EPSG:4326")) if file.endswith(".csv") else {}
        await tool("import_dataset", project_id=pid, dataset_id=file.split(".")[0], filename=file,
                   source_id="Synthetic districts", license="Example only", **params)
    for lang in ("en", "es"):
        plan = await guide(lang, study_revision=revision)
        require(all(name in plan for name in ("list_project_layers", "check_analysis_readiness", "service_inventory",
                                              "export_results", "read_result_page")), "Incomplete guidance")
    layers = await tool("list_project_layers", project_id=pid)
    hashes = {row["dataset_id"]: row["sha256"] for row in layers["layers"]}
    require(hashes == {k.split(".")[0]: sha256(v.encode()).hexdigest() for k, v in files.items()}
            and layers["next_offset"] is None, "Unexpected imported data")
    calls = []
    for name in ("service_inventory", "export_results"):
        args = sample[name]
        view = await tool("check_analysis_readiness", project_id=pid, operation=name, arguments=args)
        operation = view["operations"][name]
        require(operation["ready"] and operation["next_call"] == dict(name=name, arguments=dict(project_id=pid, **args)),
                "Unexpected preflight")
        calls.append(operation["next_call"])
    require(not any((project / "outputs").iterdir()), "Preview wrote an output")
    counts, vector = [answer(await rpc("tools/call", **call)) for call in calls]
    report = counts["report"]
    expected = sample["expected"]
    require(counts["next_offset"] is None and len(counts["service_audit"]) == 6
            and report["summary"]["duplicate_rows"] == expected["duplicate_rows"] == 2, "Invalid audit")
    require(counts["rows"] == [
        dict(district_id="01", registered=2, population=4000, unknown_access=1, per_10000=5),
        dict(district_id="02", registered=1, population=None, unknown_access=0, per_10000=None)
    ], "Wrong school totals")
    for key in ("registered", "unknown_access", "per_10000"):
        require({r["district_id"]: r[key] for r in counts["rows"]} == expected[key], "Incorrect example")
    bundle = report["export"]
    folder = project / bundle["directory"]
    for file, key in (("results.csv", "rows"), ("services.csv", "service_audit")):
        data = (folder / file).read_bytes()
        rows = [{k: "" if v is None else str(v) for k, v in row.items()} for row in counts[key]]
        require(sha256(data).hexdigest() == bundle["sha256"][file]
                and list(csv.DictReader(data.decode().splitlines())) == rows, "CSV differs from MCP")
    receipt = (folder / "manifest.json").read_bytes()
    require(sha256(receipt).hexdigest() == bundle["manifest_sha256"]
            and json.loads(receipt) == dict({k: v for k, v in report.items() if k != "export"}, sha256=bundle["sha256"]),
            "Inventory receipt mismatch")

    manifest = vector["manifest"]
    file = project / manifest["output"]
    receipt = (file.parent / "manifest.json").read_bytes()
    require(json.loads(receipt) == manifest and sha256(receipt).hexdigest() == vector["manifest_sha256"]
            and sha256(file.read_bytes()).hexdigest() == manifest["output_sha256"], "GIS receipt mismatch")
    require(manifest["origin"]["study_sha256"] == study["record_sha256"] == report["study_sha256"]
            and manifest["origin"]["source_sha256"] == hashes["zones"]
            and {s["dataset_id"]: s["sha256"] for s in report["sources"]} == hashes, "Different sources")
    features = json.loads(file.read_bytes())["features"]
    require(len(features) == manifest["row_count"] == 2 and manifest["crs"] == expected["crs"] == "EPSG:4326",
            "Wrong export extent or count")
    for i, feature in enumerate(features):
        page = (await tool("read_result_page", project_id=pid, dataset_id="zones",
                           export_id=manifest["export_id"], offset=i, limit=1))["page"]
        props = dict(source_row=i + 1, zone=counts["rows"][i]["district_id"])
        ring = zones[i]["geometry"]["coordinates"][0]
        wkt = "POLYGON ((" + ", ".join(f"{x} {y}" for x, y in ring) + "))"
        require(feature["geometry"] == zones[i]["geometry"] and feature["properties"] == props
                and page["rows"] == [dict(props, geometry_wkt=wkt)] and page["next_offset"] == (1 if i == 0 else None)
                and page["output_sha256"] == manifest["output_sha256"], "Reopened district mismatch")


async def check_services(entry, env, version, work, storage):
    async with client_session(entry, env, version, work) as (rpc, names):
        require({"service_inventory", "nearest_service"} <= set(names), "Missing service tools")
        listing = answer(await rpc("tools/call", name="list_projects", arguments={}))
        pid = listing["projects"][1]["project_id"]
        answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        stage = storage / pid / "inputs/staging"
        stage.mkdir(exist_ok=True)
        ring = [[-76, 44], [-74, 44], [-74, 46], [-76, 46], [-76, 44]]
        area = dict(name="Synthetic valley", source_id="Example", crs="EPSG:4326", units="degree",
                    geometry=dict(type="Polygon", coordinates=[ring]))
        answer(await rpc("tools/call", name="set_study_area", arguments=dict(project_id=pid, boundary=area)))
        zone = dict(type="Feature", geometry=area["geometry"], properties=dict(zone="01", people=4000))
        files = {"zones.geojson": json.dumps(dict(type="FeatureCollection", features=[zone])),
                 "homes.csv": "x,y,home\n-75,45,001\n",
                 "sites.csv": "x,y,key,kind,access\n-75,45,A,school,\n-75.1,45,B,school,open\n"
                              "-75.2,45,C,school,open\n-75.3,45,C,school,open\n-75.4,45,D,shop,open\n"}
        for filename, text in files.items():
            (stage / filename).write_bytes(text.encode())
            request = dict(project_id=pid, dataset_id=filename.split(".")[0], filename=filename,
                           source_id="Synthetic geography", license="Example only")
            if filename.endswith(".csv"):
                request["coordinates"] = dict(x="x", y="y", crs="EPSG:4326")
            answer(await rpc("tools/call", name="import_dataset", arguments=request))
        common = dict(dataset_id="sites", category_field="kind", category="school",
                      service_id_field="key", access_field="access")
        count = dict(common, districts_id="zones", district_id_field="zone", population_field="people",
                     export_csv=True)
        nearest = dict(common, origins_id="homes", origin_id_field="home", distance_crs="EPSG:32618",
                       access_policy="all_registered")
        for name, params in (("service_inventory", count), ("nearest_service", nearest)):
            check = dict(project_id=pid, operation=name, arguments=params)
            view = answer(await rpc("tools/call", name="check_analysis_readiness", arguments=check))
            ready = view["operations"][name]
            require(ready["ready"], "Service preflight blocked")
            result = answer(await rpc("tools/call", **ready["next_call"]))
            row = result["rows"][0]
            if name == "service_inventory":
                require(row["registered"] == 2 and row["per_10000"] == 5 and row["unknown_access"] == 1
                        and result["report"]["summary"]["duplicate_rows"] == 2, "Manual count differs")
                export = result["report"]["export"]
                data = (storage / pid / export["directory"] / "results.csv").read_bytes()
                require(sha256(data).hexdigest() == export["sha256"]["results.csv"], "Service export mismatch")
            else:
                require(row["service_id"] == "A" and row["distance_m"] == 0 and row["access"] == "unknown",
                        "Nearest registration differs")
                args = dict(nearest, project_id=pid, access_policy="open_only")
                open_row = answer(await rpc("tools/call", name=name, arguments=args))["rows"][0]
                require(open_row["service_id"] == "B" and 7800 < open_row["distance_m"] < 8000,
                        "Nearest open registration differs")
    print("Passed service counts, CSV export, duplicate handling and UTM nearest with both access policies.")


async def check_land_cover(entry, env, version, work, storage):
    async with client_session(entry, env, version, work) as (rpc, names):
        require("land_cover" in names, "Missing project land cover")
        listing = answer(await rpc("tools/call", name="list_projects", arguments={}))
        pid = listing["projects"][0]["project_id"]
        answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
        kinds = ["tree", "water", "other", "other", "other", "other_vegetation"]
        classes = [dict(code=i, label=f"Class {i}", kind=kind, color=color)
                   for i, (kind, color) in enumerate(zip(kinds, ["#008800", "#0044ff", "#ddddaa",
                                                               "#ff6600", "#cc5544", "#88cc33"], strict=True))]
        params = dict(dataset_id="cover", band=1, vintage="Synthetic 2020", classes=classes, export_map=True)
        for left, expected in [(500000, [2, 3, 1, 1, 1, 1]), (500060, [2, 0, 1, 1, 1, 0])]:
            ring = [[left, 1999910], [500120, 1999910], [500120, 2000000], [left, 2000000], [left, 1999910]]
            area = dict(name="Synthetic grid", source_id="Example", crs="EPSG:32614", units="m",
                        geometry=dict(type="Polygon", coordinates=[ring]))
            answer(await rpc("tools/call", name="set_study_area", arguments=dict(project_id=pid, boundary=area)))
            check = dict(project_id=pid, operation="land_cover", arguments=params)
            ready = answer(await rpc("tools/call", name="check_analysis_readiness", arguments=check))
            result = answer(await rpc("tools/call", **ready["operations"]["land_cover"]["next_call"]))
            total = result["total"]
            require([row["pixels"] for row in total["classes"]] == expected
                    and total["valid_area_m2"] == sum(expected) * 900, "Boundary count or area mismatch")
            export = result["report"]["export"]
            data = (storage / pid / export["directory"] / "cover.tif").read_bytes()
            require(sha256(data).hexdigest() == export["sha256"]["cover.tif"], "Land cover export mismatch")
    print("Passed classified land cover on two study boundaries, area checks and map digests.")


def clean_environment(root):
    """Keep platform essentials and isolate user settings, caches and temporary files."""
    home = root / "empty home"
    home.mkdir()
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT") if key in os.environ}
    env.update(PATH=os.defpath, PYTHONNOUSERSITE="1", PIP_CONFIG_FILE=os.devnull)
    for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR"):
        env[key] = str(home)
    return env


def check(wheel, root, geo_wheels=None):
    require(wheel.is_file() and wheel.suffix == ".whl", "Expected a local wheel file")
    env = clean_environment(root)
    work = root / "operator data"
    work.mkdir()
    marker = work / "study.json"
    marker.write_bytes(b'{"example":true}')
    expected = {marker: marker.read_bytes()}
    prefix = root / "clean environment"
    subprocess.run([sys.executable, "-I", "-m", "venv", prefix], cwd=work, env=env, check=True, timeout=90)
    scripts = prefix / ("Scripts" if os.name == "nt" else "bin")
    python = scripts / ("python.exe" if os.name == "nt" else "python")
    command = scripts / ("urban-mcp.exe" if os.name == "nt" else "urban-mcp")

    def run(*args, data=None):
        return subprocess.check_output(args, input=data, cwd=work, env=env, timeout=90).decode().strip()

    def pip(*args):
        run(python, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-cache-dir", *args)

    def preserved():
        require(set(work.iterdir()) == set(expected) and all(path.read_bytes() == data
                for path, data in expected.items()), "Operator workspace changed")

    pip("install", "--no-index", "--no-deps", wheel)
    version = run(command, "version").split()[1]
    require(run(command, "--version") == "urban-mcp " + version, "Version mismatch")
    require(json.loads(run(command, "doctor", "--json"))["ok"], "Starter check failed")
    for client, parse, table in (("codex", tomllib.loads, "mcp_servers"), ("json", json.loads, "mcpServers")):
        preview = run(command, "setup", "--client", client, "--dry-run")
        require(preview == run(command, "setup", "--client", client), "Preview differs from settings")
        entry = parse(preview)[table]["urban_mcp"]
        require(Path(entry["command"]) == command and entry["args"] == ["serve"] and "env" not in entry,
                "Unexpected starter command")
        request, values = asyncio.run(session(entry, env, version, work))
        preserved()
        output = work / f"{client} demand.json"
        result = run(command, "call", "--output", output.name, data=json.dumps(request).encode())
        require(output.is_file() and not output.is_symlink(), "Missing export file")
        exported = output.read_bytes()
        require(json.loads(exported) == answer(json.loads(result)) == values, "Export differs from live answer")
        expected[output] = exported
        preserved()
        print(f"Passed {client} launch, starter operation, recovery and JSON export.")
    asyncio.run(check_http(python, entry, env, version, work))
    asyncio.run(check_http(python, entry, env, version, work, scratch=True))
    preserved()
    storage = root / "project storage"
    storage.mkdir()
    settings = run(command, "--projects-root", storage, "setup", "--client", "json")
    project_entry = json.loads(settings)["mcpServers"]["urban_mcp"]
    require(Path(project_entry["command"]) == command
            and project_entry["args"] == ["--projects-root", str(storage), "serve"], "Unexpected project command")
    asyncio.run(check_projects(project_entry, env, version, work))
    import shutil
    backup = root / "backup-storage"
    restored_dir = root / "restore-storage"
    shutil.copytree(storage, backup, symlinks=False)
    shutil.copytree(backup, restored_dir, symlinks=False)

    def sha256_tree(base):
        import hashlib
        result = {}
        for f in sorted(base.rglob("*")):
            if f.is_file():
                h = hashlib.sha256(f.read_bytes()).hexdigest()
                result[f.relative_to(base).as_posix()] = h
        return result

    orig_hashes = sha256_tree(storage)
    rest_hashes = sha256_tree(restored_dir)
    require(orig_hashes == rest_hashes, "backup/restore digest mismatch")

    orig_dirs = sorted(p.relative_to(storage).as_posix()
                       for p in storage.rglob("*") if p.is_dir())
    rest_dirs = sorted(p.relative_to(restored_dir).as_posix()
                       for p in restored_dir.rglob("*") if p.is_dir())
    require(orig_dirs == rest_dirs, "backup/restore directory list mismatch")

    setup_out = run(command, "--projects-root", str(restored_dir),
                    "setup", "--client", "json")
    mcp_config = json.loads(setup_out)["mcpServers"]["urban_mcp"]
    require(isinstance(mcp_config, dict), "setup json must contain urban_mcp key")

    require(Path(mcp_config["command"]) == command, "Wrong executable")
    require(mcp_config["args"] == ["--projects-root", str(restored_dir), "serve"], "Wrong restore path")

    async def verify_restored():
        async with client_session(project_entry, env, version, work) as (rpc, _):
            original = answer(await rpc("tools/call", name="list_projects", arguments={}))
        async with client_session(mcp_config, env, version, work) as (rpc, _):
            listing = answer(await rpc("tools/call", name="list_projects", arguments={}))
            require(listing["selected_project_id"] is None, "selected_project_id not None on open")
            require(original["selected_project_id"] is None, "original selected_project_id not None")
            require(listing["projects"] == original["projects"], "Project lists differ")
            require(len(listing["projects"]) == 2, "Expected exactly two projects")
            ids = [p["project_id"] for p in listing["projects"]]
            require(len(set(ids)) == 2, "project_id values not distinct")
            pid = listing["projects"][0]["project_id"]
            chosen = answer(await rpc("tools/call", name="select_project", arguments={"project_id": pid}))
            require(chosen["selected_project_id"] == pid, "Selection failed")
            relisted = answer(await rpc("tools/call", name="list_projects", arguments={}))
            require(relisted["selected_project_id"] == pid, "selected_project_id not retained after selection")

    asyncio.run(verify_restored())
    require(sha256_tree(storage) == orig_hashes, "Original changed")
    print("Passed restored project reopen, metadata and selection.")

    absent = subprocess.run(
        [command, "--runtime", str(root / "absent-runtime"), "doctor", "--json"],
        env=env, cwd=work, capture_output=True, timeout=30)
    require(absent.returncode == 2, "missing runtime must exit 2")
    combined = absent.stdout + absent.stderr
    for sensitive in [str(root), str(storage), str(restored_dir)]:
        require(sensitive.encode() not in combined,
                "missing runtime output must not reflect sensitive paths")

    if geo_wheels is not None:
        require(geo_wheels.is_dir(), "Expected a local directory of geo dependency wheels")
        pip("install", "--no-index", "--only-binary=:all:", "--find-links", geo_wheels, f"{wheel}[geo]")
        global GEO_ACTIVE
        if RECORDER is not None:
            GEO_ACTIVE = True
        asyncio.run(check_boundaries(project_entry, env, version, work, storage))
        asyncio.run(check_datasets(project_entry, env, version, work, storage, python))
        request = asyncio.run(check_coordinates(project_entry, env, version, work, storage))
        asyncio.run(check_exports(project_entry, env, version, work, storage, request))
        asyncio.run(check_rasters(project_entry, env, version, work, storage, python))
        asyncio.run(check_discovery(project_entry, env, version, work, storage))
        replay_fixture = asyncio.run(check_downloads(project_entry, env, version, work, storage))

        if RECORDER is not None:
            # ----------------------------------------------------------------
            # Phase A: exercise geo tools in the MAIN venv
            # ----------------------------------------------------------------

            async def _run_geo_trials():
                async with client_session(project_entry, env, version, work) as (rpc, names):
                    async def _call(name, arguments):
                        raw_resp = await rpc("tools/call", name=name,
                                             arguments=arguments)
                        return answer(raw_resp)

                    catalog = await _call("urban_catalog", {})
                    require(catalog, "urban_catalog must return nonempty result")

                    summary = await _call("starter_load_summary", {})
                    require(
                        summary.get("energy_kwh") == 6.5,
                        "starter_load_summary energy_kwh must be 6.5",
                    )
                    require(
                        summary.get("coincident_peak_kw") == 8,
                        "starter_load_summary coincident_peak_kw must be 8",
                    )

            asyncio.run(_run_geo_trials())

            # ----------------------------------------------------------------
            # Phase B: disposable second venv WITHOUT geo
            # ----------------------------------------------------------------
            prefix = root / "offline"
            subprocess.run(
                [sys.executable, "-I", "-m", "venv", str(prefix)],
                env=env, cwd=work, timeout=90, check=True,
            )
            if sys.platform == "win32":
                second_py = prefix / "Scripts" / "python.exe"
                second_cli = prefix / "Scripts" / "urban-mcp.exe"
            else:
                second_py = prefix / "bin" / "python"
                second_cli = prefix / "bin" / "urban-mcp"

            subprocess.run(
                [
                    str(second_py), "-I", "-m", "pip",
                    "--isolated", "--disable-pip-version-check",
                    "--no-cache-dir", "install",
                    "--no-index", "--no-deps",
                    str(wheel),
                ],
                cwd=work, env=env, check=True, timeout=120,
            )

            try:
                GEO_ACTIVE = False
                _nogeo_entry = {
                    "command": str(second_cli),
                    "args": ["--projects-root", str(storage), "serve"],
                }

                # Unpack replay_fixture produced by check_downloads
                _rpid, snapshot_id, expected_receipt, expected_bytes = replay_fixture

                async def _run_nogeo_trials():
                    async with client_session(_nogeo_entry, env, version, work) as (rpc, names):
                        require("set_study_area" not in names,
                                "set_study_area must not appear without geo")

                        async def _ncall(name, arguments):
                            raw_resp = await rpc("tools/call", name=name,
                                                 arguments=arguments)
                            return answer(raw_resp)

                        # Check starter result in no-geo environment
                        nogeo_summary = await _ncall("starter_load_summary", {})
                        require(
                            nogeo_summary.get("energy_kwh") == 6.5,
                            "starter_load_summary energy_kwh must be 6.5 (no-geo env)",
                        )
                        require(
                            nogeo_summary.get("coincident_peak_kw") == 8,
                            "starter_load_summary coincident_peak_kw must be 8 (no-geo env)",
                        )

                        await _ncall("select_project",
                                     {"project_id": _rpid})

                        disc = await _ncall(
                            "discover_data_sources",
                            {"project_id": _rpid, "country_code": "MX"},
                        )
                        require(
                            disc.get("municipal_code") == "11020",
                            "discover_data_sources municipal_code must be 11020",
                        )

                        dl = await _ncall(
                            "download_open_data",
                            {
                                "project_id": _rpid,
                                "asset": "boundary",
                                "mode": "replay",
                                "snapshot_id": snapshot_id,
                            },
                        )
                        require(
                            dl.get("network_used") is False,
                            "replay must not use network",
                        )
                        require(
                            dl.get("receipt") == expected_receipt,
                            "replay receipt must match fixture",
                        )
                        restored_path = (
                            storage / _rpid / "inputs" / "staging"
                            / dl["restored_file"]
                        )
                        require(
                            restored_path.read_bytes() == expected_bytes,
                            "restored bytes must match fixture",
                        )

                asyncio.run(_run_nogeo_trials())

            finally:
                GEO_ACTIVE = True

        asyncio.run(check_services(project_entry, env, version, work, storage))
        asyncio.run(check_land_cover(project_entry, env, version, work, storage))
        isolated = root / "workflow"
        isolated.mkdir()
        entry = json.loads(run(command, "--projects-root", isolated, "setup", "--client", "json"))["mcpServers"]["urban_mcp"]

        async def workflow_session():
            async with client_session(entry, env, version, work) as (rpc, _):
                await check_gis_workflow(rpc, isolated)

        asyncio.run(workflow_session())
        print("Passed bilingual GIS workflow, two districts, reopened GeoJSON, counts, audit and receipts.")
    manifests = {path: path.read_bytes() for path in storage.glob("*/project.json")}
    require(len(manifests) == 2, "Project metadata missing")
    pip("install", "--upgrade", "--force-reinstall", "--no-index", "--no-deps", wheel)
    preserved()
    require(json.loads(run(command, "doctor", "--json"))["ok"], "Replacement failed")
    pip("uninstall", "-y", "urban-mcp")
    require(all(path.read_bytes() == data for path, data in manifests.items()), "Uninstall changed project metadata")
    require(not command.exists(), "Launcher still installed")
    require(run(python, "-I", "-c", "import importlib.util;print(importlib.util.find_spec('urban_mcp_launcher'))")
            == "None", "Package still installed")
    preserved()
    print(f"Passed {version} install, doctor, stdio, recovery, replacement, uninstall and workspace checks.")
    print(f"sha256 {sha256(wheel.read_bytes()).hexdigest()}  {wheel.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--work", type=Path, help="Existing parent for the temporary install")
    parser.add_argument("--geo-wheels", type=Path, help="Also test GIS imports, operations and exports with local binary wheels")
    parser.add_argument("--receipts", type=Path, default=None,
                        help="Write operation receipt JSON to this path")
    args = parser.parse_args()

    if args.receipts is not None:
        import sys as _sys
        _script_dir = Path(__file__).resolve().parent
        if str(_script_dir) not in _sys.path:
            _sys.path.insert(0, str(_script_dir))
        from operation_receipts import Recorder
        RECORDER = Recorder(args.wheel.resolve())

    with tempfile.TemporaryDirectory(dir=args.work, prefix="wheel check ") as folder:
        check(
            args.wheel.resolve(strict=True),
            Path(folder).resolve(),
            args.geo_wheels.resolve(strict=True) if args.geo_wheels else None,
        )

    if args.receipts is not None and RECORDER is not None:
        RECORDER.save(args.receipts.resolve())
