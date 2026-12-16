"""A synthetic publisher tree for the offline input check. No simulator is run."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tools.check_sumo_binding import check_binding


CONFIG = """<configuration>
  <input>
    <net-file value="network.xml"/>
    <route-files value="cars.xml, buses.xml"/>
    <additional-files value="types.xml, stops.xml, signals.xml, zones.poly.xml.gz"/>
    <gui-settings-file value="display.xml"/>
  </input>
  <time><begin value="0"/><end value="900"/></time>
  <processing><step-length value="0.25"/><time-to-teleport value="300"/></processing>
</configuration>"""


class SumoBinding(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.recipe = self.root / "proposal.json"
        self.inputs = self.root / "inputs"
        (self.inputs / "model").mkdir(parents=True)
        self.case = {
            "config": "model/run.sumocfg", "network": "model/network.xml",
            "routes": ["model/cars.xml", "model/buses.xml"],
            "additional": ["model/types.xml", "model/stops.xml", "model/signals.xml"],
            "excluded_optional_files": ["display.xml", "zones.poly.xml.gz"],
            "begin": 60, "cohort_begin": 120, "cohort_end": 300, "depart_end": 300, "end": 600,
            "step_length": 0.25, "processing": {"time-to-teleport": "300"},
            "license": "MIT", "attribution": "Urban MCP synthetic inputs",
            "publisher_repository": "example/fixture", "publisher_commit": "test-version",
            "model_date": "invented", "assets": [],
        }
        self.proposal = {"seed": 37, "cities": {"example": self.case}}
        for name in [self.case["network"], *self.case["routes"], *self.case["additional"]]:
            self.put(name, "<fixture/>")
        self.put(self.case["config"], CONFIG)

    def put(self, name, text):
        content = text.encode()
        (self.inputs / name).write_bytes(content)
        self.case["assets"] = [a for a in self.case["assets"] if a["file"] != name]
        self.case["assets"].append({"file": name, "bytes": len(content),
                                   "sha256": hashlib.sha256(content).hexdigest(),
                                   "url": "https://example.invalid/" + name})

    def check(self):
        self.recipe.write_text(json.dumps(self.proposal), encoding="utf-8")
        return check_binding(self.recipe, "example", self.inputs)

    def test_new_city_and_bounded_window_do_not_grant_admission(self):
        result = self.check()
        self.assertTrue(result["source_binding_checked"])
        self.assertEqual(result["asset_count"], 7)
        self.assertEqual(result["additional"], self.case["additional"])
        self.assertEqual(result["experiment_seed"], 37)
        self.assertEqual(result["publisher_step_length"], "0.25")
        for key in ("rights_reviewed", "simulation_executed", "calibration_revalidated",
                    "forecast_admitted", "product_qualified"):
            self.assertIs(result[key], False)

    def test_bologna_style_gui_and_explicit_experiment_step(self):
        source = CONFIG.replace('<gui-settings-file value="display.xml"/>', "")
        source = source.replace("</input>", '</input><gui_only><gui-settings-file value="display.xml"/></gui_only>')
        source = source.replace("configuration", "sumoConfiguration").replace('<step-length value="0.25"/>', "")
        self.put(self.case["config"], source)
        result = self.check()
        self.assertIsNone(result["publisher_step_length"])
        self.assertEqual(result["experiment_seconds"]["step_length"], 0.25)

    def test_changed_or_missing_assets_and_recovery(self):
        path = self.inputs / "model/signals.xml"
        path.write_bytes(b"<changed/>")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.check()
        path.unlink()
        with self.assertRaisesRegex(ValueError, "Missing local"):
            self.check()
        path.write_bytes(b"<fixture/>")
        self.assertTrue(self.check()["source_binding_checked"])

    def test_reordering_routes_or_signals_fails_even_with_valid_hashes(self):
        for name in ("routes", "additional"):
            self.case[name].reverse()
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "order"):
                self.check()
            self.case[name].reverse()

    def test_required_program_cannot_be_declared_optional(self):
        self.case["additional"].pop()
        self.case["excluded_optional_files"].append("signals.xml")
        with self.assertRaisesRegex(ValueError, "excluded"):
            self.check()

    def test_invalid_settings_and_rights(self):
        for key, value in (("processing", {}), ("step_length", 1), ("end", 901),
                           ("begin", -1), ("cohort_end", 301), ("cohort_begin", 300),
                           ("step_length", float("nan")), ("license", ""), ("attribution", " "),
                           ("network", "model/other.xml")):
            before = self.case[key]
            self.case[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.check()
            self.case[key] = before
        self.proposal["seed"] = True
        with self.assertRaisesRegex(ValueError, "seed"):
            self.check()

    def test_reject_unknown_inputs_and_ambiguous_xml(self):
        for entry in ('<net-file value="x"/>', '<weight-files value="x"/>',
                      '<include href="other.xml"/>', '<additional-files/>'):
            self.put(self.case["config"], CONFIG.replace("</input>", entry + "</input>"))
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                self.check()
        self.put(self.case["config"], "<!DOCTYPE configuration>" + CONFIG)
        with self.assertRaisesRegex(ValueError, "DTD"):
            self.check()

    def test_duplicates_omissions_and_paths_outside_tree(self):
        assets = self.case["assets"]
        assets.append(assets[0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.check()
        assets.pop()
        first = assets.pop(0)
        with self.assertRaisesRegex(ValueError, "undeclared"):
            self.check()
        for path in ("../outside", "/outside", "C:/outside", "model\\outside"):
            assets.append({**first, "file": path})
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "relative asset"):
                self.check()
            assets.pop()

    def test_linked_asset_cannot_substitute_for_an_original(self):
        path = self.inputs / "model/cars.xml"
        copy = self.root / "copy.xml"
        copy.write_bytes(path.read_bytes())
        path.unlink()
        try:
            path.symlink_to(copy)
        except OSError as error:
            self.skipTest(f"Local symlinks unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "Linked asset"):
            self.check()

    def test_cli_reports_blocked_configuration_and_nonzero_status(self):
        self.recipe.write_text('{"cities": {}, "cities": {}}', encoding="utf-8")
        tool = Path(__file__).resolve().parents[1] / "tools/check_sumo_binding.py"
        result = subprocess.run([sys.executable, "-B", str(tool), "--city", "example",
                                 "--recipe", str(self.recipe), "--inputs", str(self.inputs)],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIs(json.loads(result.stdout)["source_binding_checked"], False)
        self.assertIn("Duplicate entry", result.stdout)
