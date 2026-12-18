"""Synthetic acquisition and replay through the selected project's actual tool."""
from hashlib import sha256
from http.client import HTTPResponse
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from launcher.urban_mcp_launcher import downloads
from launcher.urban_mcp_launcher.projects import Projects

AREA = dict(name="Synthetic", source_id="Synthetic triangle", municipal_code="01001",
            crs="EPSG:4326", units="degree",
            geometry=dict(type="Polygon", coordinates=[[[-102, 21], [-101, 21], [-102, 22], [-102, 21]]]))
DATA = b'{"type":"FeatureCollection","features":[]}'
NAME = "download_open_data"


class LockedTest(unittest.TestCase):
    def test_partial_reads_and_one_byte_limit(self):
        data = b"x" * 65542
        stream = Mock()
        stream.read.side_effect = [data[:3], data[3:65539], data[65539:], b""]
        self.assertEqual(downloads.read_locked(stream, len(data), sha256(data).hexdigest()), data)
        self.assertEqual([c.args[0] for c in stream.read.call_args_list], [65536, 65536, 3, 1])

    def test_bad_reads_and_recovery(self):
        digest = sha256(b"x").hexdigest()
        for chunks in ([b""], [b"x", b"x"], [b"x", bytearray()], [b"xx"], [None], [b"y", b""]):
            with self.assertRaises(ValueError):
                downloads.read_locked(Mock(read=Mock(side_effect=chunks)), 1, digest)
        with self.assertRaises(OSError):
            downloads.read_locked(Mock(read=Mock(side_effect=OSError)), 1, digest)
        self.assertEqual(downloads.read_locked(io.BytesIO(b"x"), 1, digest), b"x")

    def test_invalid_locks_before_io(self):
        digest = sha256(b"x").hexdigest()
        stream = Mock()
        for size, lock in [(True, digest), (0, digest), (8388609, digest), (1, None), (1, digest.upper()),
                           (1, digest + "\n"), (1, "z" * 64), (1, digest[:-1])]:
            with self.assertRaises(ValueError):
                downloads.read_locked(stream, size, lock)
        stream.read.assert_not_called()


class DownloadTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(root)
        self.pid = self.db.create("Test")["project_id"]
        self.project = root / self.pid
        self.db.call("select_project", dict(project_id=self.pid))
        self.area = self.db.call("set_study_area", dict(project_id=self.pid, boundary=AREA))["structuredContent"]["study_area"]
        self.inputs = self.project / "inputs/downloads"
        self.inputs.mkdir()
        self.output = self.project / "prepared/downloads"
        self.fixture = self.inputs / "boundary.bin"
        self.fixture.write_bytes(DATA)
        self.lock = self.inputs / "boundary.json"
        self.approve()
        self.tls = self.enterContext(patch.object(downloads, "HTTPSConnection"))

    def approve(self, data=DATA, **overrides):
        lock = dict(schema_version=1, country_code="MX", record_sha256=self.area["record_sha256"],
                    asset="boundary", transport="local", license="INEGI free use",
                    bytes=len(data), sha256=sha256(data).hexdigest())
        lock.update(overrides)
        (self.inputs / (lock["asset"] + ".json")).write_bytes(json.dumps(lock).encode())

    def call(self, ok=True, **kwargs):
        args = dict(project_id=self.pid, asset="boundary", mode="fetch")
        args.update(kwargs)
        if args["mode"] != "replay":
            args.setdefault("transport", "local")
        result = self.db.call(NAME, args)
        if ok:
            self.assertNotIn("isError", result)
            return result["structuredContent"]
        self.assertTrue(result.get("isError"), result)
        self.assertNotIn(str(self.project), str(result))
        self.assertNotIn("private-example", str(result))

    def test_refresh_drift_recovery_and_restore(self):
        self.call(False, mode="refresh")
        initial = self.call()
        receipt = initial["receipt"]
        self.assertFalse(receipt["request_sent"] or receipt["admitted"])
        self.assertEqual(receipt["sha256"], sha256(DATA).hexdigest())
        self.assertEqual(receipt["approval_sha256"], sha256(self.lock.read_bytes()).hexdigest())
        self.assertEqual(receipt["license"], "INEGI free use")
        self.assertTrue(receipt["retrieved_utc"].endswith("+00:00"))
        self.call(False)
        changed = DATA.replace(b"Feature", b"Changed")
        for bad in (changed, DATA[:-1], DATA + b"!"):
            self.fixture.write_bytes(bad)
            self.call(False, mode="refresh")
            self.assertEqual(len(list(self.output.rglob("receipt.json"))), 1)
        self.approve(changed)
        self.fixture.write_bytes(changed)
        updated = self.call(mode="refresh")
        self.fixture.unlink()
        self.lock.unlink()
        for result, data in ((initial, DATA), (updated, changed)):
            args = dict(mode="replay", snapshot_id=result["snapshot_id"])
            view = self.call(**args)
            self.assertEqual(self.call(**args), view)
            self.assertEqual(view["receipt"], result["receipt"])
            staged = self.project / "inputs/staging" / view["restored_file"]
            self.assertEqual(staged.read_bytes(), data)
            staged.write_bytes(b"operator")
            self.call(False, **args)
            self.assertEqual(staged.read_bytes(), b"operator")
        self.tls.assert_not_called()

    def test_no_implicit_network_or_restricted_sources(self):
        for invalid in (dict(url="private-example"), dict(country_code="CA"), dict(schema_version=True),
                        dict(record_sha256="0" * 64), dict(license="restricted"), dict(bytes=8388609)):
            self.approve(transport="https", **invalid)
            self.call(False, transport="https")
        self.approve()
        for args in (dict(asset="denue"), dict(asset="../boundary"), dict(mode="replay", snapshot_id="../"),
                     dict(url="private-example"), dict(transport="https"), dict(project_id="a" * 32)):
            self.call(False, **args)
        self.tls.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_snapshot_integrity_and_project_revision(self):
        snapshot = self.call()["snapshot_id"]
        folder = next(self.output.glob("*/" + snapshot))
        for name in ("receipt.json", "approval.json", "asset.json"):
            path = folder / name
            raw = path.read_bytes()
            path.write_bytes(raw[:-1] + b"!")
            self.call(False, mode="replay", snapshot_id=snapshot)
            path.write_bytes(raw)
        self.call(mode="replay", snapshot_id=snapshot)
        self.db.call("set_study_area", dict(project_id=self.pid, boundary=AREA))
        self.call(False, mode="replay", snapshot_id=snapshot)
        self.call(False)

    def test_linked_input_rejected(self):
        (self.inputs / "copy").hardlink_to(self.fixture)
        self.call(False)
        self.assertFalse(self.output.exists())

    def response(self, status, headers, body):
        raw = f"HTTP/1.1 {status} Synthetic\r\n{headers}\r\n\r\n".encode() + body
        response = HTTPResponse(Mock(makefile=Mock(return_value=io.BytesIO(raw))))
        response.begin()
        self.tls.return_value.getresponse.return_value = response

    def test_https_request_receipt_and_real_http_framing(self):
        for asset, path in (("boundary", "geo/mgem"), ("localities", "localidades"), ("municipality", "mgem")):
            self.approve(transport="https", asset=asset)
            self.response(200, f"Content-Length: {len(DATA)}", DATA)
            result = self.call(asset=asset, transport="https")
            receipt = result["receipt"]
            self.assertTrue(result["network_used"] and receipt["request_sent"])
            self.assertEqual(receipt["http_status"], 200)
            self.tls.assert_called_with("gaia.inegi.org.mx", timeout=15)
            target = "/wscatgeo/v2/" + path + "/01001"
            self.tls.return_value.request.assert_called_with("GET", target, headers=receipt["request"]["headers"])
            self.assertEqual(receipt["request"]["url"], "https://gaia.inegi.org.mx" + target)
        chunks = b"%x\r\n" % len(DATA) + DATA + b"\r\n0\r\n\r\n"
        self.response(200, "Transfer-Encoding: chunked", chunks)
        self.call(mode="refresh", transport="https")

    def test_https_failure_leaves_no_partial_snapshot(self):
        self.approve(transport="https")
        length = f"Content-Length: {len(DATA)}"
        for status, headers, body in (
                (302, "Location: https://example.invalid", b""), (206, length, DATA),
                (200, length, DATA[:-1]), (200, length, DATA[::-1]), (200, "Content-Length: 0", DATA),
                (200, length + "\r\n" + length, DATA), (200, length + "\r\nContent-Encoding: gzip", DATA),
                (200, "Transfer-Encoding: chunked", b"4\r\nxyz"), (200, length + "\r\nTransfer-Encoding: chunked", b"")):
            self.response(status, headers, body)
            self.call(False, transport="https")
            self.assertFalse(self.output.exists())
        self.tls.return_value.getresponse.side_effect = TimeoutError("private-example")
        self.call(False, transport="https")
        self.assertFalse(self.output.exists())
        self.assertEqual(self.tls.return_value.close.call_count, 10)
