"""Project SWMM input and runtime boundaries. See tools/check_project_swmm.py for the solver check."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from launcher.urban_mcp_launcher import project_swmm as swmm
from launcher.urban_mcp_launcher.projects import Projects
from tools.check_project_swmm import MODEL, RAIN, binding


class ProjectSWMM(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(self.root)
        self.pid = self.db.create("Synthetic drainage")["project_id"]
        self.path = self.root / self.pid
        self.db.call("select_project", dict(project_id=self.pid))
        ring = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]
        area = dict(name="Synthetic", source_id="Example", crs="EPSG:4326", units="degree",
                    geometry=dict(type="Polygon", coordinates=[ring]))
        saved = self.db.call("set_study_area", dict(project_id=self.pid, boundary=area))
        self.area = saved["structuredContent"]["study_area"]
        self.folder = self.path / "inputs/swmm"
        self.folder.mkdir()
        self.write()

    def write(self, inp=MODEL, rain=RAIN, **fields):
        model = binding(self.pid, self.area["record_sha256"], inp, rain)
        model.update(fields)
        (self.folder / "binding.json").write_bytes(json.dumps(model).encode())
        (self.folder / "model.inp").write_bytes(inp)
        (self.folder / "rain.dat").write_bytes(rain)

    def inspect(self):
        return swmm.package(self.path, self.area)

    def reject(self, **fields):
        self.write(**fields)
        with self.assertRaises(swmm.DatasetError):
            self.inspect()

    async def status(self):
        result = await self.db.request("check_analysis_readiness", dict(project_id=self.pid, operation=swmm.OPERATION))
        return result["structuredContent"]["operations"][swmm.OPERATION]

    def test_only_declared_diameter_changes(self):
        original = MODEL.replace(b"\n", b"\r\n").replace(b"0.50 0 0 0 1", b"0.50; original 0.50")
        self.write(inp=original, clock="UTC-06:00")
        identity, payload = self.inspect()
        self.assertEqual(identity["original_diameter_m"], 0.5)
        self.assertEqual(payload["baseline"].encode(), original)
        self.assertEqual(payload["changed"].encode(), original.replace(b"0.50", b"0.25", 1))
        self.assertEqual(payload["rainfall"].encode(), RAIN)
        self.assertEqual(identity["rain"]["total_mm"], 40)
        self.assertEqual(identity["rain"]["intervals"], 8)
        self.assertEqual(identity["rain"]["end_exclusive"], "2020-08-01T02:00:00")

    def test_paths_and_undeclared_inputs(self):
        for path in (b"../rain.dat", b"C:/data/rain.dat", b"/rain.dat", b"https://example.invalid"):
            self.reject(inp=MODEL.replace(b"rain.dat", path))
        for line in (b"[FILES]\nUSE HOTSTART other.hsf", b"[TIMESERIES]\nP FILE other",
                     b"[TEMPERATURE]\nFILE other", b"[LID_USAGE]\nexternal", b"[unknown]"):
            self.reject(inp=MODEL + line)
        self.reject(inp=MODEL.replace(b"CONTROLS NO", b"FILE other"))
        self.reject(inp=MODEL.replace(b"0.013", b"NaN"))
        self.reject(inp=MODEL.replace(b"RG VOLUME", b"RG INTENSITY"))
        self.reject(inp=MODEL.replace(b"S1 RG", b"S1 Other"))
        (self.folder / "extra").touch()
        self.reject()

    def test_rain_gaps_duplicates_units_and_stale_hashes(self):
        lines = RAIN.splitlines(keepends=True)
        for data in (b"", b"".join(lines[1:]), b"".join(lines[:-1]), lines[0] + RAIN,
                     RAIN.replace(b"00:30", b"00:29"), RAIN.replace(b"12", b"nan"),
                     RAIN.replace(b"18", b"-1"), RAIN + b"08/01/2020 02:00 0\n"):
            self.reject(rain=data)
        self.reject(units=dict(swmm.UNITS, rain="inch"))
        self.reject(rain_kind="estimated")
        self.reject(clock="local")
        self.reject(model_sha256="0" * 64)
        self.reject(record_sha256="1" * 64)
        self.reject(project_id="2" * 32)
        self.write()
        # Equal total rainfall, different event timing.
        (self.folder / "rain.dat").write_bytes(RAIN.replace(b" 12\n", b" 18\n").replace(b"00:45 18", b"00:45 12"))
        with self.assertRaises(swmm.DatasetError):
            self.inspect()

    def test_limits_and_change_definition(self):
        self.reject(change=dict(conduit="missing", diameter_m=0.25))
        self.reject(change=dict(conduit="C1", diameter_m=0.5))
        self.reject(change=dict(conduit="C1", diameter_m=True))
        for before, after in [(b"CMS", b"CFS"), (b"THREADS 1", b"THREADS 2"), (b"VARIABLE_STEP 0", b"VARIABLE_STEP 1"),
                              (b"00:00:05", b"00:00:00"), (b"REPORT_STEP 00:05:00", b"REPORT_STEP 00:00:01"),
                              (b"END_DATE 08/01", b"END_DATE 08/03"), (b"CIRCULAR", b"RECT_OPEN")]:
            self.reject(inp=MODEL.replace(before, after))

    async def test_fail_closed_without_rain_local_runtime_or_permission(self):
        self.assertNotIn(swmm.NAME, {t["name"] for t in self.db.catalog()["tools"]})
        self.assertEqual((await self.status())["blockers"][0]["code"], "missing_runtime")
        self.db.swmm = Mock()
        self.db.swmm._session_target.return_value = ("docker", "remote")
        self.db.swmm._probe.return_value = "tcp://remote"
        baseline = self.inspect()[0]["package_sha256"]
        args = dict(project_id=self.pid, package_sha256=baseline)
        with patch.object(swmm.subprocess, "run") as launch:
            failed = await self.status()
            self.assertFalse(failed["ready"])
            self.assertEqual(failed["blockers"][0]["code"], "native_preflight")
            self.assertEqual(failed["interpretation_blockers"][0]["code"], "missing_calibration")
            (self.folder / "rain.dat").unlink()
            self.assertIn("rainfall", str((await self.status())["blockers"]))
            self.write(change=dict(conduit="C1", diameter_m=0.2))
            changed = await self.db.request(swmm.NAME, args)
            self.assertIn("current package", changed["content"][0]["text"])
            self.write()
            for operation in ("swmm_scenario", "export_results"):
                restrictions = dict(schema_version=1, deny={"swmm": [operation]})
                (self.path / "inputs/use-restrictions.json").write_bytes(json.dumps(restrictions).encode())
                self.assertEqual((await self.status())["blockers"][0]["code"], "use_restriction")
                self.assertTrue((await self.db.request(swmm.NAME, args))["isError"])
            launch.assert_not_called()
        self.assertFalse(list((self.path / "outputs").iterdir()))
