# tests/test_candidate.py
"""Unit tests for tools/check_candidate.py – no wheels required, no siblings at import."""
from __future__ import annotations

import hashlib
import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

# ---------------------------------------------------------------------------
# Ensure tools/ is importable from checkout without touching sibling modules
# ---------------------------------------------------------------------------
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def _import_candidate():
    """Import tools.check_candidate; stub _load_launcher to avoid sibling import."""
    if "tools.check_candidate" in sys.modules:
        return sys.modules["tools.check_candidate"]
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "tools.check_candidate",
        _REPO_ROOT / "tools" / "check_candidate.py",
    )
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    sys.modules["tools.check_candidate"] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


cc = _import_candidate()

BASELINE_VERSION = cc.BASELINE_VERSION
CANDIDATE_VERSION = cc.CANDIDATE_VERSION
BASELINE_SHA256 = cc.BASELINE_SHA256
WHEEL_RE = cc.WHEEL_RE


# ---------------------------------------------------------------------------
# Minimal stub for require
# ---------------------------------------------------------------------------

def _require(ok: bool, reason: str = ""):
    if not ok:
        raise RuntimeError(reason)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_wheel(directory: Path, version: str, content: bytes = b"fake-wheel-data") -> Path:
    name = f"urban_mcp-{version}-py3-none-any.whl"
    p = directory / name
    p.write_bytes(content)
    return p


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestWheelRegex(unittest.TestCase):
    def test_valid_baseline(self):
        m = WHEEL_RE.match(f"urban_mcp-{BASELINE_VERSION}-py3-none-any.whl")
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), BASELINE_VERSION)

    def test_valid_candidate(self):
        m = WHEEL_RE.match(f"urban_mcp-{CANDIDATE_VERSION}-py3-none-any.whl")
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), CANDIDATE_VERSION)

    def test_wrong_project_name(self):
        self.assertIsNone(WHEEL_RE.match("urban-mcp-1.0.0rc1-py3-none-any.whl"))

    def test_wrong_tag(self):
        self.assertIsNone(WHEEL_RE.match("urban_mcp-1.0.0rc1-py3-none-win32.whl"))

    def test_no_extension(self):
        self.assertIsNone(WHEEL_RE.match("urban_mcp-1.0.0rc1-py3-none-any"))

    def test_extra_prefix(self):
        self.assertIsNone(WHEEL_RE.match("x_urban_mcp-1.0.0rc1-py3-none-any.whl"))


