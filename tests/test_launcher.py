"""Test the wheel source layout without a build backend, Docker or network."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.runtime = self.folder / "runtime with spaces"
        (self.runtime / "cases").mkdir(parents=True)
        build = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["tool"]["hatch"]["build"]
        for path in build["only-include"]:
            source = Path(path)
            destination = self.folder / build["targets"]["wheel"]["sources"][source.parts[0]] / source.relative_to(
                source.parts[0])
            destination.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / source, destination)
        self.env = os.environ.copy()
        self.env.pop("URBAN_MCP_MODULES", None)

    def cli(self, *args, code=0, request=None):
        script = "import sys; sys.path.insert(0, '.'); from urban_mcp_launcher.cli import main; sys.exit(main())"
        result = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", script, *args], cwd=self.folder,
                                input=json.dumps(request), env=self.env, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def test_doctor_and_sample_integrity(self):
        self.assertEqual(self.cli("version"), self.cli("--version"))
        self.assertTrue(json.loads(self.cli("doctor", "--json"))["ok"])
        example = self.folder / "urban_mcp_launcher/example.json"
        example.write_bytes(b"{}")
        self.assertFalse(json.loads(self.cli("doctor", "--json", code=1))["ok"])
        self.assertEqual(example.read_bytes(), b"{}")

    def test_synthetic_and_supplied_data_are_distinct(self):
        request = dict(name="starter_load_summary", arguments={})
        sample = json.loads(self.cli("call", request=request))["structuredContent"]
        self.assertTrue(sample["synthetic_example"])
        self.assertEqual(sample["contributions_kw"], {"school": 4, "library": 4})
        self.assertEqual(sample["peak_utc"], "2026-01-01T08:30:00Z")
        self.assertEqual(sample["energy_kwh"], 6.5)
        request["arguments"]["profile"] = dict(start_utc="2026-01-01T08:00:00Z", unit="kW",
                                               interval_minutes=60, series={"a": [8, 0], "b": [1, 7]})
        data = json.loads(self.cli("call", request=request))["structuredContent"]
        self.assertFalse(data["synthetic_example"])
        self.assertEqual((data["coincident_peak_kw"], data["peak_gap_kw"], data["energy_kwh"]), (9, 6, 16))

    def test_invalid_input_cannot_fall_back_to_demo(self):
        for arguments in ({"path": "example.json"}, {"profile": None}, {"profile": {}}):
            request = dict(name="starter_load_summary", arguments=arguments)
            self.assertTrue(json.loads(self.cli("call", request=request, code=1))["isError"])

    def test_runtime_selection_is_explicit(self):
        self.env["URBAN_MCP_MODULES"] = "bim"
        self.cli("doctor", code=2)
        self.cli("--runtime", ".", "doctor", code=2)
        self.cli("--runtime", str(self.runtime), "call", code=1, request={"name": "urban_catalog"})
        folder = self.runtime / ".urban-mcp/unified/profiles"
        folder.mkdir(parents=True)
        catalog = dict(bim=dict(tools=[{"name": "test_tool", "inputSchema": {}}], server={}, instructions="",
                                prompts=[], resources=[], resourceTemplates=[]))
        (folder / "bim.json").write_text(json.dumps(catalog), encoding="utf8")
        result = self.cli("--runtime", str(self.runtime), "call", request={"name": "urban_catalog"})
        self.assertEqual(json.loads(result)["structuredContent"]["modules"], {"bim": {"tools": ["test_tool"]}})
