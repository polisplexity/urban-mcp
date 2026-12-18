import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
from check_installed_matrix import verify, main, _PROFILE_TOOLS, _EXTRA_METHODS  # noqa: E402

_SCHEMA_VERSION = 1

_PROFILE_SYSTEM = {"windows": ("Windows", "AMD64"), "linux": ("Linux", "x86_64")}


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha256_str(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _make_wheel(tmp: Path) -> Path:
    p = tmp / "test.whl"
    p.write_bytes(b"fakewheelcontent")
    return p


def _make_row(method: str, name: str, ok: int = 1, rejected: int = 1,
              recovered: int = 1, with_recovery: bool = True) -> dict:
    r = recovered if with_recovery else 0
    return {
        "method": method,
        "name": name,
        "ok": ok,
        "rejected": rejected,
        "recovered": r,
        "ok_sha256": _sha256_str(f"{method}:{name}:ok") if ok > 0 else None,
        "rejected_sha256": _sha256_str(f"{method}:{name}:rej") if rejected > 0 else None,
    }


def _make_profile_data(profile: str) -> dict:
    with_recovery = profile != "stdio-projects"
    ops = []
    for tool in _PROFILE_TOOLS[profile]:
        ops.append(_make_row("tools/call", tool, with_recovery=with_recovery))
    for method, name in _EXTRA_METHODS.get(profile, []):
        ops.append(_make_row(method, name, with_recovery=with_recovery))
    return {
        "advertised": sorted(_PROFILE_TOOLS[profile]),
        "operations": ops,
    }


def _make_receipt(wheel_sha256: str, system: str, machine: str,
                  python: str = "3.11.0") -> dict:
    profiles = {p: _make_profile_data(p) for p in _PROFILE_TOOLS}
    return {
        "schema_version": _SCHEMA_VERSION,
        "wheel_sha256": wheel_sha256,
        "python": python,
        "system": system,
        "machine": machine,
        "profiles": profiles,
    }


def _write_json(path: Path, obj: dict) -> None:
    path.write_text(json.dumps(obj), encoding="utf-8")


class TestInstalledMatrixSuccess(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._tmp = Path(self._tmpdir.name)
        self._wheel = _make_wheel(self._tmp)
        self._wsha = _sha256_bytes(self._wheel.read_bytes())

    def _make_receipts(self):
        win = _make_receipt(self._wsha, "Windows", "AMD64")
        lin = _make_receipt(self._wsha, "Linux", "x86_64")
        wp = self._tmp / "win.json"
        lp = self._tmp / "lin.json"
        _write_json(wp, win)
        _write_json(lp, lin)
        return wp, lp

    def test_success_returns_dict(self):
        wp, lp = self._make_receipts()
        result = verify(self._wheel, wp, lp)
        self.assertIsInstance(result, dict)
        self.assertEqual(result["wheel_sha256"], self._wsha)

    def test_receipt_hashes_included(self):
        wp, lp = self._make_receipts()
        result = verify(self._wheel, wp, lp)
        self.assertIn("receipt_hashes", result)
        rh = result["receipt_hashes"]
        self.assertIn("windows", rh)
        self.assertIn("linux", rh)
        self.assertEqual(len(rh["windows"]), 64)
        self.assertEqual(len(rh["linux"]), 64)

    def test_all_profiles_present(self):
        wp, lp = self._make_receipts()
        result = verify(self._wheel, wp, lp)
        for profile in _PROFILE_TOOLS:
            self.assertIn(profile, result["profiles"])

    def test_operations_sorted(self):
        wp, lp = self._make_receipts()
        result = verify(self._wheel, wp, lp)
        for profile, pdata in result["profiles"].items():
            keys = [(r["method"], r["name"]) for r in pdata["operations"]]
            self.assertEqual(keys, sorted(keys))

    def test_expect_flag_match(self):
        from contextlib import redirect_stdout, redirect_stderr
        import io
        wp, lp = self._make_receipts()
        result = verify(self._wheel, wp, lp)
        canonical = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        ep = self._tmp / "expect.json"
        ep.write_text(canonical, encoding="utf-8")
        buf_out, buf_err = io.StringIO(), io.StringIO()
        with redirect_stdout(buf_out), redirect_stderr(buf_err):
            code = main([str(self._wheel), str(wp), str(lp), "--expect", str(ep)])
        self.assertEqual(code, 0)

    def test_expect_flag_mismatch(self):
        from contextlib import redirect_stdout, redirect_stderr
        import io
        wp, lp = self._make_receipts()
        ep = self._tmp / "expect.json"
        ep.write_text('{"different": true}', encoding="utf-8")
        buf_out, buf_err = io.StringIO(), io.StringIO()
        with redirect_stdout(buf_out), redirect_stderr(buf_err):
            code = main([str(self._wheel), str(wp), str(lp), "--expect", str(ep)])
        self.assertNotEqual(code, 0)

    def test_no_tools_list_as_execution(self):
        wp, lp = self._make_receipts()
        result = verify(self._wheel, wp, lp)
        for profile, pdata in result["profiles"].items():
            for row in pdata["operations"]:
                self.assertNotEqual(row["method"], "tools/list",
                                    f"tools/list must not appear as execution in {profile}")


class TestInstalledMatrixAlteredWheel(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._tmp = Path(self._tmpdir.name)
        self._wheel = _make_wheel(self._tmp)
        self._wsha = _sha256_bytes(self._wheel.read_bytes())

    def test_altered_wheel_raises(self):
        win = _make_receipt(self._wsha, "Windows", "AMD64")
        lin = _make_receipt(self._wsha, "Linux", "x86_64")
        wp = self._tmp / "win.json"
        lp = self._tmp / "lin.json"
        _write_json(wp, win)
        _write_json(lp, lin)
        self._wheel.write_bytes(b"alteredcontent")
        with self.assertRaises(ValueError):
            verify(self._wheel, wp, lp)


class TestInstalledMatrixProfileErrors(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._tmp = Path(self._tmpdir.name)
        self._wheel = _make_wheel(self._tmp)
        self._wsha = _sha256_bytes(self._wheel.read_bytes())

    def _base_receipts(self):
        win = _make_receipt(self._wsha, "Windows", "AMD64")
        lin = _make_receipt(self._wsha, "Linux", "x86_64")
        return win, lin

    def test_missing_profile_raises(self):
        win, lin = self._base_receipts()
        del win["profiles"]["stdio-starter"]
        wp = self._tmp / "win.json"
        lp = self._tmp / "lin.json"
        _write_json(wp, win)
        _write_json(lp, lin)
        with self.assertRaises(ValueError):
            verify(self._wheel, wp, lp)

    def test_extra_profile_raises(self):
        win, lin = self._base_receipts()
        win["profiles"]["bogus-profile"] = _make_profile_data("stdio-starter")
        wp = self._tmp / "win.json"
        lp = self._tmp / "lin.json"
        _write_json(wp, win)
        _write_json(lp, lin)
        with self.assertRaises(ValueError):
            verify(self._wheel, wp, lp)

    def test_advertised_drift_raises(self):
        win, lin = self._base_receipts()
        win["profiles"]["stdio-starter"]["advertised"] = ["only_one_tool"]
        wp = self._tmp / "win.json"
        lp = self._tmp / "lin.json"
        _write_json(wp, win)
        _write_json(lp, lin)
        with self.assertRaises(ValueError):
            verify(self._wheel, wp, lp)

    def test_duplicate_listing_raises(self):
        win, lin = self._base_receipts()
        orig = win["profiles"]["stdio-starter"]["advertised"]
        win["profiles"]["stdio-starter"]["advertised"] = orig + [orig[0]]
        wp = self._tmp / "win.json"
        lp = self._tmp / "lin.json"
        _write_json(wp, win)
        _write_json(lp, lin)
        with self.assertRaises(ValueError):
            verify(self._wheel, wp, lp)

    def test_duplicate_operation_rows_raises(self):
        win, lin = self._base_receipts()
        ops = win["profiles"]["stdio-starter"]["operations"]
        win["profiles"]["stdio-starter"]["operations"] = ops + [ops[0]]
        wp = self._tmp / "win.json"
        lp = self._tmp / "lin.json"
        _write_json(wp, win)
        _write_json(lp, lin)
        with self.assertRaises(ValueError):
            verify(self._wheel, wp, lp)


class TestInstalledMatrixOperationErrors(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._tmp = Path(self._tmpdir.name)
        self._wheel = _make_wheel(self._tmp)
        self._wsha = _sha256_bytes(self._wheel.read_bytes())

    def _base_receipts(self):
        return (_make_receipt(self._wsha, "Windows", "AMD64"),
                _make_receipt(self._wsha, "Linux", "x86_64"))

    def _write_and_verify(self, win, lin):
        wp = self._tmp / "win.json"
        lp = self._tmp / "lin.json"
        _write_json(wp, win)
        _write_json(lp, lin)
        verify(self._wheel, wp, lp)

    def test_missing_operation_raises(self):
        win, lin = self._base_receipts()
        win["profiles"]["stdio-starter"]["operations"].pop(0)
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_missing_prompt_resource_raises(self):
        win, lin = self._base_receipts()
        ops = win["profiles"]["stdio-geo"]["operations"]
        win["profiles"]["stdio-geo"]["operations"] = [
            r for r in ops if not (r["method"] == "prompts/get" and r["name"] == "project_gis_export")
        ]
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_missing_resource_read_raises(self):
        win, lin = self._base_receipts()
        ops = win["profiles"]["http-scratch"]["operations"]
        win["profiles"]["http-scratch"]["operations"] = [
            r for r in ops if not (r["method"] == "resources/read" and r["name"] == "urban")
        ]
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_bool_ok_count_raises(self):
        win, lin = self._base_receipts()
        win["profiles"]["stdio-starter"]["operations"][0]["ok"] = True
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_bool_rejected_count_raises(self):
        win, lin = self._base_receipts()
        win["profiles"]["stdio-starter"]["operations"][0]["rejected"] = False
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_negative_count_raises(self):
        win, lin = self._base_receipts()
        win["profiles"]["stdio-starter"]["operations"][0]["ok"] = -1
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_no_negative_input_raises(self):
        """Profiles without recovery must have recovered==0."""
        win, lin = self._base_receipts()
        for row in win["profiles"]["stdio-projects"]["operations"]:
            row["recovered"] = 1
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_inflated_recovered_raises(self):
        """recovered > min(ok, rejected) must fail."""
        win, lin = self._base_receipts()
        row = win["profiles"]["stdio-starter"]["operations"][0]
        row["ok"] = 1
        row["rejected"] = 1
        row["recovered"] = 2
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_invalid_ok_sha256_raises(self):
        win, lin = self._base_receipts()
        win["profiles"]["stdio-starter"]["operations"][0]["ok_sha256"] = "NOTAHEX"
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_null_sha256_when_count_positive_raises(self):
        win, lin = self._base_receipts()
        win["profiles"]["stdio-starter"]["operations"][0]["ok_sha256"] = None
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_nonnull_sha256_when_count_zero_raises(self):
        win, lin = self._base_receipts()
        row = win["profiles"]["stdio-starter"]["operations"][0]
        row["ok"] = 0
        row["ok_sha256"] = _sha256_str("something")
        row["recovered"] = 0
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_zero_ok_with_sha_none_raises(self):
        win, lin = self._base_receipts()
        profile = "stdio-starter"
        win["profiles"][profile]["operations"][0]["ok"] = 0
        win["profiles"][profile]["operations"][0]["ok_sha256"] = None
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_no_rejection_raises(self):
        win, lin = self._base_receipts()
        profile = "stdio-starter"
        for row in win["profiles"][profile]["operations"]:
            row["rejected"] = 0
            row["rejected_sha256"] = None
            row["recovered"] = 0
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_bool_schema_version_raises(self):
        win, lin = self._base_receipts()
        win["schema_version"] = True
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)

    def test_digest_trailing_newline_raises(self):
        win, lin = self._base_receipts()
        profile = "stdio-starter"
        win["profiles"][profile]["operations"][0]["ok_sha256"] += "\n"
        with self.assertRaises(ValueError):
            self._write_and_verify(win, lin)
