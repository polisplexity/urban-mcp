"""Check that blind packets are fresh and independent of host settings."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


CASE = Path(__file__).resolve().parents[1] / "cases/sumo-reference-hello"
SPEC = importlib.util.spec_from_file_location("prepare_handoff", CASE / "prepare_handoff.py")
packets = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(packets)


class HelloPacketTests(unittest.TestCase):
    def test_separate_empty_workspaces_and_no_claims(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = packets.prepare(Path(tmp), "test", False)
            second = packets.prepare(Path(tmp), "test", False)
            self.assertNotEqual(first, second)
            record = json.loads((first / "operator.json").read_bytes())
            self.assertEqual(set(record["sessions"]), set("ABCD"))
            for label, entry in record["sessions"].items():
                folder = first / label
                self.assertFalse(list((folder / "workspace").iterdir()))
                self.assertEqual({p.name for p in folder.iterdir()},
                                 {"agent-task.md", "mcp.json", "workspace", "prepare-urban-case"})
                self.assertEqual(packets.sha(folder / "agent-task.md"), record["sha256"]["agent-task.md"])
                skill = folder / "prepare-urban-case/SKILL.md"
                self.assertEqual(packets.sha(skill), record["sha256"]["SKILL.md"])
                self.assertEqual(packets.sha(folder / "mcp.json"), entry["client_sha256"])
                self.assertTrue(all(x is None for k, x in entry.items() if k != "client_sha256"))

    def test_only_one_service_and_an_absolute_compose_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = packets.prepare(Path(tmp), "test", True)
            self.assertTrue(json.loads((folder / "operator.json").read_bytes())["local_changes"])
            for label in "ABCD":
                client = json.loads((folder / label / "mcp.json").read_bytes())
                self.assertEqual(client, {"mcpServers": {"urban_mcp_hello": {
                    "command": "docker", "args": ["compose", "-f", str(CASE / "compose.yaml"),
                                                "run", "--rm", "--no-deps", "--pull", "never",
                                                "-T", "exercise", label],
                }}})

    def test_reject_changed_checkout_image_or_packet(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = packets.prepare(Path(tmp), "test", False, "local-image")
            packets.check(folder, "test", False, "local-image")
            for args in (("new", False, "local-image"), ("test", False, "other"), ("test", True, "local-image")):
                with self.subTest(args=args), self.assertRaisesRegex(ValueError, "environment changed"):
                    packets.check(folder, *args)
            for name in ("agent-task.md", "prepare-urban-case/SKILL.md", "mcp.json"):
                path = folder / "C" / name
                data = path.read_bytes()
                path.write_bytes(data + b" ")
                with self.subTest(file=name), self.assertRaisesRegex(ValueError, "packet changed: C"):
                    packets.check(folder, "test", False, "local-image")
                path.write_bytes(data)
