"""Project walking isolation and refusal cases. Real stdio coverage is in tools/check_project_walking.py."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock

from launcher.urban_mcp_launcher import walking
from launcher.urban_mcp_launcher.layers import DatasetError
from launcher.urban_mcp_launcher.projects import Projects

GRID = Path(__file__).resolve().parents[1] / "cases/two-city-walking/fixtures/synthetic-grid"
AREA = dict(name="Test grid", source_id="Synthetic", municipal_code="fixture-01", crs="EPSG:4326", units="degree",
            geometry=dict(type="Polygon", coordinates=[[[2, 0], [4, 0], [4, 1], [2, 1], [2, 0]]]))
CHECK = "project_walking_preflight"
RUN = "project_walking_accessibility"
PAGE = "project_walking_read_artifact"


class WalkingBinding(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.projects = Projects(self.root)
        self.pid = self.projects.create("Walking")["project_id"]
        self.project = self.root / self.pid
        self.inputs = self.project / "inputs/walking"
        self.folder = self.inputs / "package"
        shutil.copytree(GRID, self.folder)
        self.projects.call("select_project", dict(project_id=self.pid))
        self.study = self.assign(AREA)
        self.original = dict(schema_version=1, record_sha256=self.study["record_sha256"],
                             lock_sha256=sha256((self.folder / "case.lock.json").read_bytes()).hexdigest(),
                             school_source="Synthetic schools", library_source="Synthetic library", max_snap_m=150)
        self.write()
        self.gateway = Mock()
        self.gateway.ROOT = self.root / "trusted"
        (self.gateway.ROOT / "urban_mcp_walking").mkdir(parents=True)
        self.gateway._session_target.return_value = ("docker", "local")
        self.gateway._probe.return_value = "unix:///var/run/docker.sock"
        self.worker = walking.Worker(self.gateway)
        self.service = self.worker.service
        self.service.start = AsyncMock()
        self.service.stop = AsyncMock()
        self.service.rpc = AsyncMock()
        self.service.proc.returncode = None
        self.projects.walking = self.worker

    def assign(self, boundary):
        response = self.projects.call("set_study_area", dict(project_id=self.pid, boundary=boundary))
        return response["structuredContent"]["study_area"]

    def write(self, **updates):
        (self.inputs / "binding.json").write_bytes(json.dumps(dict(self.original, **updates)).encode())

    async def call(self, tool, **kwargs):
        return await self.projects.request(tool, dict(project_id=self.pid, **kwargs))

    def response(self, **fields):
        result = json.loads((self.folder / "case.lock.json").read_bytes())
        result.update(product_qualified=False, input_checks_passed=True, integrity_verified=True, blockers=[])
        result.update(fields)
        self.service.rpc.return_value = dict(structuredContent=result)

    def test_local_mount_is_read_only_and_scoped(self):
        _, identity, _ = walking.binding(self.project, self.study)
        target = walking.workspace(self.project, identity, RUN)
        args, _ = walking.command(self.gateway, self.folder, target)
        mounts = [args[i + 1] for i, v in enumerate(args) if v == "--mount"]
        self.assertEqual(len(mounts), 4)
        self.assertIn(f"type=bind,source={self.folder},target=/data/local-case,readonly", mounts)
        self.assertEqual([m for m in mounts if not m.endswith(",readonly")],
                         [f"type=bind,source={target},target=/data/local-results"])
        self.assertEqual(args[args.index("--network") + 1], "none")
        self.assertEqual(args[args.index("--pull") + 1], "never")
        self.assertIn("--read-only", args)
        self.assertNotIn("synthetic-grid", str(args))
        self.gateway._probe.return_value = "ssh://remote"
        with self.assertRaises(DatasetError):
            walking.command(self.gateway, self.folder, target)

    async def test_starter_and_unselected_project_cannot_launch(self):
        projects = Projects(self.root)
        self.assertNotIn(CHECK, [t["name"] for t in projects.catalog()["tools"]])
        self.assertTrue((await projects.request(CHECK, dict(project_id=self.pid)))["isError"])
        self.projects.selected = None
        self.assertTrue((await self.call(CHECK))["isError"])
        self.service.start.assert_not_awaited()

    async def test_binding_rejects_substitution_or_changed_limits(self):
        for override in (dict(lock_sha256="0" * 64), dict(record_sha256="f" * 64), dict(max_snap_m=151),
                         dict(library_source=""), dict(school_source=None), dict(schema_version=True),
                         dict(path="../private-example")):
            self.write(**override)
            self.assertTrue((await self.call(CHECK))["isError"])
        self.write()
        (self.folder / "recipe.json").write_bytes(b"{}")
        self.assertTrue((await self.call(CHECK))["isError"])
        self.service.start.assert_not_awaited()

    async def test_links_and_extra_files_block_mount(self):
        extra = self.folder / "private-example"
        extra.write_bytes(b"unrelated")
        result = await self.call(CHECK)
        self.assertTrue(result["isError"])
        self.assertNotIn("private-example", str(result))
        extra.unlink()
        (self.inputs / "alias").hardlink_to(self.folder / "network.graphml")
        self.assertTrue((await self.call(CHECK))["isError"])
        self.service.start.assert_not_awaited()

    async def test_stale_study_wrong_code_and_outside_centre(self):
        for area in (dict(AREA, municipal_code="other"),
                     dict(AREA, geometry=dict(type="Polygon", coordinates=[[[0, 0], [1, 0], [0, 1], [0, 0]]]))):
            current = self.assign(area)
            self.assertTrue((await self.call(CHECK))["isError"])
            self.write(record_sha256=current["record_sha256"])
            self.assertTrue((await self.call(CHECK))["isError"])
        self.service.start.assert_not_awaited()

    async def test_only_approved_arguments_reach_server(self):
        for args in (dict(run_id="../bad"), dict(run_id="CON"), dict(run_id="ok", city="helsinki"),
                     dict(run_id="ok", max_snap_m=200), dict(run_id="ok", closures=[dict(u=True, v=2)]),
                     dict(run_id="ok", closures=[dict(u=1, v=2)] * 11)):
            self.assertTrue((await self.call(RUN, **args))["isError"])
        for args in (dict(offset=-1), dict(limit=True), dict(limit=50001), dict(name="../recipe.json")):
            self.assertTrue((await self.call(PAGE, run_id="ok", **args))["isError"])
        self.service.start.assert_not_awaited()
        self.response()
        result = await self.call(RUN, run_id="cut", closures=[dict(u=1, v=2)])
        self.assertIn("binding", result["structuredContent"])
        self.service.rpc.assert_awaited_once_with("tools/call", dict(name="walking_local_accessibility",
                arguments=dict(run_id="cut", closures=[dict(u=1, v=2)], city="synthetic-grid")))

    async def test_overview_preflight_blocker_and_use_policy(self):
        result = await self.call("check_analysis_readiness")
        self.assertEqual(result["structuredContent"]["operations"]["walking"]["status"], "needs_preflight")
        self.service.start.assert_not_awaited()
        self.response(input_checks_passed=False, blockers=[dict(code="disconnected", action="Check graph")])
        entry = (await self.call("check_analysis_readiness", operation="walking"))["structuredContent"]
        self.assertFalse(entry["operations"]["walking"]["ready"])
        self.assertEqual(entry["operations"]["walking"]["blockers"][0]["code"], "disconnected")
        self.assertFalse(list((self.project / "outputs").iterdir()))
        policy = self.project / "inputs/use-restrictions.json"
        policy.write_bytes(json.dumps(dict(schema_version=1, deny={"walking": ["walking"]})).encode())
        self.assertTrue((await self.call(RUN, run_id="base"))["isError"])
        self.assertEqual(self.service.rpc.await_count, 1)

    async def test_switch_closes_session_and_modified_binding_blocks_replay(self):
        self.response()
        saved = (await self.call(RUN, run_id="base"))["structuredContent"]["binding"]
        self.assertIsNotNone(self.worker.active)
        other = self.projects.create("Other")["project_id"]
        await self.projects.request("select_project", dict(project_id=other))
        self.assertIsNone(self.worker.active)
        self.assertTrue((await self.call(PAGE, run_id="base"))["isError"])
        await self.call("select_project")
        root = self.project / "outputs" / ("walking-" + saved["binding_sha256"])
        (root / "binding.json").write_bytes(b"{}")
        self.assertTrue((await self.call(PAGE, run_id="base"))["isError"])
        self.assertEqual(self.service.rpc.await_count, 1)

    async def test_backend_identity_and_diagnostics_are_checked(self):
        self.response(manifest_sha256="f" * 64)
        self.assertTrue((await self.call(CHECK))["isError"])
        self.response(product_qualified=True)
        self.assertTrue((await self.call(CHECK))["isError"])
        self.service.rpc.side_effect = RuntimeError("private-example")
        result = await self.call(CHECK)
        self.assertTrue(result["isError"])
        self.assertNotIn("private-example", str(result))
        self.assertIsNone(self.worker.active)
