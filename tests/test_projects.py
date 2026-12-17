"""Project metadata, publication and isolation on a local filesystem."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from launcher.urban_mcp_launcher import projects
from launcher.urban_mcp_launcher.metadata import validate_metadata


class MetadataTest(unittest.TestCase):
    def test_strict_version_binding_and_calendar(self):
        pid = "a" * 32
        record = dict(schema_version=1, project_id=pid, name="Parque del Río", created_utc="2024-02-29T00:00:00Z")
        checked = validate_metadata(record, pid)
        self.assertEqual(checked, record)
        self.assertIsNot(checked, record)
        for fields in ({"schema_version": True}, {"schema_version": 2}, {"project_id": "b" * 32},
                       {"extra": 1}, {"name": " "}, {"name": "x" * 81}, {"name": " x"}, {"name": "a\nb"},
                       {"created_utc": "2023-02-29T00:00:00Z"}, {"created_utc": "２024-02-29T00:00:00Z"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                validate_metadata({**record, **fields}, pid)
        with self.assertRaises(ValueError):
            validate_metadata({**record, "project_id": pid + "\n"}, pid + "\n")


class ProjectsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.store = projects.Projects(self.root)

    def test_concurrent_creation_and_collision(self):
        def create(_):
            return projects.Projects(self.root).create("Same label")
        with ThreadPoolExecutor(max_workers=6) as pool:
            records = list(pool.map(create, range(18)))
        ids = {r["project_id"] for r in records}
        self.assertEqual(len(ids), 18)
        self.assertEqual(set(p.name for p in self.root.iterdir()), ids)
        with patch.object(projects, "uuid4", return_value=UUID(hex=records[0]["project_id"])):
            with self.assertRaises(ValueError):
                self.store.create("Replacement")
        self.assertCountEqual(self.store.listing()["projects"], records)

    def test_invalid_arguments_do_not_create_storage(self):
        for arguments in ({"path": "../elsewhere", "name": "Valid"}, {"name": " "}, {"name": 2}):
            self.assertTrue(self.store.call("create_project", arguments)["isError"])
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(ValueError):
            projects.Projects(Path("."))
        with self.assertRaises(ValueError):
            projects.Projects(self.root / "missing")

    def test_separate_sessions_and_explicit_access(self):
        first = self.store.create("North")["project_id"]
        self.store.call("select_project", {"project_id": first})
        second = self.store.call("create_project", {"name": "South"})["structuredContent"]["project"]["project_id"]
        other = projects.Projects(self.root)
        self.assertIsNone(other.selected)
        other.call("select_project", {"project_id": second})
        for store, current, wrong in ((self.store, first, second), (other, second, first)):
            for bad in (None, True, ["bad"], "../inputs", str(self.root), current + "\n", "0" * 32):
                reply = store.call("select_project", {"project_id": bad})
                self.assertTrue(reply["isError"])
                self.assertNotIn(str(self.root), str(reply))
            self.assertEqual(store.selected, current)
            with self.assertRaises(ValueError):
                store.selected_directory(wrong)
            path = store.selected_directory(current)
            for folder in ("inputs", "prepared", "outputs"):
                artifact = path / folder / "same.txt"
                self.assertFalse(artifact.exists())
                artifact.write_text(current, encoding="ascii")
        self.assertEqual((self.root / first / "inputs/same.txt").read_text(), first)
        self.assertIsNone(projects.Projects(self.root).selected)

    def test_damaged_metadata_is_never_selected_or_repaired(self):
        good = self.store.create("One")
        bad = self.store.create("Two")
        path = self.root / bad["project_id"] / "project.json"
        duplicate = json.dumps(bad).replace("{", '{"schema_version":2,', 1)
        for value in ("{", json.dumps(good), duplicate, "x" * 4097):
            path.write_text(value, encoding="utf8")
            self.assertTrue(self.store.call("select_project", {"project_id": bad["project_id"]})["isError"])
            self.assertEqual(self.store.listing(), {"projects": [good], "unavailable_count": 1})
            self.assertEqual(path.read_text(encoding="utf8"), value)
        path.unlink()
        os.link(self.root / good["project_id"] / "project.json", path)
        self.assertEqual(self.store.listing()["unavailable_count"], 2)

    def test_linked_input_directory_is_rejected(self):
        first = self.store.create("One")["project_id"]
        second = self.store.create("Two")["project_id"]
        self.store.call("select_project", {"project_id": first})
        path = self.root / first / "inputs"
        path.rmdir()
        try:
            path.symlink_to(self.root / second / "inputs", target_is_directory=True)
        except OSError as exc:
            if os.name == "nt" and getattr(exc, "winerror", None) == 1314:
                self.skipTest("Creating directory symlinks needs Windows privileges")
            raise
        with self.assertRaises(ValueError):
            self.store.selected_directory(first)
        self.assertTrue(self.store.call("select_project", {"project_id": first})["isError"])
        self.assertEqual(self.store.listing()["unavailable_count"], 1)