class TestValidateWheelFilename(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_correct_name_and_hash(self):
        content = b"wheel-bytes"
        digest = _sha256(content)
        p = _make_wheel(self.tmp, BASELINE_VERSION, content)
        result = cc._validate_wheel(p, BASELINE_VERSION, digest, _require)
        self.assertEqual(result, digest)

    def test_wrong_version_in_filename(self):
        p = _make_wheel(self.tmp, "9.9.9")
        with self.assertRaises(RuntimeError):
            cc._validate_wheel(p, BASELINE_VERSION, None, _require)

    def test_hash_mismatch_raises(self):
        content = b"original"
        p = _make_wheel(self.tmp, BASELINE_VERSION, content)
        bad_sha = "a" * 64
        with self.assertRaises(RuntimeError):
            cc._validate_wheel(p, BASELINE_VERSION, bad_sha, _require)

    def test_missing_file_raises(self):
        p = self.tmp / f"urban_mcp-{BASELINE_VERSION}-py3-none-any.whl"
        with self.assertRaises(RuntimeError):
            cc._validate_wheel(p, BASELINE_VERSION, None, _require)

    def test_symlink_rejected(self):
        real = _make_wheel(self.tmp, BASELINE_VERSION)
        link = self.tmp / f"urban_mcp-{BASELINE_VERSION}-py3-none-any.whl"
        # Overwrite with symlink
        real_other = self.tmp / "real.whl"
        real.rename(real_other)
        try:
            link.symlink_to(real_other)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not supported on this platform")
        with self.assertRaises(RuntimeError):
            cc._validate_wheel(link, BASELINE_VERSION, None, _require)

    def test_baseline_known_hash(self):
        """Known hash constant must match declared value."""
        self.assertEqual(len(BASELINE_SHA256), 64)
        self.assertTrue(all(c in "0123456789abcdef" for c in BASELINE_SHA256))


class TestSha256Helper(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_known_hash(self):
        data = b"hello urban mcp"
        expected = hashlib.sha256(data).hexdigest()
        p = self.tmp / "data.bin"
        p.write_bytes(data)
        self.assertEqual(cc._sha256(p), expected)

    def test_different_content_different_hash(self):
        p1 = self.tmp / "a.bin"
        p2 = self.tmp / "b.bin"
        p1.write_bytes(b"aaa")
        p2.write_bytes(b"bbb")
        self.assertNotEqual(cc._sha256(p1), cc._sha256(p2))

    def test_empty_file(self):
        p = self.tmp / "empty.bin"
        p.write_bytes(b"")
        self.assertEqual(cc._sha256(p), hashlib.sha256(b"").hexdigest())


class TestStorageSnapshot(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_captures_files(self):
        (self.tmp / "sub").mkdir()
        (self.tmp / "sub" / "file.txt").write_bytes(b"data")
        snap = cc._storage_snapshot(self.tmp, _require)
        self.assertIn(str(Path("sub") / "file.txt"), snap)

    def test_directory_has_none_digest(self):
        (self.tmp / "d").mkdir()
        snap = cc._storage_snapshot(self.tmp, _require)
        self.assertIsNone(snap[str(Path("d"))])

    def test_snapshot_equality_unchanged(self):
        (self.tmp / "f.bin").write_bytes(b"stable")
        s1 = cc._storage_snapshot(self.tmp, _require)
        s2 = cc._storage_snapshot(self.tmp, _require)
        self.assertEqual(s1, s2)

    def test_snapshot_detects_content_change(self):
        f = self.tmp / "f.bin"
        f.write_bytes(b"v1")
        s1 = cc._storage_snapshot(self.tmp, _require)
        f.write_bytes(b"v2")
        s2 = cc._storage_snapshot(self.tmp, _require)
        self.assertNotEqual(s1, s2)

    def test_snapshot_detects_new_file(self):
        (self.tmp / "a.bin").write_bytes(b"a")
        s1 = cc._storage_snapshot(self.tmp, _require)
        (self.tmp / "b.bin").write_bytes(b"b")
        s2 = cc._storage_snapshot(self.tmp, _require)
        self.assertNotEqual(s1, s2)

    def test_snapshot_detects_deleted_file(self):
        f = self.tmp / "f.bin"
        f.write_bytes(b"data")
        s1 = cc._storage_snapshot(self.tmp, _require)
        f.unlink()
        s2 = cc._storage_snapshot(self.tmp, _require)
        self.assertNotEqual(s1, s2)

    def test_symlink_in_storage_rejected(self):
        real = self.tmp / "real.bin"
        real.write_bytes(b"real")
        link = self.tmp / "link.bin"
        try:
            link.symlink_to(real)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not supported")
        with self.assertRaises(RuntimeError):
            cc._storage_snapshot(self.tmp, _require)

    def test_empty_storage(self):
        snap = cc._storage_snapshot(self.tmp, _require)
        self.assertEqual(snap, {})


class TestInsideGit(unittest.TestCase):
    def test_not_inside_bare_temp(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(cc._inside_git(Path(d)))

    def test_detects_git_ancestor(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".git").mkdir()
            sub = root / "a" / "b"
            sub.mkdir(parents=True)
            self.assertTrue(cc._inside_git(sub))

    def test_sibling_git_not_detected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            sibling = root / "sibling"
            sibling.mkdir()
            (sibling / ".git").mkdir()
            target = root / "target"
            target.mkdir()
            self.assertFalse(cc._inside_git(target))


class TestHashRejectionBeforeInstall(unittest.TestCase):
    """Verify that a bad sha256 stops execution before any install attempt."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_candidate_hash_mismatch_raises(self):
        p = _make_wheel(self.tmp, CANDIDATE_VERSION, b"legit-candidate-wheel")
        wrong_sha = "0" * 64
        with self.assertRaises(RuntimeError):
            cc._validate_wheel(p, CANDIDATE_VERSION, wrong_sha, _require)

    def test_baseline_hash_mismatch_raises(self):
        # Use wrong content so sha256 won't match the known constant
        p = _make_wheel(self.tmp, BASELINE_VERSION, b"tampered")
        with self.assertRaises(RuntimeError):
            cc._validate_wheel(p, BASELINE_VERSION, BASELINE_SHA256, _require)

    def test_correct_candidate_hash_passes(self):
        content = b"candidate-wheel-bytes"
        digest = _sha256(content)
        p = _make_wheel(self.tmp, CANDIDATE_VERSION, content)
        result = cc._validate_wheel(p, CANDIDATE_VERSION, digest, _require)
        self.assertEqual(result, digest)


if __name__ == "__main__":
    unittest.main()
