"""Rebuild the screening results from published EPA-derived tables."""
import csv
import hashlib
import json
from pathlib import Path
import unittest

from urban_mcp_swmm.overflow import reported, screen


EVIDENCE = Path(__file__).resolve().parents[1] / "cases/two-city-swmm/evidence"


def row(node, volume):
    return dict(node_id=node, listed_flooding=str(volume is not None),
                flood_hours="0.01" if volume is not None else "0",
                peak_flood_rate_m3_s="0.017" if volume is not None else "0",
                flood_volume_m3=str(volume or 0))


def table(**values):
    return {node: row(node, value) for node, value in values.items()}


class OverflowScreen(unittest.TestCase):
    def test_inclusive_rising_falling_and_exact_ties(self):
        a = table(a=9, b=10, c=10, d=None, e=None)
        b = table(a=10, b=9, c=10, d=None, e=0)
        got = screen(a, b)
        self.assertEqual(got["at_or_above"], dict(both=1, baseline_only=1, capacity75_only=1, neither=2))
        self.assertEqual(got["listed"], dict(both=3, baseline_only=0, capacity75_only=1, neither=1))
        self.assertEqual([r["node_id"] for r in got["rows"]], ["a", "b", "c", "e"])
        self.assertEqual(got["rows"][0]["at_or_above"], "capacity75_only")
        self.assertEqual(got["rows"][1]["at_or_above"], "baseline_only")
        self.assertIsNone(got["rows"][-1]["baseline"])
        self.assertEqual(got["rows"][-1]["capacity75"], dict(volume_m3=0, hours=0.01, peak_m3_s=0.017))

    def test_invalid_cutoffs_and_denominators(self):
        for value in [False, True, 0, -1, 1.5, "10"]:
            with self.assertRaises(ValueError):
                screen(table(x=1), table(x=2), value)
        for a, b in [({}, {}), (table(x=1), table(y=1))]:
            with self.assertRaises(ValueError):
                screen(a, b)

    def test_report_precision_and_inconsistent_absences(self):
        for change in [dict(flood_hours="nan"), dict(flood_hours="73"), dict(peak_flood_rate_m3_s="-1"),
                       dict(flood_volume_m3="0.25"), dict(flood_volume_m3="inf"), dict(listed_flooding="no"),
                       dict(listed_flooding="False")]:
            with self.assertRaises(ValueError):
                reported({**row("n", 0), **change})

    def test_both_real_networks_and_threshold_sensitivity(self):
        for city, nodes, expected in [("odense", 1020, [5, 2, 2, 1, 1, 0]), ("utrecht", 311, [0]*6)]:
            path = EVIDENCE / city
            reference = json.loads((path / "overflow-20261216.json").read_bytes())
            inputs = []
            for key in ("baseline", "capacity75"):
                source = path / (key + "-nodes.csv")
                self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), reference[key]["nodes_sha256"])
                with source.open(encoding="utf-8", newline="") as stream:
                    rows = {r["node_id"]: r for r in csv.DictReader(stream)}
                self.assertEqual(len(rows), nodes)
                inputs.append(rows)
                summary = json.loads((path / (key + "-summary.json")).read_bytes())
                self.assertEqual(reference[key]["warnings"], len(summary["warnings"]))
                self.assertEqual(reference[key]["system_flooding_loss_m3"], summary["system_flooding_loss_m3"])
                self.assertEqual(reference[key]["listed_nodes"], summary["listed_flooding_nodes"])
                self.assertEqual(reference[key]["listed_zero_m3"], sum(
                    r["listed_flooding"] == "True" and float(r["flood_volume_m3"]) == 0 for r in rows.values()))
            for cutoff, count in zip([1, 10, 22, 23, 220, 221], expected, strict=True):
                result = screen(*inputs, cutoff)
                self.assertEqual(result["at_or_above"],
                                 dict(both=count, baseline_only=0, capacity75_only=0, neither=nodes-count))
                if cutoff == 10:
                    self.assertEqual(result, {k:reference[k] for k in result})

    def test_three_disappearing_listings_and_an_empty_report(self):
        def receipt(city):
            return json.loads((EVIDENCE / city / "overflow-20261216.json").read_bytes())
        rows = receipt("odense")["rows"]
        self.assertEqual([r["node_id"] for r in rows if r["capacity75"] is None],
                         ["G60F090", "G60F130", "G70F060"])
        self.assertEqual([(r["node_id"], r["baseline"]["volume_m3"]) for r in rows[:2]],
                         [("G70F100", 220), ("G70F030", 22)])
        self.assertEqual(receipt("utrecht")["rows"], [])
        self.assertEqual(receipt("utrecht")["listed"]["neither"], 311)
