"""Bounded SUMO package checks. The installed native comparison lives in tools/check_project_sumo.py."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from launcher.urban_mcp_launcher import project_sumo as sumo
from launcher.urban_mcp_launcher.projects import Projects

# Deliberately minimal parser inputs. These do not constitute a runnable SUMO network.
NET = b"""<net>
<edge id="a"><lane id="a_0" speed="12"/><lane id="a_1" speed="15"/></edge>
<tlLogic id="T" type="static"><phase duration="30" state="G"/></tlLogic>
<connection tl="T"/></net>"""
DEMAND = b'<routes><vehicle id="car" depart="1" color="red"><route edges="a"/></vehicle></routes>'


class ProjectSumo(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = Projects(self.root)
        self.pid = self.db.create("Synthetic grid")["project_id"]
        self.path = self.root / self.pid
        self.db.call("select_project", dict(project_id=self.pid))
        ring = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]
        area = dict(name="Synthetic", source_id="Example", crs="EPSG:4326", units="degree",
                    geometry=dict(type="Polygon", coordinates=[ring]))
        saved = self.db.call("set_study_area", dict(project_id=self.pid, boundary=area))
        self.area = saved["structuredContent"]["study_area"]
        self.folder = self.path / "inputs/sumo"
        self.folder.mkdir()
        self.model = dict(schema_version=1, project_id=self.pid, record_sha256=self.area["record_sha256"],
                          source_id="Fixture", license="Example", vintage="Synthetic", kind="synthetic",
                          coordinate_frame="Local Cartesian", units=sumo.UNITS, seed=37, teleport_s=300, end_s=60,
                          signal_ids=["T"], change=dict(edge="a", speed_m_s=5))
        self.write()

    def write(self, net=NET, demand=DEMAND, **changes):
        (self.folder / "model.net.xml").write_bytes(net)
        (self.folder / "demand.rou.xml").write_bytes(demand)
        record = dict(self.model, network_sha256=sha256(net).hexdigest(), demand_sha256=sha256(demand).hexdigest())
        record.update(changes)
        (self.folder / "binding.json").write_bytes(json.dumps(record).encode())

    def inspect(self):
        return sumo.package(self.path, self.area)

    async def status(self):
        result = await self.db.request("check_analysis_readiness", dict(project_id=self.pid, operation=sumo.OPERATION))
        return result["structuredContent"]["operations"][sumo.OPERATION]

    def test_only_lane_limits_change_and_exact_files_are_required(self):
        identity, rows, payload = self.inspect()
        self.assertEqual(identity["original_lane_speeds_m_s"], {"a_0": 12, "a_1": 15})
        self.assertEqual(payload["baseline"].encode(), NET)
        self.assertEqual(payload["demand"].encode(), DEMAND)
        self.assertEqual(payload["changed"].count('speed="5"'), 2)
        self.assertIn('duration="30"', payload["changed"])
        self.assertEqual(rows, {"car": 1})
        (self.folder / "extra.xml").touch()
        with self.assertRaises(sumo.DatasetError):
            self.inspect()

    def test_missing_fields_invalid_units_horizon_signal_order_or_changes(self):
        for key in self.model:
            self.write()
            path = self.folder / "binding.json"
            record = json.loads(path.read_bytes())
            del record[key]
            path.write_bytes(json.dumps(record).encode())
            with self.subTest(key=key), self.assertRaises(sumo.DatasetError):
                self.inspect()
        for changes in [dict(signal_ids=[]), dict(seed=True), dict(end_s=3601), dict(teleport_s=0),
                        dict(change=dict(edge="a", speed_m_s=13)), dict(units=dict(sumo.UNITS, speed="km/h")),
                        dict(project_id="0" * 32), dict(record_sha256="0" * 64), dict(demand_sha256="0" * 64)]:
            self.write(**changes)
            with self.subTest(changes=changes), self.assertRaises(sumo.DatasetError):
                self.inspect()

    def test_external_and_unsupported_inputs_refused(self):
        for data in [b'<!DOCTYPE routes>' + DEMAND, b'<routes><include href="more.xml"/></routes>',
                     DEMAND.replace(b'depart="1"', b'depart="60"'), DEMAND.replace(b'edges="a"', b'edges=""'),
                     DEMAND.replace(b'depart="1"', b'depart="triggered"')]:
            self.write(demand=data)
            with self.assertRaises(sumo.DatasetError):
                self.inspect()
        self.write(net=NET.replace(b"static", b"actuated"))
        with self.assertRaises(sumo.DatasetError):
            self.inspect()

    async def test_opt_in_native_failures_policy_and_drift(self):
        self.assertNotIn(sumo.NAME, {t["name"] for t in self.db.catalog()["tools"]})
        self.assertEqual((await self.status())["blockers"][0]["code"], "missing_runtime")
        self.db.sumo = Mock()
        self.db.sumo._session_target.return_value = ("docker", "remote")
        self.db.sumo._probe.return_value = "tcp://remote"
        self.assertIn(sumo.NAME, {t["name"] for t in self.db.catalog()["tools"]})
        args = dict(project_id=self.pid, package_sha256=self.inspect()[0]["package_sha256"])
        with patch.object(sumo.subprocess, "run") as launch:
            failed = await self.status()
            self.assertEqual(failed["blockers"][0]["code"], "native_preflight")
            self.assertNotIn("next_call", failed)
            self.assertEqual({b["code"] for b in failed["interpretation_blockers"]},
                             {"missing_counts", "missing_calibration"})
            self.write(seed=38)
            changed = await self.db.request(sumo.NAME, args)
            self.assertIn("current package", changed["content"][0]["text"])
            self.write()
            for operation in ("sumo_scenario", "export_results"):
                restrictions = dict(schema_version=1, deny={"sumo": [operation]})
                (self.path / "inputs/use-restrictions.json").write_bytes(json.dumps(restrictions).encode())
                self.assertEqual((await self.status())["blockers"][0]["code"], "use_restriction")
                self.assertTrue((await self.db.request(sumo.NAME, args))["isError"])
            launch.assert_not_called()
        self.assertFalse(list((self.path / "outputs").iterdir()))

    def test_censored_pairs_teleport_exclusions_and_unreconciled_events(self):
        def trip(key, depart, arrival, vaporized=""):
            return dict(id=key, depart=depart, arrival=arrival, duration=arrival-depart,
                        vaporized=vaporized, departDelay=depart)

        def run(trips, ids):
            return dict(trips=trips, teleports=len(ids), collisions=2, emergency_stops=1, warnings=["warning"],
                        teleport_ids=ids, network_sha256="synthetic", demand_sha256="synthetic")

        schedule = dict.fromkeys("abcdef", 0)
        first = run([trip("a", 1, 10), trip("b", 0, 9), trip("c", 0, -1, "end"), trip("d", -1, -1, "end"),
                     trip("e", 0, -1, "vaporizer")], ["b"])
        second = run([trip("a", 3, 15), trip("b", 0, 5)], [])
        pair = dict(baseline=first, changed=second)
        report, rows = sumo.compare(schedule, pair)
        self.assertEqual(report["censored_pairs"], 4)
        self.assertEqual(report["teleport_excluded_pairs"], 1)
        self.assertEqual(report["compared_pairs"], 1)
        self.assertEqual(report["mean_scheduled_to_arrival_delta_s"], 5)
        self.assertEqual(report["quality"]["baseline"]["collisions"], 2)
        self.assertEqual([rows["baseline"][k]["state"] for k in "cdef"],
                         ["unfinished", "undeparted", "removed", "missing"])
        self.assertIsNone(rows["baseline"]["c"]["duration_s"])
        second["teleports"] = 1
        report, _ = sumo.compare(schedule, pair)
        self.assertIsNone(report["mean_scheduled_to_arrival_delta_s"])
        self.assertEqual(report["compared_pairs"], 0)
        second["trips"].append(trip("a", 0, 20))
        with self.assertRaises(sumo.DatasetError):
            sumo.compare(schedule, pair)
