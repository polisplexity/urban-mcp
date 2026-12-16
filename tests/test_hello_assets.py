"""Offline contract checks for the synthetic, prebuilt-network Hello inputs."""
import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import reference_case as ref


CASE = json.loads((ref.CASE / "case.json").read_bytes())
RECEIPT = json.loads((ref.CASE / CASE["asset_evidence"]).read_bytes())


class HelloAssetTests(unittest.TestCase):
    def test_rights_review_has_no_runtime_or_municipal_effect(self):
        ref.check_manifest(CASE)
        self.assertEqual(CASE["status"], "proposed")
        self.assertFalse(CASE["ready_to_run"])
        self.assertNotIn("municipal_case", CASE)
        self.assertEqual(RECEIPT["license_review"], CASE["license_review"])
        self.assertEqual(RECEIPT["source_commit"], CASE["source_commit"])
        self.assertEqual(RECEIPT["assets"], 6)
        self.assertTrue(set(CASE["blockers"]) < set(RECEIPT["blockers"]))
        self.assertEqual(CASE["engine_status"], "verified")
        self.assertFalse(CASE["input_inspection"]["simulation_executed"])
        self.assertFalse(RECEIPT["execution_ready"])
        self.assertFalse(RECEIPT["engine_executed"])
        self.assertEqual(RECEIPT["input_checks"]["external_edges"], ["1to2", "out"])
        for expected, asset in zip(RECEIPT["files"], CASE["assets"], strict=True):
            self.assertEqual(expected, {key: asset[key] for key in expected})

    def test_reject_before_fetch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ref, "urlopen") as opened:
            folder = Path(tmp) / "inputs"
            for change in ("missing", "duplicate", "url", "query", "license", "scope", "blob", "binding"):
                case = copy.deepcopy(CASE)
                assets = case["assets"]
                if change == "missing":
                    assets.pop()
                elif change == "duplicate":
                    assets[0] = assets[1]
                elif change == "url":
                    assets[0]["url"] = assets[1]["url"]
                elif change == "query":
                    assets[0]["url"] += "?ref=main"
                elif change == "license":
                    assets[0]["license_status"] = "scope_review_pending"
                elif change == "scope":
                    case["license_review"]["scope"] = "https://example.org"
                elif change == "blob":
                    assets[0]["git_blob_sha"] = "0" * 40
                else:
                    case["input_binding"]["demand"] = "../alternate.xml"
                with self.subTest(change=change), self.assertRaises(ValueError):
                    ref.review(case, folder, fetch=True)
            opened.assert_not_called()
            self.assertFalse(folder.exists())

    def test_missing_cache_and_corrupt_inputs_never_silently_refresh(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ref, "urlopen") as opened:
            folder = Path(tmp)
            with self.assertRaisesRegex(ValueError, "Missing cached"):
                ref.review(CASE, folder)
            path = folder / CASE["assets"][0]["file"]
            path.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "integrity mismatch"):
                ref.review(CASE, folder, fetch=True)
            opened.assert_not_called()
            self.assertEqual(path.read_bytes(), b"corrupt")

    def test_directory_with_an_asset_name_cannot_satisfy_a_fetch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ref, "urlopen") as opened:
            folder = Path(tmp)
            (folder / CASE["assets"][0]["file"]).mkdir()
            with self.assertRaisesRegex(ValueError, "regular input file"):
                ref.review(CASE, folder, fetch=True)
            opened.assert_not_called()

    def test_git_object_id_is_distinct_from_payload_digest(self):
        data = b"test content\n"
        asset = {**CASE["assets"][0], "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                 "git_blob_sha": "d670460b4b4aece5915caf5c68d12f560a9fe3e4"}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch.object(ref, "urlopen", return_value=io.BytesIO(data)):
                self.assertEqual(ref.read_asset(folder, asset, True), data)
            (folder / asset["file"]).write_bytes(data)
            with self.assertRaisesRegex(ValueError, "Git blob mismatch"):
                ref.read_asset(folder, {**asset, "git_blob_sha": "0" * 40}, False)


class HelloXMLTests(unittest.TestCase):
    # Minimal invented topology, independent of the upstream files and cache.
    def setUp(self):
        self.files = {
            "hello.sumocfg": b"""<sumoConfiguration>
                <input><net-file value="hello.net.xml"/><route-files value="hello.rou.xml"/></input>
                <gui_only><gui-settings-file value="hello.settings.xml"/></gui_only>
                <time><begin value="2"/><end value="8"/></time></sumoConfiguration>""",
            "hello.settings.xml": b"<viewsettings/>",
            "hello.nod.xml": b'<nodes><node id="A"/><node id="B"/><node id="C"/></nodes>',
            "hello.edg.xml": b'<edges><edge id="x" from="A" to="B"/><edge id="y" from="B" to="C"/></edges>',
            "hello.net.xml": b"""<net version="example"><location projParameter="!"/>
                <junction id="A"/><junction id="B"/><junction id="C"/>
                <edge id="x" from="A" to="B"/><edge id="y" from="B" to="C"/>
                <edge id="z" function="internal"/><connection from="x" to="y"/></net>""",
            "hello.rou.xml": b"""<routes><vType id="t"/><route id="r" edges="x y"/>
                <vehicle id="v" type="t" route="r" depart="2"/></routes>""",
        }
        self.assertEqual(ref.inspect_xml(self.files)["external_edges"], ["x", "y"])

    def test_reject_missing_repeated_displaced_or_unsafe_references(self):
        tag = b'<route-files value="hello.rou.xml"/>'
        for replacement in (b"", tag * 2, tag.replace(b"hello.", b"../hello."),
                            tag.replace(b"rou", b"net"), b"<other>" + tag + b"</other>"):
            files = self.files.copy()
            files["hello.sumocfg"] = files["hello.sumocfg"].replace(tag, replacement)
            with self.subTest(replacement=replacement), self.assertRaisesRegex(ValueError, "route-files"):
                ref.inspect_xml(files)

    def test_reject_broken_topology_and_demand(self):
        for name, old, new in (
            ("edg.xml", b'to="B"', b'to="C"'),
            ("nod.xml", b'id="B"', b'id="A"'),
            ("net.xml", b'<connection from="x" to="y"/>', b""),
            ("rou.xml", b'x y', b'y x'),
            ("rou.xml", b'x y', b'x z'),
            ("rou.xml", b'route="r"', b'route="missing"'),
            ("rou.xml", b'type="t"', b'type="missing"'),
            ("rou.xml", b'depart="2"', b'depart="8"'),
        ):
            path = "hello." + name
            self.assertIn(old, self.files[path])
            with self.subTest(name=name, old=old, new=new), self.assertRaises(ValueError):
                ref.inspect_xml({**self.files, path: self.files[path].replace(old, new)})
