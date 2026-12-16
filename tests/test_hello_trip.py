"""Check the synthetic Hello MCP trip against its native and inspection receipts."""
import hashlib
import json
from pathlib import Path
import unittest

import yaml


CASE = Path(__file__).resolve().parents[1] / "cases/sumo-reference-hello"


def read(name):
    return json.loads((CASE / name).read_bytes())


MANIFEST = read("case.json")
RECEIPT = read("evidence/trip-20261216.json")
SERVICES = yaml.safe_load((CASE / "compose.yaml").read_bytes())["services"]


class HelloTripTests(unittest.TestCase):
    def test_original_error_is_text_and_never_counts_as_a_result(self):
        source = read("evidence/binding-20261216.json")
        self.assertEqual(RECEIPT["revision"], source["revision"])
        self.assertEqual(RECEIPT["source"], source["source"])
        self.assertEqual(set(RECEIPT["upstream_operations"]), set(source["upstream"]["schemas"]))
        failed = RECEIPT["upstream_missing_configuration"]
        self.assertIs(failed["isError"], False)
        self.assertIn("FatalTraCIError", failed["message"])
        self.assertTrue(failed["no_xml"] and failed["process_cleanup"])
        missing = read("evidence/native-20261216.json")["runs"]["missing_config"]
        self.assertEqual(RECEIPT["native_missing_exit_code"], missing["exit_code"])
        self.assertEqual(failed["native_error"], missing["error"])
        self.assertEqual(RECEIPT["cancelled_actions"], ["connect", "disconnect"])
        for key in ("simulation_executed", "unknown_vehicle_rejected", "recovery_matched", "scratch_empty"):
            self.assertIs(RECEIPT[key], True)

    def test_trip_scope_remains_synthetic(self):
        execution = MANIFEST["mcp_execution"]
        self.assertEqual(execution["client"], "mcp.json")
        self.assertEqual(execution["evidence"], "evidence/trip-20261216.json")
        self.assertEqual(execution["tool"], "run_sumo_hello_trip")
        self.assertEqual(RECEIPT["tool"], execution["tool"])
        self.assertEqual(RECEIPT["result"]["data_class"], MANIFEST["data_class"])
        self.assertEqual(MANIFEST["data_class"], "upstream_synthetic_example")
        self.assertEqual(MANIFEST["mcp_binding_status"], "verified")
        self.assertIs(MANIFEST["ready_to_run"], False)
        self.assertIs(RECEIPT["agent_tested"], False)

    def test_trip_matches_native_output_and_reviewed_settings(self):
        native = read("evidence/native-20261216.json")
        plan = read("evidence/binding-20261216.json")["inspection"]["result"]
        result = RECEIPT["result"]
        trip = native["result"]["trip"]
        self.assertEqual(result["vehicle_id"], "veh0")
        self.assertEqual(result["vehicle_id"], trip["id"])
        self.assertEqual(result["vehicle_id"], plan["vehicle"])
        for field, attribute, expected in (
            ("departure_s", "depart", 1), ("arrival_s", "arrival", 50),
            ("duration_s", "duration", 49), ("distance_m", "routeLength", 496),
        ):
            with self.subTest(field=field):
                self.assertIn(type(result[field]), (int, float))
                self.assertEqual(result[field], expected)
                self.assertEqual(result[field], float(trip[attribute]))
        payload = json.dumps(native["result"], sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(result["output_sha256"], hashlib.sha256(payload).hexdigest())
        self.assertEqual(result["config_sha256"], native["binding"]["config_sha256"])
        self.assertEqual(result["config_sha256"], plan["config_sha256"])
        self.assertIs(result["native_match"], True)
        self.assertIs(result["process_cleanup"], True)

    def test_trip_only_writes_to_private_container_storage(self):
        service = SERVICES["trip"]
        self.assertEqual(service["user"], "65532:65532")
        self.assertTrue(service["init"])
        self.assertEqual(service["network_mode"], "none")
        self.assertTrue(service["read_only"])
        self.assertFalse(service.get("privileged") or service.get("cap_add"))
        self.assertIn("ALL", service["cap_drop"])
        self.assertIn("no-new-privileges:true", service["security_opt"])
        self.assertEqual(service["volumes"], SERVICES["hello"]["volumes"])
        for mount in service["volumes"]:
            self.assertTrue(mount.endswith(":ro") if isinstance(mount, str) else mount["read_only"])
        work, = [v for v in service["tmpfs"] if v.startswith("/work:")]
        options = set(work.split(":", 1)[1].split(","))
        self.assertTrue({"rw", "noexec", "nosuid", "uid=65532", "gid=65532", "mode=0700"} <= options)
        self.assertFalse(any(v.startswith("/work:") for v in SERVICES["hello"]["tmpfs"]))

    def test_separate_stdio_clients(self):
        clients = read("mcp.json")["mcpServers"]
        for key, service, script in (("urban_mcp_hello", "hello", "binding.py"),
                                     ("urban_mcp_hello_trip", "trip", "trip.py")):
            self.assertEqual(clients[key]["command"], "docker")
            self.assertEqual(clients[key]["args"], ["compose", "-f", "cases/sumo-reference-hello/compose.yaml",
                                                     "run", "--rm", "--no-deps", "-T", service, "serve"])
            self.assertEqual(SERVICES[service]["entrypoint"][-1], "/opt/urban-mcp/cases/sumo-reference-hello/" + script)
