"""Cross-check the original server contract, native settings and input inspection."""
import hashlib
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator
import yaml


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "cases/sumo-reference-hello"
RECORD = json.loads((CASE / "evidence/binding-20261216.json").read_bytes())
INPUTS = json.loads((CASE / "evidence/asset-review.json").read_bytes())
RESULT = RECORD["inspection"]["result"]


class HelloBindingTests(unittest.TestCase):
    def test_review_matches_image_and_reader(self):
        dockerfile = (ROOT / "adapters/sumo/Dockerfile").read_text(encoding="utf-8")
        self.assertIn(RECORD["source"] + "/tar.gz/" + RECORD["revision"], dockerfile)
        self.assertIn("eclipse_sumo-" + RESULT["sumolib"] + "-", dockerfile)
        self.assertEqual(hashlib.sha256((CASE / "binding.py").read_bytes()).hexdigest(),
                         RECORD["binding_sha256"])
        self.assertEqual(RESULT["source_commit"], INPUTS["source_commit"])
        self.assertEqual(RESULT["data_class"], "upstream_synthetic_example")
        self.assertFalse(any(RECORD[key] for key in ("agent_tested", "simulation_executed", "control_plan_executed")))
        self.assertFalse(RESULT["simulation_executed"])
        self.assertIsNone(RESULT["arrival_s"])

    def test_native_paths_clock_and_seed(self):
        original = INPUTS["input_checks"]
        settings = RECORD["native_settings"]
        for path, name in original["relative_files"].items():
            self.assertEqual(settings[path.split("/")[1]], "/inputs/" + name)
        self.assertEqual((int(settings["begin"]), int(settings["end"])),
                         (original["begin_s"], original["end_s"]))
        self.assertEqual((settings["seed"], settings["step-length"], settings["random"]), ("37", "1", "false"))
        self.assertEqual(settings["tripinfo-output"], "/work/tripinfo.xml")
        self.assertEqual(settings["statistic-output"], "/work/statistics.xml")
        self.assertEqual(RESULT["experiment_choices"], {"seed": 37, "step_length_s": 1, "gui": False})

    def test_real_upstream_schemas_and_nested_arguments(self):
        upstream = RECORD["upstream"]
        plan = RESULT["upstream_call_plan"]
        for call in plan:
            self.assertIn(call["name"], upstream["tools"])
            schema = upstream["schemas"][call["name"]]["input"]
            Draft202012Validator(schema).validate(call["arguments"])
        connect, step, state, close = plan
        self.assertEqual([connect["name"], step["name"], close["name"]], ["control_simulation"] * 3)
        self.assertEqual(connect["arguments"], {"action": "connect", "params": {
            "config_file": "/work/hello.run.sumocfg", "gui": False, "port": 8813, "timeout_s": 45}})
        self.assertEqual(RESULT["native_argv"], ["sumo", "-c", connect["arguments"]["params"]["config_file"],
                                                "--no-step-log", "true"])
        self.assertEqual(step["arguments"], {"action": "step", "params": {"step": 10000.0}})
        self.assertEqual(state, {"name": "query_simulation_state", "arguments": {"target": "simulation"}})
        self.assertEqual(close["arguments"], {"action": "disconnect"})
        self.assertFalse(upstream["invalid_action"]["isError"])
        self.assertIn("Unknown action", upstream["invalid_action"]["result"])

    def test_inspection_distinguishes_the_connector(self):
        self.assertEqual(RESULT["vehicle"], INPUTS["input_checks"]["vehicle"])
        self.assertEqual(RESULT["scheduled_departure_s"], INPUTS["input_checks"]["depart_s"])
        self.assertEqual([lane["edge"] for lane in RESULT["external_lanes"]], INPUTS["input_checks"]["external_edges"])
        self.assertEqual(sum(lane["length_m"] for lane in RESULT["external_lanes"]), RESULT["external_length_m"])
        self.assertEqual(RESULT["external_length_m"], 501.0)
        self.assertEqual(RESULT["internal_connector"], {"lane": ":2_0_0", "length_m": 0.1})
        self.assertTrue(RECORD["inspection"]["unknown_vehicle_rejected"])
        self.assertTrue(RECORD["inspection"]["recovery_matched"])

    def test_client_starts_only_the_offline_service(self):
        service = yaml.safe_load((CASE / "compose.yaml").read_bytes())["services"]["hello"]
        self.assertTrue(service["read_only"])
        self.assertEqual(service["network_mode"], "none")
        for volume in service["volumes"]:
            self.assertTrue(volume.endswith(":ro") if isinstance(volume, str) else volume["read_only"])
        config = json.loads((CASE / "mcp.json").read_bytes())["mcpServers"]["urban_mcp_hello"]
        self.assertEqual(config["command"], "docker")
        self.assertEqual(config["args"], ["compose", "-f", "cases/sumo-reference-hello/compose.yaml", "run",
                                          "--rm", "--no-deps", "-T", "hello", "serve"])
