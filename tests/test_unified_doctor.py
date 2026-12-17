"""Read-only gateway diagnostics with an isolated, inert installation."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import unified_mcp as gateway


class DoctorTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "isolated checkout"
        self.data = self.root / ".urban-mcp/unified"
        self.catalog = self.data / "catalog.json"
        self.enterContext(patch.multiple(gateway, ROOT=self.root, DATA=self.data, CATALOG=self.catalog))
        self.enterContext(patch.dict(os.environ, {gateway.CONTEXT_ENV: "local-test"}))
        self.which = self.enterContext(patch.object(gateway.shutil, "which", return_value="docker"))
        self.run = self.enterContext(patch.object(gateway.subprocess, "run", side_effect=self.probe))
        self.images = []
        for key in gateway.MAIN:
            module = "case" if key == "municipal" else key
            case = "helsinki-service-inventory" if key == "municipal" else "two-city-" + key
            self.touch(self.root / ("urban_mcp_" + module) / "__main__.py")
            self.touch(self.root / "cases" / case / "recipe.json")
            self.images.append("urban-mcp-" + ("inventory" if key == "municipal" else key) + ":dev")
        self.touch(self.root / "compose.yaml")
        self.touch(self.root / "urban_mcp_walking/local_server.py")
        for name in ("compose.yaml", "binding.py", "trip.py"):
            self.touch(self.root / "cases/sumo-reference-hello" / name)
        self.touch(self.root / "tools/reference_case.py")
        for key, (folder, service) in gateway.CASES.items():
            self.touch(self.root / "cases" / folder / "compose.yaml", "name: test-" + key)
            self.images.append(f"test-{key}-{service}:latest")
        for _, folder, files in gateway._required_inputs():
            for name in files:
                self.touch(folder / name)
        self.touch(gateway.toolkit_python())
        toolkit = self.root.parent / "urban-mcp-toolkit"
        for name in ("server.py", "adapters/shapely.py"):
            self.touch(toolkit / "src/urban_mcp_toolkit" / name)
        for pkg in ("mcp", "shapely", "urban_mcp_toolkit"):
            (toolkit / ".venv/Lib/site-packages" / (pkg + "-1.dist-info")).mkdir(parents=True)
        catalog = {key: {**{f: [] for f in gateway.FAMILIES.values()}, "instructions": "", "server": {},
                         "tools": [{"name": key, "inputSchema": {"type": "object"}}]}
                   for key in gateway.SERVICES}
        self.touch(self.catalog, json.dumps(catalog))

    @staticmethod
    def touch(path, value="fixture"):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(value, encoding="utf-8")

    def probe(self, args, **kwargs):
        if args[1:3] == ["context", "inspect"]:
            return subprocess.CompletedProcess(args, 0, stdout=b"local-test\n", stderr=b"")
        self.assertEqual(args[:3], ["docker", "--context", "local-test"])
        self.assertIn(args[3:5], (["image", "ls"], ["compose", "version"]))
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        result = "5.0" if args[3] == "compose" else "\n".join(self.images)
        return subprocess.CompletedProcess(args, 0, stdout=result.encode(), stderr=b"private diagnostics")

    def check(self, ok, modules=gateway.SERVICES):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(gateway.doctor(True, modules), 0 if ok else 1)
        text = output.getvalue()
        self.assertNotIn("private diagnostics", text)
        self.assertNotIn("isolated checkout", text)
        report = json.loads(text)
        self.states = report["modules"]
        self.assertIs(report["ok"], ok)
        ids = [check["id"] for check in report["checks"]]
        self.assertEqual(len(ids), len(set(ids)))
        failed = {check["id"] for check in report["checks"] if not check["ok"]}
        self.assertEqual(failed, {check["id"] for check in report["checks"] if check["action"]})
        return failed

    def select(self, *modules):
        data = json.loads(self.catalog.read_bytes())
        self.touch(gateway.catalog_path(modules), json.dumps({k: data[k] for k in modules}))
        return modules

    def test_scope_ignores_missing_toolkit_and_detects_image_recovery(self):
        gateway.toolkit_python().unlink()
        modules = self.select("bim", "land")
        image = "test-bim-bim:latest"
        self.images.remove(image)
        self.assertEqual(self.check(False, modules), {"image.bim"})
        self.assertEqual(self.states["bim"], "unavailable")
        self.assertEqual(self.states["land"], "available")
        self.assertEqual(self.states["registry"], "unconfigured")
        self.images.append(image)
        self.assertEqual(self.check(True, modules), set())
        self.assertEqual(self.states["bim"], "available")
        self.assertEqual(self.check(False), {"toolkit.environment"})

    def test_no_docker_for_toolkit(self):
        (self.root.parent / "urban-mcp-toolkit/.venv/Lib/site-packages/shapely-1.dist-info").rmdir()
        self.assertEqual(self.check(True, self.select("registry")), set())
        self.assertEqual(self.check(False, self.select("registry", "shapely")), {"toolkit.geometry"})
        self.assertEqual(self.states["registry"], "available")
        self.assertEqual(self.states["shapely"], "unavailable")
        self.run.assert_not_called()

    def test_shared_images_and_reference_inputs(self):
        self.images.remove("urban-mcp-walking:dev")
        self.images.remove("urban-mcp-sumo:dev")
        (self.root / ".urban-mcp/cases/sumo-reference-hello/inputs/hello.sumocfg").unlink()
        self.assertEqual(self.check(False, self.select("local", "trip")),
                         {"image.walking", "image.sumo", "inputs.hello"})
        self.assertEqual(self.states["local"], "unavailable")
        self.assertEqual(self.states["trip"], "unavailable")
        self.assertEqual(self.states["sumo"], "unconfigured")

    def test_complete_and_missing_image(self):
        self.assertEqual(self.check(True), set())
        self.assertEqual(self.run.call_count, 3)
        self.images.remove("urban-mcp-sumo:dev")
        self.assertEqual(self.check(False), {"image.sumo"})

    def test_missing_explicit_context_does_not_probe_another_engine(self):
        with patch.dict(os.environ, {gateway.CONTEXT_ENV: "absent"}):
            self.assertIn("docker.context", self.check(False))
        self.assertEqual(self.run.call_count, 1)

    def test_no_docker_no_process(self):
        self.which.return_value = None
        self.assertIn("docker.cli", self.check(False))
        self.run.assert_not_called()

    def test_no_daemon_output_on_error(self):
        self.run.side_effect = subprocess.TimeoutExpired(["private diagnostics"], 10)
        self.assertIn("docker.context", self.check(False))

    def test_missing_toolkit_inputs_and_catalog_are_not_recreated(self):
        gateway.toolkit_python().unlink()
        self.catalog.unlink()
        (self.data / "24REDMET.zip").unlink()
        self.assertEqual(self.check(False), {"toolkit.environment", "inputs.temperature", "catalog"})
        self.assertFalse(self.catalog.exists())
        self.assertFalse((self.data / "24REDMET.zip").exists())

    def test_corrupt_catalog_and_human_readable_help(self):
        self.catalog.write_text("broken", encoding="utf-8")
        self.assertEqual(self.check(False), {"catalog"})
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(gateway.doctor(), 1)
        self.assertIn("FAIL catalog Run refresh", output.getvalue())
        self.assertEqual(self.catalog.read_text(encoding="utf-8"), "broken")
