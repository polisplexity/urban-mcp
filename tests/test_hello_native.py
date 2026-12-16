"""Offline checks of the native Hello SUMO result and its rejection rules."""
import importlib.util
import json
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET


CASE = Path(__file__).resolve().parents[1] / "cases/sumo-reference-hello"
RECORD = json.loads((CASE / "evidence/native-20261216.json").read_bytes())
RESULT = RECORD["result"]
SPEC = importlib.util.spec_from_file_location("hello_native", CASE / "native.py")
native = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native)


def outputs():
    trips = ET.Element("tripinfos")
    ET.SubElement(trips, "tripinfo", RESULT["trip"].copy())
    stats = ET.Element("statistics")
    for tag, attrs in RESULT["statistics"].items():
        ET.SubElement(stats, tag, attrs.copy())
    return trips, stats


class HelloNativeTests(unittest.TestCase):
    def test_native_receipt_matches_reviewed_binding_and_recovery(self):
        self.assertFalse(native.CASE["ready_to_run"])
        self.assertEqual(RECORD["case"], native.CASE["id"])
        self.assertEqual(RECORD["binding"]["binary_sha256"], native.CASE["native_baseline"]["binary_sha256"])
        for key in ("source_commit", "config_sha256", "native_argv", "data_class"):
            self.assertEqual(RECORD["binding"][key], native.PLAN[key])
        self.assertEqual(RECORD["binding"]["experiment"], native.PLAN["experiment_choices"])
        self.assertEqual(RECORD["limits"], native.LIMITS)
        self.assertTrue(RECORD["repeat_equal"])
        for name, code in (("baseline", 0), ("missing_config", 1), ("repeat", 0)):
            run = RECORD["runs"][name]
            self.assertEqual(run["exit_code"], code)
            self.assertTrue(run["removed"])
            self.assertGreater(run["elapsed_s"], 0)

    def test_comparison_excludes_local_build_id_and_elapsed_time_only(self):
        replay = json.loads(json.dumps(RECORD))
        replay["image_id"] = "other-build"
        replay["runs"]["repeat"]["elapsed_s"] += 1
        self.assertEqual(native.comparable(replay), native.comparable(RECORD))
        replay["result"]["trip"]["waitingTime"] = "2.00"
        self.assertNotEqual(native.comparable(replay), native.comparable(RECORD))

    def test_repeatability_keeps_simulated_time_and_trip_attributes(self):
        trips, stats = outputs()
        for start, end, elapsed in (("10.00", "10.01", "0.01"), ("20.00", "20.03", "0.03")):
            stats.find("performance").attrib.update(clockBegin=start, clockEnd=end, clockDuration=elapsed)
            self.assertEqual(native.normalized(trips, stats), RESULT)
        fields = ("id", "depart", "arrival", "duration", "routeLength")
        self.assertEqual(tuple(RESULT["trip"][field] for field in fields),
                         ("veh0", "1.00", "50.00", "49.00", "496.00"))
        self.assertEqual(RESULT["statistics"]["performance"],
                         {"begin": "0.00", "end": "10000.00", "duration": "10000.00"})

    def test_reject_wrong_unfinished_or_removed_vehicle(self):
        for key, value in (("id", "other"), ("arrival", "-1.00"), ("vaporized", "end")):
            trips, stats = outputs()
            trips.find("tripinfo").set(key, value)
            with self.subTest(field=key), self.assertRaises(ValueError):
                native.normalized(trips, stats)

    def test_reject_duplicate_trip_or_statistics_group(self):
        for index, tag in ((0, "tripinfo"), (1, "vehicles")):
            pair = outputs()
            root = pair[index]
            ET.SubElement(root, tag, root.find(tag).attrib.copy())
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                native.normalized(*pair)

    def test_reject_arrivals_outside_the_window(self):
        for arrival, duration in (("inf", "inf"), ("10001.00", "10000.00"), ("1.00", "0.00")):
            trips, stats = outputs()
            trips.find("tripinfo").attrib.update(arrival=arrival, duration=duration)
            with self.subTest(arrival=arrival), self.assertRaises(ValueError):
                native.normalized(trips, stats)

    def test_reject_bad_clock_counts_or_native_incidents(self):
        for tag, field, value in (
            ("performance", "end", "9999.00"),
            ("vehicles", "inserted", "0"),
            ("vehicleTripStatistics", "count", "2"),
            ("teleports", "total", "1"),
            ("safety", "collisions", "1"),
        ):
            trips, stats = outputs()
            stats.find(tag).set(field, value)
            with self.subTest(tag=tag, field=field), self.assertRaises(ValueError):
                native.normalized(trips, stats)
