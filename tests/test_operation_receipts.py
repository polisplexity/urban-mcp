# tests/test_operation_receipts.py
import hashlib, json, sys, tempfile, threading, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.operation_receipts import Recorder


def _make_wheel(tmp: Path) -> Path:
    w = tmp / "fake.whl"
    w.write_bytes(b"PKfake")
    return w


def _list_resp(names: list[str], req_id=1) -> bytes:
    tools = [{"name": n, "description": "", "inputSchema": {}} for n in names]
    return json.dumps({"jsonrpc": "2.0", "id": req_id,
                       "result": {"tools": tools}}).encode()


def _call_resp(req_id=2) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": req_id,
                       "result": {"content": [{"type": "text", "text": "ok"}]}
                       }).encode()


def _err_resp(req_id=2) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": req_id,
                       "error": {"code": -1, "message": "fail"}}).encode()


def _list_msg(req_id=1):
    return {"method": "tools/list", "id": req_id, "params": {}}


def _call_msg(name="my_tool", req_id=2):
    return {"method": "tools/call", "id": req_id,
            "params": {"name": name, "arguments": {"SECRET": "MARKER"}}}


class TestRecorder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.wheel = _make_wheel(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    # --- listing ---
    def test_missing_list_raises_at_save(self):
        r = Recorder(self.wheel)
        sess = object()
        r.observe("p1", sess, _call_msg(), 200, _call_resp())
        with self.assertRaises(ValueError):
            r.save(self.root / "out.json")

    def test_duplicate_names_in_list_raise(self):
        r = Recorder(self.wheel)
        with self.assertRaises(ValueError):
            r.observe("p1", object(), _list_msg(),
                      200, _list_resp(["tool_a", "tool_a"]))

    def test_drift_raises(self):
        r = Recorder(self.wheel)
        r.observe("p1", object(), _list_msg(), 200, _list_resp(["tool_a"]))
        with self.assertRaises(ValueError):
            r.observe("p1", object(), _list_msg(),
                      200, _list_resp(["tool_b"]))

    def test_no_profiles_raises(self):
        r = Recorder(self.wheel)
        with self.assertRaises(ValueError):
            r.save(self.root / "out.json")

    # --- unadvertised ---
    def test_unadvertised_successful_tool_raises(self):
        r = Recorder(self.wheel)
        r.observe("p1", object(), _list_msg(), 200, _list_resp(["other"]))
        r.observe("p1", object(), _call_msg("my_tool"), 200, _call_resp())
        with self.assertRaises(ValueError):
            r.save(self.root / "out.json")

    # --- malformed response ---
    def test_malformed_body_raises(self):
        r = Recorder(self.wheel)
        with self.assertRaises(ValueError):
            r.observe("p1", object(), _call_msg(), 200, b"not json")

    def test_id_mismatch_raises(self):
        r = Recorder(self.wheel)
        resp = json.dumps({"jsonrpc": "2.0", "id": 999,
                           "result": {"content": [{"type": "text", "text": "x"}]}
                           }).encode()
        with self.assertRaises(ValueError):
            r.observe("p1", object(), _call_msg(req_id=2), 200, resp)

    # --- changed wheel ---
    def test_changed_wheel_raises_at_save(self):
        r = Recorder(self.wheel)
        r.observe("p1", object(), _list_msg(), 200, _list_resp(["my_tool"]))
        r.observe("p1", object(), _call_msg(), 200, _call_resp())
        self.wheel.write_bytes(b"PKmodified")
        with self.assertRaises(ValueError):
            r.save(self.root / "out.json")

    # --- exclusive save ---
    def test_exclusive_save(self):
        r = Recorder(self.wheel)
        r.observe("p1", object(), _list_msg(), 200, _list_resp(["my_tool"]))
        r.observe("p1", object(), _call_msg(), 200, _call_resp())
        out = self.root / "sub" / "out.json"
        r.save(out)
        with self.assertRaises(FileExistsError):
            r.save(out)

    # --- rejection and recovery ---
    def test_rejection_counts(self):
        r = Recorder(self.wheel)
        sess = object()
        r.observe("p1", sess, _list_msg(), 200, _list_resp(["my_tool"]))
        r.observe("p1", sess, _call_msg(), 400, b"bad request")
        r.observe("p1", sess, _call_msg(), 400, b"bad request")
        out = self.root / "out.json"
        r.save(out)
        doc = json.loads(out.read_text())
        ops = doc["profiles"]["p1"]["operations"]
        self.assertEqual(ops[0]["rejected"], 2)
        self.assertEqual(ops[0]["ok"], 0)
        self.assertEqual(ops[0]["recovered"], 0)

    def test_recovery_only_on_original_session(self):
        r = Recorder(self.wheel)
        sess1 = object()
        sess2 = object()
        r.observe("p1", sess1, _list_msg(), 200, _list_resp(["my_tool"]))
        # rejection on sess1
        r.observe("p1", sess1, _call_msg(), 400, b"bad")
        # success on sess2 — no recovery
        r.observe("p1", sess2, _call_msg(), 200, _call_resp())
        # success on sess1 — recovery
        r.observe("p1", sess1, _call_msg(), 200, _call_resp())
        out = self.root / "out.json"
        r.save(out)
        ops = json.loads(out.read_text())["profiles"]["p1"]["operations"]
        rec = ops[0]
        self.assertEqual(rec["ok"], 2)
        self.assertEqual(rec["rejected"], 1)
        self.assertEqual(rec["recovered"], 1)

    # --- redaction: SECRET marker must not appear in saved JSON ---
    def test_redaction_no_secrets_in_output(self):
        r = Recorder(self.wheel)
        sess = "SESSION_OPAQUE_KEY"
        r.observe("p1", sess, _list_msg(), 200, _list_resp(["my_tool"]))
        r.observe("p1", sess, _call_msg(), 200, _call_resp())
        out = self.root / "out.json"
        r.save(out)
        raw = out.read_text()
        self.assertNotIn("SECRET", raw)
        self.assertNotIn("MARKER", raw)
        self.assertNotIn("SESSION_OPAQUE_KEY", raw)

    def test_uri_scheme_only_stored(self):
        r = Recorder(self.wheel)
        msg = {"method": "resources/read", "id": 3,
               "params": {"uri": "urban://private/path/to/data"}}
        resp = json.dumps({"jsonrpc": "2.0", "id": 3,
                           "result": {"contents": [{"text": "x"}]}}).encode()
        r.observe("p1", object(), _list_msg(), 200, _list_resp(["x"]))
        r.observe("p1", object(), msg, 200, resp)
        out = self.root / "out.json"
        r.save(out)
        raw = out.read_text()
        self.assertNotIn("private", raw)
        self.assertNotIn("path", raw)
        self.assertIn('"urban"', raw)

    def test_schema_version_and_shape(self):
        r = Recorder(self.wheel)
        r.observe("p1", object(), _list_msg(), 200, _list_resp(["my_tool"]))
        r.observe("p1", object(), _call_msg(), 200, _call_resp())
        out = self.root / "out.json"
        r.save(out)
        doc = json.loads(out.read_text())
        self.assertEqual(doc["schema_version"], 1)
        self.assertIn("wheel_sha256", doc)
        self.assertIn("python", doc)
        self.assertIn("system", doc)
        self.assertIn("machine", doc)
        self.assertIn("p1", doc["profiles"])
        self.assertEqual(doc["profiles"]["p1"]["advertised"], ["my_tool"])


class TestRecorderDefectCoverage(unittest.TestCase):
    """Covers defects found in Urban-MCP #121 review."""

    # ------------------------------------------------------------------
    # Setup helpers
    # ------------------------------------------------------------------

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.wheel = _make_wheel(self.tmp)

    def tearDown(self):
        self._tmp.cleanup()

    def _rec(self):
        return Recorder(self.wheel)

    # ------------------------------------------------------------------
    # 1. tools/list duplicate name in single response → fail closed
    # ------------------------------------------------------------------

    def test_duplicate_name_in_listing_raises(self):
        r = self._rec()
        sess = object()
        raw = json.dumps({
            "jsonrpc": "2.0", "id": 1,
            "result": {"tools": [
                {"name": "alpha", "description": "", "inputSchema": {}},
                {"name": "alpha", "description": "", "inputSchema": {}},
            ]},
        }).encode()
        with self.assertRaises(ValueError):
            r.observe("p", sess, _list_msg(1), 200, raw)

    # ------------------------------------------------------------------
    # 2. Tool listing drift between two calls → fail closed
    # ------------------------------------------------------------------

    def test_listing_drift_raises(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(1), 200, _list_resp(["alpha"], 1))
        with self.assertRaises(ValueError):
            r.observe("p", sess, _list_msg(2), 200, _list_resp(["beta"], 2))

    # ------------------------------------------------------------------
    # 3. 200 with non-JSON body → fail closed
    # ------------------------------------------------------------------

    def test_200_non_json_raises(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        with self.assertRaises(ValueError):
            r.observe("p", sess, _call_msg("t"), 200, b"<html>not json</html>")

    # ------------------------------------------------------------------
    # 4. 200 response with both result and error → fail closed
    # ------------------------------------------------------------------

    def test_result_and_error_simultaneously_raises(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        raw = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"content": []},
            "error": {"code": -1, "message": "x"},
        }).encode()
        with self.assertRaises(ValueError):
            r.observe("p", sess, _call_msg("t"), 200, raw)

    # ------------------------------------------------------------------
    # 5. 200 response with neither result nor error → fail closed
    # ------------------------------------------------------------------

    def test_neither_result_nor_error_raises(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        raw = json.dumps({"jsonrpc": "2.0", "id": 2}).encode()
        with self.assertRaises(ValueError):
            r.observe("p", sess, _call_msg("t"), 200, raw)

    # ------------------------------------------------------------------
    # 6. id is boolean → fail closed
    # ------------------------------------------------------------------

    def test_boolean_id_raises(self):
        r = self._rec()
        sess = object()
        raw = json.dumps({
            "jsonrpc": "2.0", "id": True,
            "result": {"tools": []},
        }).encode()
        with self.assertRaises(ValueError):
            r.observe("p", sess, _list_msg(), 200, raw)

    # ------------------------------------------------------------------
    # 7. 400 rejection is counted, no ValueError
    # ------------------------------------------------------------------

    def test_400_counts_as_rejection(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        # 400 rejection on a call
        r.observe("p", sess, _call_msg("t"), 400, b"bad request")
        # Need an ok call to pass save
        r.observe("p", sess, _call_msg("t"), 200, _call_resp())
        out = self.tmp / "out.json"
        r.save(out)
        data = json.loads(out.read_text())
        ops = {o["name"]: o for o in data["profiles"]["p"]["operations"]}
        self.assertEqual(ops["t"]["rejected"], 1)
        self.assertEqual(ops["t"]["ok"], 1)

    # ------------------------------------------------------------------
    # 8. Recovery: same session, 400 then 200 increments recovered
    # ------------------------------------------------------------------

    def test_rejection_recovery_same_session(self):
        r = self._rec()
        sess = "session-A"
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        r.observe("p", sess, _call_msg("t"), 400, b"rejected")
        r.observe("p", sess, _call_msg("t"), 200, _call_resp())
        out = self.tmp / "out.json"
        r.save(out)
        data = json.loads(out.read_text())
        ops = {o["name"]: o for o in data["profiles"]["p"]["operations"]}
        self.assertEqual(ops["t"]["recovered"], 1)

    # ------------------------------------------------------------------
    # 9. Recovery does NOT fire for a different session
    # ------------------------------------------------------------------

    def test_rejection_recovery_different_session_no_recovery(self):
        r = self._rec()
        sess_a = "sess-A"
        sess_b = "sess-B"
        r.observe("p", sess_a, _list_msg(), 200, _list_resp(["t"]))
        r.observe("p", sess_a, _call_msg("t"), 400, b"rej")
        # Different session recovers → no recovery credit
        r.observe("p", sess_b, _call_msg("t"), 200, _call_resp())
        out = self.tmp / "out.json"
        r.save(out)
        data = json.loads(out.read_text())
        ops = {o["name"]: o for o in data["profiles"]["p"]["operations"]}
        self.assertEqual(ops["t"]["recovered"], 0)

    # ------------------------------------------------------------------
    # 10. Successful call to unadvertised tool → save fails
    # ------------------------------------------------------------------

    def test_unadvertised_tool_ok_blocks_save(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        # Call a tool not in listing
        r.observe("p", sess, _call_msg("ghost"), 200, _call_resp())
        out = self.tmp / "out.json"
        with self.assertRaises(ValueError):
            r.save(out)

    # ------------------------------------------------------------------
    # 11. No profiles → save fails
    # ------------------------------------------------------------------

    def test_no_profiles_save_raises(self):
        r = self._rec()
        out = self.tmp / "out.json"
        with self.assertRaises(ValueError):
            r.save(out)

    # ------------------------------------------------------------------
    # 12. List-only profile (no call ops) → save fails
    # ------------------------------------------------------------------

    def test_list_only_profile_save_raises(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        out = self.tmp / "out.json"
        with self.assertRaises(ValueError):
            r.save(out)

    # ------------------------------------------------------------------
    # 13. Missing tools/list in profile → save fails
    # ------------------------------------------------------------------

    def test_no_list_recorded_save_raises(self):
        r = self._rec()
        sess = object()
        # Inject a call without ever listing — observe allows it,
        # but save must reject missing advertisement.
        # We call tools/call directly (name must pass safe check)
        # We skip observe("tools/list") entirely.
        # To bypass listing check in observe, use prompts/get instead.
        msg = {"method": "prompts/get", "id": 2, "params": {"name": "my_prompt"}}
        raw = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"messages": [{"role": "user", "content": {"type": "text", "text": "hi"}}]},
        }).encode()
        r.observe("p", sess, msg, 200, raw)
        out = self.tmp / "out.json"
        with self.assertRaises(ValueError):
            r.save(out)

    # ------------------------------------------------------------------
    # 14. FileExistsError on overwrite (existing contract)
    # ------------------------------------------------------------------

    def test_save_overwrite_raises(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        r.observe("p", sess, _call_msg("t"), 200, _call_resp())
        out = self.tmp / "receipt.json"
        r.save(out)
        r2 = Recorder(self.wheel)
        r2.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        r2.observe("p", sess, _call_msg("t"), 200, _call_resp())
        with self.assertRaises(FileExistsError):
            r2.save(out)

    # ------------------------------------------------------------------
    # 15. ok_sha256 is first OK digest; second OK does not change it
    # ------------------------------------------------------------------

    def test_ok_sha256_is_first(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        raw1 = _call_resp(2)
        raw2 = _call_resp(3)
        r.observe("p", sess, _call_msg("t", 2), 200, raw1)
        r.observe("p", sess, _call_msg("t", 3), 200, raw2)
        out = self.tmp / "out.json"
        r.save(out)
        data = json.loads(out.read_text())
        ops = {o["name"]: o for o in data["profiles"]["p"]["operations"]}
        expected = hashlib.sha256(raw1).hexdigest()
        self.assertEqual(ops["t"]["ok_sha256"], expected)
        self.assertEqual(ops["t"]["ok"], 2)

    # ------------------------------------------------------------------
    # 16. resource uri must have lowercase scheme and colon + suffix
    # ------------------------------------------------------------------

    def test_resource_bad_uri_raises(self):
        r = self._rec()
        sess = object()
        # No colon at all
        msg = {"method": "resources/read", "id": 1,
               "params": {"uri": "nocolon"}}
        with self.assertRaises(ValueError):
            r.observe("p", sess, msg, 200, json.dumps({
                "jsonrpc": "2.0", "id": 1,
                "result": {"contents": []},
            }).encode())

    def test_resource_uppercase_scheme_raises(self):
        r = self._rec()
        sess = object()
        msg = {"method": "resources/read", "id": 1,
               "params": {"uri": "HTTP://host/path"}}
        with self.assertRaises(ValueError):
            r.observe("p", sess, msg, 200, json.dumps({
                "jsonrpc": "2.0", "id": 1,
                "result": {"contents": []},
            }).encode())

    def test_resource_valid_uri_accepted(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        r.observe("p", sess, _call_msg("t"), 200, _call_resp())
        msg = {"method": "resources/read", "id": 5,
               "params": {"uri": "file:///some/path"}}
        raw = json.dumps({
            "jsonrpc": "2.0", "id": 5,
            "result": {"contents": [{"text": "x"}]},
        }).encode()
        r.observe("p", sess, msg, 200, raw)  # must not raise

    # ------------------------------------------------------------------
    # 17. Schema version and wheel_sha256 appear in output
    # ------------------------------------------------------------------

    def test_schema_fields_present(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        r.observe("p", sess, _call_msg("t"), 200, _call_resp())
        out = self.tmp / "receipt.json"
        r.save(out)
        data = json.loads(out.read_text())
        self.assertEqual(data["schema_version"], 1)
        self.assertIsInstance(data["wheel_sha256"], str)
        self.assertEqual(len(data["wheel_sha256"]), 64)
        self.assertIn("python", data)
        self.assertIn("system", data)
        self.assertIn("machine", data)

    # ------------------------------------------------------------------
    # 18. Thread safety: concurrent observe from multiple threads
    # ------------------------------------------------------------------

    def test_concurrent_observe_no_crash(self):
        r = self._rec()
        errors = []

        def worker(idx):
            try:
                sess = f"sess-{idx}"
                r.observe("p", sess, _list_msg(idx), 200, _list_resp(["t"], idx))
                r.observe("p", sess, _call_msg("t", idx + 1000), 200,
                          _call_resp(idx + 1000))
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # Only ValueError from drift is acceptable; crash is not
        for e in errors:
            self.assertIsInstance(e, ValueError)

    # ------------------------------------------------------------------
    # 19. Partial coverage is saved (gaps reported by verifier)
    # ------------------------------------------------------------------

    def test_partial_coverage_saves_successfully(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["tool_a", "tool_b"]))
        # Only call tool_a, not tool_b — partial coverage still saves
        r.observe("p", sess, _call_msg("tool_a"), 200, _call_resp())
        out = self.tmp / "partial.json"
        r.save(out)  # must not raise
        data = json.loads(out.read_text())
        self.assertEqual(data["profiles"]["p"]["advertised"], ["tool_a", "tool_b"])

    # ------------------------------------------------------------------
    # 20. 500 status is fail-closed (not 4xx, not 200)
    # ------------------------------------------------------------------

    def test_500_status_raises(self):
        r = self._rec()
        sess = object()
        r.observe("p", sess, _list_msg(), 200, _list_resp(["t"]))
        with self.assertRaises(ValueError):
            r.observe("p", sess, _call_msg("t"), 500, b"server error")


class TestRecorderTargeted(unittest.TestCase):

    def _make_wheel(self, tmp: Path) -> Path:
        p = tmp / "test-1.0-py3-none-any.whl"
        p.write_bytes(b"fakewheelcontent")
        return p

    def _list_msg(self, req_id=1):
        return {"jsonrpc": "2.0", "id": req_id, "method": "tools/list", "params": {}}

    def _list_resp(self, names: list, req_id=1) -> bytes:
        tools = [{"name": n} for n in names]
        return json.dumps({"jsonrpc": "2.0", "id": req_id,
                           "result": {"tools": tools}}).encode()

    def _call_msg(self, name="my_tool", req_id=2):
        return {"jsonrpc": "2.0", "id": req_id, "method": "tools/call",
                "params": {"name": name}}

    def _call_resp(self, req_id=2) -> bytes:
        return json.dumps({"jsonrpc": "2.0", "id": req_id,
                           "result": {"content": [{"type": "text", "text": "ok"}]}}).encode()

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._tmp = Path(self._tmpdir.name)
        self._wheel = self._make_wheel(self._tmp)

    def test_unsafe_profile_raises(self):
        r = Recorder(self._wheel)
        sess = object()
        with self.assertRaises(ValueError):
            r.observe("../evil", sess, self._list_msg(), 200, self._list_resp(["my_tool"]))

    def test_bool_error_code_raises(self):
        r = Recorder(self._wheel)
        sess = object()
        r.observe("p1", sess, self._list_msg(), 200, self._list_resp(["my_tool"]))
        bad = json.dumps({"jsonrpc":"2.0","id":2,"error":{"code":True,"message":"x"}}).encode()
        with self.assertRaises(ValueError):
            r.observe("p1", sess, self._call_msg(), 200, bad)

    def test_missing_session_no_recovery(self):
        r = Recorder(self._wheel)
        r.observe("p1", None, self._list_msg(), 200, self._list_resp(["my_tool"]))
        # session=None: no pending tracking, no crash
        r.observe("p1", None, self._call_msg(), 200, self._call_resp())
        self.assertEqual(r._ops["p1"][("tools/call", "my_tool")]["ok"], 1)
        self.assertEqual(r._ops["p1"][("tools/call", "my_tool")]["recovered"], 0)

    def test_missing_raw_raises_for_target(self):
        r = Recorder(self._wheel)
        with self.assertRaises(ValueError):
            r.observe("p1", "s1", self._list_msg(), 200, None)

    def test_id_mismatch_raises(self):
        r = Recorder(self._wheel)
        # request id=1, response id=999 must raise
        req = self._list_msg(req_id=1)
        resp = self._list_resp(["my_tool"], req_id=999)
        with self.assertRaises(ValueError):
            r.observe("p1", "s1", req, 200, resp)

    def test_id_type_mismatch_raises(self):
        r = Recorder(self._wheel)
        req = self._list_msg(req_id=1)
        resp = self._list_resp(["my_tool"], req_id="1")  # str vs int
        with self.assertRaises(ValueError):
            r.observe("p1", "s1", req, 200, resp)

    def test_tools_list_not_counted_as_op(self):
        r = Recorder(self._wheel)
        r.observe("p1", "s1", self._list_msg(), 200, self._list_resp(["my_tool"]))
        self.assertNotIn(("tools/list", "tools/list"), r._ops.get("p1", {}))
        self.assertEqual(r._ops.get("p1", {}), {})

    def test_list_only_profile_rejected_at_save(self):
        import tempfile
        r = Recorder(self._wheel)
        r.observe("p1", "s1", self._list_msg(), 200, self._list_resp(["my_tool"]))
        out = self._tmp / "out.json"
        with self.assertRaises(ValueError):
            r.save(out)

    def test_mixed_list_only_and_ops_profile(self):
        r = Recorder(self._wheel)
        r.observe("p1", "s1", self._list_msg(), 200, self._list_resp(["my_tool"]))
        r.observe("p1", "s1", self._call_msg(), 200, self._call_resp())
        r.observe("p2", "s2", self._list_msg(), 200, self._list_resp(["my_tool"]))
        # p2 is list-only
        out = self._tmp / "out.json"
        with self.assertRaises(ValueError):
            r.save(out)

    def test_jsonrpc_error_counts_rejection(self):
        r = Recorder(self._wheel)
        r.observe("p1", "s1", self._list_msg(), 200, self._list_resp(["my_tool"]))
        err_resp = json.dumps({"jsonrpc": "2.0", "id": 2,
                               "error": {"code": -32600, "message": "bad"}}).encode()
        r.observe("p1", "s1", self._call_msg(), 200, err_resp)
        self.assertEqual(r._ops["p1"][("tools/call", "my_tool")]["rejected"], 1)
        self.assertEqual(r._ops["p1"][("tools/call", "my_tool")]["ok"], 0)

    def test_is_error_true_counts_rejection(self):
        r = Recorder(self._wheel)
        r.observe("p1", "s1", self._list_msg(), 200, self._list_resp(["my_tool"]))
        is_err_resp = json.dumps({"jsonrpc": "2.0", "id": 2,
                                  "result": {"isError": True,
                                             "content": [{"type": "text", "text": "fail"}]}}).encode()
        r.observe("p1", "s1", self._call_msg(), 200, is_err_resp)
        self.assertEqual(r._ops["p1"][("tools/call", "my_tool")]["rejected"], 1)

    def test_is_error_non_bool_raises(self):
        r = Recorder(self._wheel)
        r.observe("p1", "s1", self._list_msg(), 200, self._list_resp(["my_tool"]))
        bad = json.dumps({"jsonrpc": "2.0", "id": 2,
                          "result": {"isError": 1,
                                     "content": [{"type": "text", "text": "x"}]}}).encode()
        with self.assertRaises(ValueError):
            r.observe("p1", "s1", self._call_msg(), 200, bad)

    def test_4xx_is_rejection_not_failure(self):
        r = Recorder(self._wheel)
        r.observe("p1", "s1", self._list_msg(), 200, self._list_resp(["my_tool"]))
        r.observe("p1", "s1", self._call_msg(), 404, b"")
        self.assertEqual(r._ops["p1"][("tools/call", "my_tool")]["rejected"], 1)

    def test_scheme_only_stored_for_resources_read(self):
        r = Recorder(self._wheel)
        list_m = self._list_msg()
        r.observe("p1", "s1", list_m, 200, self._list_resp(["my_tool"]))
        read_msg = {"jsonrpc": "2.0", "id": 3, "method": "resources/read",
                    "params": {"uri": "myscheme:/private/secret/path"}}
        read_resp = json.dumps({"jsonrpc": "2.0", "id": 3,
                                "result": {"contents": [{"uri": "myscheme:/private/secret/path",
                                                         "text": "data"}]}}).encode()
        r.observe("p1", "s1", read_msg, 200, read_resp)
        keys = list(r._ops["p1"].keys())
        for k in keys:
            self.assertNotIn("private", str(k))
            self.assertNotIn("secret", str(k))
        self.assertIn(("resources/read", "myscheme"), keys)

    def test_malformed_no_tools_list_key(self):
        r = Recorder(self._wheel)
        bad = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}}).encode()
        with self.assertRaises((ValueError, KeyError)):
            r.observe("p1", "s1", self._list_msg(), 200, bad)

    def test_none_probe_ignored(self):
        r = Recorder(self._wheel)
        # message=None, non-target: ignored silently
        r.observe("p1", "s1", None, 200, None)
        self.assertNotIn("p1", r._ops)

    def test_drift_raises(self):
        r = Recorder(self._wheel)
        r.observe("p1", "s1", self._list_msg(), 200, self._list_resp(["my_tool"]))
        with self.assertRaises(ValueError):
            r.observe("p1", "s1", self._list_msg(), 200,
                      self._list_resp(["my_tool", "other_tool"]))


if __name__ == "__main__":
    unittest.main()
