"""Context selection and bind argv tests, independent of Docker and host path syntax."""
import os
from pathlib import PurePosixPath, PureWindowsPath
from unittest import TestCase
from unittest.mock import call, patch

from tools import unified_mcp as gateway


class DockerContextTests(TestCase):
    def setUp(self):
        gateway._session_target.cache_clear()
        self.addCleanup(gateway._session_target.cache_clear)
        self.enterContext(patch.dict(os.environ, {"DOCKER_CONTEXT": "inherited"}))
        os.environ.pop(gateway.CONTEXT_ENV, None)
        self.enterContext(patch.object(gateway.shutil, "which", return_value="docker"))
        self.probe = self.enterContext(patch.object(gateway, "_probe"))

    def test_docker_selects_active_target_once_for_all_services(self):
        self.probe.side_effect = ["lab-02", "lab-02"]
        for key in gateway.SERVICES:
            if key in ("registry", "shapely"):
                continue
            argv, _ = gateway.launch(key)
            self.assertEqual(argv[:4], ["docker", "--context", "lab-02", "compose"])
        self.assertEqual(self.probe.call_args_list, [
            call(["docker", "context", "show"]),
            call(["docker", "context", "inspect", "--format", "{{.Name}}", "lab-02"]),
        ])
        self.assertEqual(os.environ["DOCKER_CONTEXT"], "inherited")

    def test_explicit_overrides_inherited_without_selecting_a_global_context(self):
        os.environ[gateway.CONTEXT_ENV] = "local.test_1"
        self.probe.return_value = "local.test_1"
        argv, _ = gateway.launch("hello")
        self.assertEqual(argv[1:3], ["--context", "local.test_1"])
        self.probe.assert_called_once_with(
            ["docker", "context", "inspect", "--format", "{{.Name}}", "local.test_1"])
        self.assertEqual(os.environ["DOCKER_CONTEXT"], "inherited")

    def test_invalid_override_cannot_fall_back_or_supply_flags(self):
        for invalid in ("", "--help", "one\ntwo", "name --debug", "ssh://private.example"):
            with self.subTest(value=invalid):
                os.environ[gateway.CONTEXT_ENV] = invalid
                self.assertEqual(gateway.docker_target(), ("docker", None))
        self.probe.assert_not_called()

    def test_missing_context_rejected_before_compose_but_toolkit_is_independent(self):
        self.probe.side_effect = ["missing", None]
        with self.assertRaisesRegex(RuntimeError, "Unknown Docker context"):
            gateway.launch("municipal")
        self.assertEqual(gateway.launch("shapely")[0][-2:], ["serve", "shapely"])
        self.assertEqual(self.probe.call_count, 2)

    def test_space_containing_paths_remain_single_arguments(self):
        self.probe.side_effect = ["default", "default"]
        for root in (PureWindowsPath(r"C:\Urban study\MCP test"), PurePosixPath("/opt/Urban study/MCP test")):
            data = root / "private layers"
            with self.subTest(path=root), patch.multiple(gateway, ROOT=root, DATA=data):
                argv, _ = gateway.launch("temperature")
                self.assertEqual(argv[argv.index("-f") + 1], str(root / "cases/urban-temperature/compose.yaml"))
                self.assertEqual(argv[argv.index("-v") + 1],
                                 str(data / "24REDMET.zip") + ":/data/24REDMET.zip:ro")
            with patch.object(gateway, "DATA", data):
                argv, env = gateway.launch("walking")
                self.assertEqual(env["URBAN_MCP_WALKING_WORKDIR"], str(data / "walking"))
                self.assertIn(str(gateway.ROOT / "urban_mcp_walking") + ":/opt/urban-mcp/urban_mcp_walking:ro", argv)
