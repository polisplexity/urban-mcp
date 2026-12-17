"""Auditable interval membership and exclusion accounting without the model runtime."""
import csv
import hashlib
import json
from pathlib import Path
import unittest

from urban_mcp_sumo.departures import check_pair, group_departures, summarize


def pair(key, delta=0, insertion=0, censored=False, teleport=False):
    use = not censored and not teleport
    return {"vehicle_id": key, "matched_arrived": str(not censored), "eligible_paired_comparison": str(use),
            "baseline_state": "arrived", "works_state": "unfinished" if censored else "arrived",
            "teleport_warning_either_run": str(teleport),
            "scheduled_to_arrival_delta_s": str(float(delta)) if use else "",
            "in_network_duration_delta_s": str(float(delta - insertion)) if use else "",
            "insertion_delay_delta_s": str(float(insertion)) if use else "",
            "increased_over_30s": str(delta > 30) if use else ""}


class DepartureTests(unittest.TestCase):
    def test_fractional_departures_boundaries_and_short_tail(self):
        schedule = {"a": 900, "b": 959.99, "c": 960, "d": 1080.25}
        result = group_departures(schedule, [pair(k) for k in reversed(schedule)], 900, 1090, 1)
        self.assertEqual([(w["from_s"], w["until_s"], w["scheduled"]) for w in result],
                         [(900, 960, 2), (960, 1020, 1), (1020, 1080, 0), (1080, 1090, 1)])
        self.assertIsNone(result[2]["mean_elapsed_delta_s"])

    def test_incomplete_takes_precedence_over_teleport(self):
        result = summarize([pair("a", censored=True, teleport=True), pair("b", teleport=True)], 0, 60)
        self.assertEqual(result["scheduled"], 2)
        self.assertEqual(result["works_states"], {"arrived": 1, "unfinished": 1})
        self.assertEqual(result["excluded_incomplete"], 1)
        self.assertEqual(result["excluded_completed_with_teleport"], 1)
        self.assertEqual(result["eligible"], 0)
        for key in ("mean_elapsed_delta_s", "mean_insertion_delta_s", "mean_in_network_delta_s"):
            self.assertIsNone(result[key])

    def test_signed_strict_thresholds_and_insertion(self):
        result = summarize([pair("a", 30), pair("b", -30), pair("c", 31, 35), pair("d", -30.25)], 0, 60)
        self.assertEqual((result["increased_over_30s"], result["decreased_over_30s"]), (1, 1))
        self.assertEqual(result["mean_elapsed_delta_s"], 0.1875)
        self.assertEqual(result["mean_insertion_delta_s"], 8.75)
        self.assertEqual(result["mean_in_network_delta_s"], -8.5625)

    def test_duplicate_missing_outside_and_unexpected_ids(self):
        for batch in ([], [pair("a"), pair("a")], [pair("b")]):
            with self.assertRaises(ValueError):
                group_departures({"a": 901}, batch, 900, 960, 1)
        for time in (899.99, 960, float("nan")):
            with self.assertRaises(ValueError):
                group_departures({"a": time}, [pair("a")], 900, 960, 1)
        for value in (0, True, 1.2, 31):
            with self.assertRaises(ValueError):
                group_departures({}, [], 900, 960, value)

    def test_changed_metrics_or_flags(self):
        a = dict(arrival="180", duration="80", departDelay="0", state="arrived", teleport_warning_seen="False")
        b = dict(a, arrival="214", duration="79", departDelay="35")
        record = pair("a", 34, 35)
        check_pair(record, a, b)
        for field in ("increased_over_30s", "teleport_warning_either_run", "insertion_delay_delta_s",
                      "works_state", "scheduled_to_arrival_delta_s", "eligible_paired_comparison"):
            with self.assertRaises(ValueError):
                check_pair({**record, field: "changed"}, a, b)

    def test_both_published_comparisons_reproduce_the_five_minute_tables(self):
        base = Path(__file__).resolve().parents[1] / "cases/two-city-sumo"
        recipe = json.loads((base / "recipe.json").read_bytes())
        for city in ("bologna", "ingolstadt"):
            folder = base / "evidence" / city
            def read(name):
                with (folder / name).open(encoding="utf-8", newline="") as stream:
                    return list(csv.DictReader(stream))
            cfg = recipe["cities"][city]
            reference = json.loads((folder / "departures-20261216.json").read_bytes())
            comparison = json.loads((folder / "comparison.json").read_bytes())
            self.assertEqual(hashlib.sha256((folder / "comparison.csv").read_bytes()).hexdigest(),
                             reference["comparison_sha256"])
            paths = [{r["vehicle_id"]: r for r in read(label + "-cohort.csv")} for label in ("baseline", "works")]
            schedule = {k: float(r["scheduled_depart"]) for k, r in paths[0].items()}
            self.assertEqual(schedule, {k: float(r["scheduled_depart"]) for k, r in paths[1].items()})
            rows = read("comparison.csv")
            for r in rows:
                check_pair(r, *(p[r["vehicle_id"]] for p in paths))
            bounds = cfg["cohort_begin"], cfg["cohort_end"]
            self.assertEqual(reference["windows"], group_departures(schedule, rows, *bounds, 5))
            self.assertEqual(reference["corridor_total"], summarize(rows, *bounds))
            for key in ("works_model_quality", "baseline_model_quality", "target_edge_id", "comparison_sha256"):
                self.assertEqual(reference[key], comparison[key])
