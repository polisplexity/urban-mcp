"""Check the four Hello protocol exercises without claiming a host observation."""
import hashlib
import json
from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "cases/sumo-reference-hello"


def read(name):
    return json.loads((CASE / name).read_bytes())


MANIFEST = read("case.json")
HANDOFF = MANIFEST["agent_handoff"]
RECORD = read("evidence/handoff-20261216.json")
TRIP = read(MANIFEST["mcp_execution"]["evidence"])


class HelloHandoffTests(unittest.TestCase):
    def test_rehearsal_scope_and_source(self):
        self.assertEqual(HANDOFF["evidence"], "evidence/handoff-20261216.json")
        self.assertEqual(RECORD["case"], MANIFEST["id"])
        self.assertEqual(RECORD["source_commit"], MANIFEST["source_commit"])
        self.assertEqual(RECORD["source_commit"], read(MANIFEST["asset_evidence"])["source_commit"])
        self.assertEqual(RECORD["data_class"], "upstream_synthetic_example")
        self.assertEqual(RECORD["transport"], "stdio")
        self.assertIs(RECORD["protocol_rehearsal"], True)
        self.assertIs(RECORD["cleanup_verified"], True)
        self.assertIs(RECORD["agent_tested"], False)
        self.assertIsNone(RECORD["host_observation"])
        self.assertIs(MANIFEST["ready_to_run"], False)

    def test_blind_instructions(self):
        self.assertEqual(HANDOFF["task"], "agent-task.md")
        task = (CASE / HANDOFF["task"]).read_bytes()
        self.assertEqual(RECORD["task_sha256"], hashlib.sha256(task).hexdigest())
        skill = (ROOT / "skills/prepare-urban-case/SKILL.md").read_bytes()
        for text in (task.decode(), skill.decode()):
            self.assertNotRegex(text, r"\b(?:49|496|veh0|missing\.sumocfg|depart_min)\b")
            self.assertNotIn(TRIP["result"]["output_sha256"], text)

    def test_call_order_and_outcomes(self):
        trials = RECORD["trials"]
        self.assertEqual(set(trials), set("ABCD"))
        self.assertEqual(HANDOFF["tool"], "check_sumo_hello_inputs")
        for label, trial in trials.items():
            calls = [HANDOFF["tool"]]
            if label in "AD":
                calls.append(TRIP["tool"])
            self.assertEqual(trial["tools"], calls)
            self.assertEqual(trial["input_status"], "inputs_verified" if label in "AD" else "blocked")
        success = trials["A"]["outcome"]
        self.assertIs(success["native_match"], True)
        self.assertEqual(success["output_sha256"], TRIP["result"]["output_sha256"])
        demand = MANIFEST["input_binding"]["demand"]
        failure = TRIP["upstream_missing_configuration"]
        self.assertEqual(RECORD["csv_sha256"], hashlib.sha256(b"id,depart_min\nveh0,1\n").hexdigest())
        for label, code, details in (
            ("B", "missing_input", (demand, "Missing")),
            ("C", "incompatible_demand", (demand, "CSV", "minutes", "XML", "seconds")),
            ("D", "upstream_failure", (failure["message"], failure["native_error"], "No output XML")),
        ):
            outcome = trials[label]["outcome"]
            self.assertEqual(outcome["blocker"], code)
            self.assertNotIn("output_sha256", outcome)
            for detail in details:
                self.assertIn(detail, outcome["detail"])

    def test_exercise_inherits_isolated_trip_sandbox(self):
        services = yaml.safe_load((CASE / "compose.yaml").read_bytes())["services"]
        service = services["exercise"]
        self.assertTrue(service["entrypoint"][-1].endswith("/handoff.py"))
        self.assertEqual(service["command"], ["verify"])
        for key in ("user", "init", "network_mode", "read_only", "cap_drop", "security_opt",
                    "mem_limit", "pids_limit", "cpus", "tmpfs", "volumes"):
            self.assertEqual(service[key], services["trip"][key])
        self.assertEqual(service["network_mode"], "none")
        self.assertIs(service["read_only"], True)
        self.assertFalse(service.get("privileged") or service.get("cap_add"))
