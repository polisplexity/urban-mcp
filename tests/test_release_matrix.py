# tests/test_release_matrix.py
import sys, json, hashlib, zipfile, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_release_matrix as crm

def _make_summary(veg_names, mun_names, extra_veg=None):
    veg = {f"vegetation_{n}": 1 for n in veg_names}
    if extra_veg:
        for k, v in extra_veg.items():
            veg[k] = v
    mun = {n: 1 for n in mun_names}
    return {"groups": {"vegetation": veg, "municipal": mun}}

BARE = [f"z{i:02d}" for i in range(13)]

class TestVegetationAliasMap(unittest.TestCase):
    def test_exactly_13(self):
        s = _make_summary(BARE, BARE)
        m = crm._build_vegetation_alias_map(s)
        self.assertEqual(len(m), 13)
        self.assertEqual(list(m.keys()), sorted(m.keys()))

    def test_rejects_non_vegetation_prefix(self):
        s = _make_summary(BARE[:-1], BARE, extra_veg={"urban_z12": 1})
        with self.assertRaises(ValueError):
            crm._build_vegetation_alias_map(s)

    def test_wrong_count_raises(self):
        s = _make_summary(BARE[:12], BARE)
        with self.assertRaises(ValueError):
            crm._build_vegetation_alias_map(s)

    def test_other_group_not_included(self):
        mun2 = BARE + ["extra_name"]
        s = _make_summary(BARE, mun2)
        s["groups"]["other"] = {"vegetation_extra_name": 1}
        m = crm._build_vegetation_alias_map(s)
        self.assertNotIn("vegetation_extra_name", m)

class TestSafeBasename(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(crm._safe_basename("tool_abc"), "tool_abc")

    def test_trailing_newline(self):
        with self.assertRaises(ValueError):
            crm._safe_basename("tool\n")

    def test_dotdot(self):
        with self.assertRaises(ValueError):
            crm._safe_basename("..")

    def test_slash(self):
        with self.assertRaises(ValueError):
            crm._safe_basename("a/b")

    def test_dot(self):
        with self.assertRaises(ValueError):
            crm._safe_basename(".")

class TestCompareExpect(unittest.TestCase):
    def _write(self, tmp, data):
        p = Path(tmp) / "expect.json"
        p.write_text(json.dumps(data))
        return p

    def test_match(self):
        with tempfile.TemporaryDirectory() as t:
            p = self._write(t, {"a": 1})
            crm._compare_expect({"a": 1}, p)

    def test_extra_key_raises(self):
        with tempfile.TemporaryDirectory() as t:
            p = self._write(t, {"a": 1, "b": 2})
            with self.assertRaises(ValueError):
                crm._compare_expect({"a": 1}, p)

    def test_true_vs_1_raises(self):
        with tempfile.TemporaryDirectory() as t:
            p = self._write(t, {"a": True})
            with self.assertRaises(ValueError):
                crm._compare_expect({"a": 1}, p)

class TestProcessToolsMissing(unittest.TestCase):
    def test_missing_dir_raises(self):
        with tempfile.TemporaryDirectory() as t:
            orig = crm.tools.CHECKS
            crm.tools.CHECKS = Path(t) / "checks"
            try:
                with self.assertRaises(ValueError):
                    crm._process_tools(["missing_tool"])
            finally:
                crm.tools.CHECKS = orig

class TestVerifyWheelMember(unittest.TestCase):
    def _sibling(self):
        return Path(__file__).resolve().parents[1] / "tools" / "unified_mcp.py"

    def _make_zip(self, tmp, content: bytes) -> Path:
        zp = Path(tmp) / "test.whl"
        with zipfile.ZipFile(zp, "w") as zf:
            zf.writestr("urban_mcp_launcher/unified_mcp.py", content)
        return zp

    def test_match_returns_sha256(self):
        sib = self._sibling()
        data = sib.read_bytes()
        with tempfile.TemporaryDirectory() as t:
            whl = self._make_zip(t, data)
            result = crm._verify_wheel_member(whl)
            self.assertEqual(result, hashlib.sha256(data).hexdigest())

    def test_mismatch_raises(self):
        with tempfile.TemporaryDirectory() as t:
            whl = self._make_zip(t, b"tampered content")
            with self.assertRaises(ValueError):
                crm._verify_wheel_member(whl)

if __name__ == "__main__":
    unittest.main()
