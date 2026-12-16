"""Review Helsinki host evidence without launching any model or reading private profiles."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "cases/helsinki-service-inventory/evidence"
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import run_agent_check as runner


class HelsinkiLaunch(unittest.TestCase):
    def check_refusal(self, host, city, stale, message):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = root / ".urban-mcp" / (host + "-trial")
            if stale:
                data.mkdir(parents=True)
                (data / "active.json").write_text("previous run", encoding="utf-8")
            args = ["run_agent_check.py", host, "--capability", "inventory", "--city", city]
            with (patch.object(runner, "ROOT", root), patch.object(sys, "argv", args),
                  patch.object(runner.subprocess, "run", side_effect=AssertionError("Unexpected launch")),
                  patch.object(runner.shutil, "which", side_effect=AssertionError("Unexpected host lookup"))):
                with self.assertRaisesRegex(ValueError, message):
                    runner.main()
            self.assertFalse((root / ".urban-mcp/agent-evidence").exists())
            if stale:
                self.assertEqual((data / "active.json").read_text(encoding="utf-8"), "previous run")

    def test_cannot_label_helsinki_as_amsterdam(self):
        for host in ("codex", "hermes"):
            self.check_refusal(host, "amsterdam", False, "City is not supported")

    def test_previous_host_data_survives_rejected_reuse(self):
        for host in ("codex", "hermes"):
            self.check_refusal(host, "helsinki", True, "empty data directory")


class HelsinkiClientEvidence(unittest.TestCase):
    def test_archived_calls_link_service_to_run_and_csv_but_retain_only_prefixes(self):
        historical = json.loads((EVIDENCE / "agents.json").read_bytes())
        expected = {"Codex CLI": (25, 13, 16), "Hermes": (24, 12, 18)}
        helpers = {"list_prompts", "list_resources", "get_prompt", "read_resource"}
        self.assertEqual({h["host"] for h in historical["hosts"]}, set(expected))
        for host in historical["hosts"]:
            calls = [(c["tool"].split("__")[-1], c["arguments"], c["response_excerpt"]) for c in host["calls"]]
            numbers = len(calls), len({name for name, _, _ in calls} - helpers), sum(len(s) == 800 for _, _, s in calls)
            self.assertEqual(numbers, expected[host["host"]])
            for label, category in (("library", 813), ("health", 703)):
                table = (EVIDENCE / f"districts-{label}-20261216.csv").read_bytes()
                [(index, run)] = [(i, args["run_id"]) for i, (name, args, _) in enumerate(calls)
                                  if name == "inventory_by_district" and args.get("service_ids") == [category]]
                [excerpt] = [s for name, args, s in calls[index + 1:] if name == "read_case_artifact"
                             and args == {"run_id": run, "name": "district_inventory.csv"}]
                self.assertIn(hashlib.sha256(table).hexdigest(), excerpt)
                self.assertIn(table.decode().splitlines()[1], excerpt)
                self.assertNotIn(table.decode().splitlines()[-1], excerpt)
                self.assertEqual(len(excerpt), 800)

    def test_node_observation_matches_both_published_tables(self):
        raw = (EVIDENCE / "node-client-20261216.json").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "5b01db88ac429b801ebd866b2247e68c9db950d287892821305858f95faeaaca")
        receipt = json.loads(raw)
        lock = json.loads((EVIDENCE.parent / "snapshot.lock.json").read_bytes())
        self.assertEqual((receipt["archive_sha256"], receipt["snapshot"]), (lock["sha256"], lock["snapshot"]))
        self.assertEqual((receipt["requests"], len(set(receipt["tools"]))), (14, 6))
        self.assertEqual(receipt["rejections"], ["unknown ID", "missing artifact"])
        for key, code, count in (("library", 813, 46), ("health", 703, 23)):
            data = (EVIDENCE / f"districts-{key}-20261216.csv").read_bytes()
            result = receipt["tables"][key]
            self.assertEqual((result["service"], result["districts"], result["points"]), (code, 34, count))
            self.assertEqual((result["sha256"], result["bytes"]), (hashlib.sha256(data).hexdigest(), len(data)))
