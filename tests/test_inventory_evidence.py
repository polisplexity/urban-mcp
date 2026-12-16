"""Reconcile district artifacts and historical answer claims without running a host."""
import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import unittest


CASE = Path(__file__).resolve().parents[1] / "cases/helsinki-service-inventory"
EVIDENCE = CASE / "evidence"
REVIEW = json.loads((EVIDENCE / "review-20261216.json").read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class InventoryEvidence(unittest.TestCase):
    def test_historical_inputs_and_observations(self):
        lock = json.loads((CASE / "snapshot.lock.json").read_bytes())
        self.assertEqual(REVIEW["snapshot"], lock["snapshot"])
        self.assertEqual(REVIEW["archive_sha256"], lock["sha256"])
        answers = REVIEW["archived_answers"]
        self.assertFalse(answers["new_host_runs"])
        self.assertEqual(answers["task_sha256"], sha(CASE / "agent-task.md"))
        self.assertEqual(answers["agents_json_sha256"], sha(EVIDENCE / "agents.json"))
        for host in ("codex", "hermes"):
            self.assertEqual(answers[host]["answer_sha256"], sha(EVIDENCE / f"{host}-answer.md"))

    def test_all_district_rows_match_the_two_hosts_and_native_hashes(self):
        historical = json.loads((EVIDENCE / "agents.json").read_bytes())
        stats = REVIEW["reconciliation"]
        for label, category in (("library", 813), ("health", 703)):
            with self.subTest(label=label):
                result = stats["selections"][label]
                self.assertEqual(result["service_id"], category)
                file = EVIDENCE / f"districts-{label}-20261216.csv"
                original = next(c for c in historical["artifact_comparisons"] if c["service_id"] == category)
                self.assertEqual(sha(file), result["native_and_mcp_csv_sha256"])
                self.assertEqual(sha(file), original["native_csv_sha256"])
                for host in ("codex", "hermes"):
                    self.assertEqual(sha(file), original["agents"][host]["csv_sha256"])
                with file.open(encoding="utf-8", newline="") as stream:
                    rows = list(csv.DictReader(stream))
                self.assertEqual(len(rows), 34)
                self.assertEqual(len({r["district_id"] for r in rows}), 34)
                self.assertEqual(sum(int(r["registered_units"]) for r in rows), original["native_units"])
                self.assertEqual(sum(int(r["population_2025"]) for r in rows), stats["population_districts"])
                rates = []
                for row in rows:
                    exact = Fraction(10000 * int(row["registered_units"]), int(row["population_2025"]))
                    self.assertLessEqual(abs(exact - Fraction(row["units_per_10000_residents"])),
                                         Fraction(1, 2_000_000))
                    rates.append((exact, row["district_id"]))
                zeros = sorted(key for rate, key in rates if rate == 0)
                self.assertEqual(zeros, result["zero_districts"])
                self.assertEqual(len(zeros), 4 if label == "library" else 13)
                positive = [key for rate, key in sorted(rates) if rate > 0]
                self.assertEqual(positive[:3], result["three_lowest_positive_ids"])
                if label == "library":
                    hermes = REVIEW["archived_answers"]["hermes"]
                    self.assertFalse(hermes["library_positive_order_matches"])
                    self.assertEqual(positive[2], hermes["actual_third_positive_library_district"])
                    self.assertEqual(positive.index(hermes["reported_third_positive_library_district"]) + 1,
                                     hermes["actual_positive_position"])

    def test_separate_case_replay_from_product_qualification(self):
        self.assertFalse(REVIEW["product_qualified"])
        self.assertEqual(len(REVIEW["local_copy_tests"]), 6)
        for observation in REVIEW["local_copy_tests"].values():
            self.assertTrue(observation["before"]["prepared"])
            self.assertFalse(observation["after"]["prepared"])
            self.assertFalse(observation["after"]["catalog_accepted"])
        self.assertTrue(REVIEW["restored_control_passed"])
