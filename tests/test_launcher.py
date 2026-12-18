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

from tools.check_launcher import answer, clean_environment, response_result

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

    def cli(self, *args, code=0, request=None, launcher="urban-mcp"):
        script = ("import sys; sys.argv.pop(0); sys.path.insert(0, '.'); "
                  "from urban_mcp_launcher.cli import main; sys.exit(main())")
        result = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", "-c", script, launcher, *args],
                                cwd=self.folder, input=json.dumps(request), env=self.env,
                                encoding="utf8", capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def executable(self):
        directory = "León & O'Brien" if os.name == "nt" else 'León & "East" \\ $HOME'
        path = self.folder / directory / ("urban-mcp.exe" if os.name == "nt" else "urban-mcp")
        path.parent.mkdir()
        path.touch()
        path.chmod(0o755)
        return path

    def test_setup_round_trip_keeps_client_settings_and_omits_environment(self):
        launcher = self.executable()
        home = self.folder / "client"
        home.mkdir()
        self.env.update(CODEX_HOME=str(home), HOME=str(home), USERPROFILE=str(home),
                        UNRELATED_SETTING="local-only", URBAN_MCP_MODULES="bim, walking")
        for name in ("config.toml", "settings.json"):
            (home / name).write_bytes(b"unrelated settings")
        for client, parse, section in (("codex", tomllib.loads, "mcp_servers"), ("json", json.loads, "mcpServers")):
            args = ("--runtime", self.runtime, "setup", "--client", client)
            text = self.cli(*args, "--dry-run", launcher=launcher)
            self.assertEqual(text, self.cli(*args, launcher=launcher))
            self.assertNotIn("local-only", text)
            entry = parse(text)[section]["urban_mcp"]
            self.assertEqual(entry["command"], str(launcher))
            self.assertEqual(entry["args"], ["--runtime", str(self.runtime), "serve"])
            self.assertEqual(entry["env"], {"URBAN_MCP_MODULES": "walking,bim"})
        self.assertEqual({p.name: p.read_bytes() for p in home.iterdir()},
                         {"config.toml": b"unrelated settings", "settings.json": b"unrelated settings"})
        self.assertEqual(list(self.runtime.iterdir()), [self.runtime / "cases"])

    def test_setup_rejects_invalid_paths_and_profiles(self):
        launcher = self.executable()
        args = ("setup", "--client", "codex", "--dry-run")
        directory = self.folder / "directory" / launcher.name
        directory.mkdir(parents=True)
        for invalid in (self.folder / launcher.name, directory, self.folder / "unrelated"):
            self.assertEqual(self.cli(*args, launcher=invalid, code=1), "")
        self.assertEqual(self.cli("--runtime", ".", *args, launcher=launcher, code=2), "")
        if os.name != "nt":
            launcher.chmod(0o644)
            self.assertEqual(self.cli(*args, launcher=launcher, code=1), "")
            launcher.chmod(0o755)
        self.env["URBAN_MCP_MODULES"] = "bim,unknown"
        self.assertEqual(self.cli("--runtime", self.runtime, *args, launcher=launcher, code=1), "")

    def test_linear_client_rejects_early_stale_and_contradictory_responses(self):
        reply = {"jsonrpc": "2.0", "id": 1, "result": {}}
        self.assertEqual(response_result(reply, 1), {})
        for fields, pending in (({"id": 2}, 1), ({}, 2), ({"id": True}, 1), ({"id": 1.0}, 1),
                                ({"error": {}}, 1), ({"method": "initialize"}, 1), ({"result": None}, 1)):
            with self.subTest(fields=fields, pending=pending), self.assertRaises(RuntimeError):
                response_result({**reply, **fields}, pending)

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

    def test_one_shot_failure_is_bounded_and_actionable(self):
        for params in ({"name": "private-path-token"}, {"name": "starter_load_summary", "arguments": {"profile": {}}}):
            response = self.cli("call", request=params, code=1)
            self.assertLess(len(response), 1024)
            self.assertNotIn("private-path-token", response)
            result = json.loads(response)
            self.assertTrue(result["isError"])
            self.assertNotIn("structuredContent", result)
            issue = result["_meta"]["org.polisplexity/error"]
            self.assertEqual(issue["code"], "invalid_input")
            self.assertFalse(issue["automatic_retry"])
            self.assertIn(issue["next_action"], result["content"][0]["text"])

    def test_export_recovers_and_never_replaces_existing_results(self):
        output = self.folder / "first result.json"
        args = ("call", "--output", output.name)
        request = dict(name="starter_load_summary", arguments={"profile": {}})
        self.assertTrue(json.loads(self.cli(*args, request=request, code=1))["isError"])
        self.assertFalse(output.exists())
        request["arguments"] = {}
        response = json.loads(self.cli(*args, request=request))
        saved = output.read_bytes()
        self.assertEqual(json.loads(saved), response["structuredContent"])
        self.assertEqual(json.loads(saved)["coincident_peak_kw"], 8)
        self.assertEqual(self.cli(*args, request={"name": "urban_catalog"}, code=1), "")
        self.assertEqual(output.read_bytes(), saved)

    def test_export_destination_belongs_to_local_operator(self):
        request = dict(name="starter_load_summary", arguments={"output": "unrequested.json"})
        self.assertTrue(json.loads(self.cli("call", request=request, code=1))["isError"])
        self.assertFalse((self.folder / "unrequested.json").exists())
        self.cli("call", "--output", "absent/out.json", request={"name": "urban_catalog"}, code=1)
        self.assertFalse((self.folder / "absent").exists())

    def test_smoke_requires_successful_structured_content(self):
        for result in ({"content": [{"type": "text", "text": "ok"}]}, {"structuredContent": {}},
                       {"structuredContent": [1]}, {"structuredContent": {"value": 8}, "isError": True}):
            with self.subTest(result=result), self.assertRaises(RuntimeError):
                answer(result)

    def test_smoke_home_starts_empty(self):
        env = clean_environment(self.folder)
        self.assertEqual(list(Path(env["HOME"]).iterdir()), [])
        self.assertEqual(env["PIP_CONFIG_FILE"], os.devnull)
        self.assertTrue({"URBAN_MCP_MODULES", "PYTHONPATH", "VIRTUAL_ENV", "PIP_INDEX_URL"}.isdisjoint(env))

    def test_http_declines_nonlocal_settings_and_operator_storage(self):
        for args in (["serve-http", "--bind", "0.0.0.0"], ["--projects-root", self.folder, "serve-http"],
                     ["--runtime", self.runtime, "serve-http"], ["--project-swmm", "serve-http"]):
            self.assertEqual(self.cli(*args, "--grants-stdin", code=2), "")
        self.assertEqual(self.cli("serve-http", code=2), "")
        self.assertEqual(self.cli("serve-http", "--grants-stdin", code=1), "")
        self.env["URBAN_MCP_MODULES"] = "bim"
        self.assertEqual(self.cli("serve-http", "--grants-stdin", code=2), "")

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
        storage = self.folder / "project storage"
        self.cli("--runtime", self.runtime, "--projects-root", storage, "call", code=1,
                 request={"name": "list_projects"})
        self.assertFalse(storage.exists())
        storage.mkdir()
        args = ("--runtime", self.runtime, "--projects-root", storage)
        settings = self.cli(*args, "setup", "--client", "codex", launcher=self.executable())
        entry = tomllib.loads(settings)["mcp_servers"]["urban_mcp"]
        self.assertEqual(entry["args"], [*map(str, args), "serve"])
        self.assertEqual(entry["env"], {"URBAN_MCP_MODULES": "bim"})
        self.assertFalse(list(storage.iterdir()))
        result = self.cli(*args, "call", request={"name": "urban_catalog"})
        self.assertEqual(set(json.loads(result)["structuredContent"]["modules"]), {"bim", "projects"})
        reply = self.cli(*args, "call", request={"name": "create_project", "arguments": {"name": "Hill"}})
        pid = json.loads(reply)["structuredContent"]["project"]["project_id"]
        self.assertTrue((storage / pid / "project.json").is_file())
        self.assertEqual(json.loads((folder / "bim.json").read_bytes()), catalog)
