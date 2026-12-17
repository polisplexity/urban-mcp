"""Small synthetic cases for the Helsinki category and asset checks."""
from pathlib import Path
import tempfile
import unittest

from urban_mcp_case import discovery, sources


class DiscoveryTests(unittest.TestCase):
    def test_unknown_counts_and_unlocated_or_unassigned_records(self):
        services = [{"id": i, "name": {"en": str(i)}} for i in (5, 2, 4, 1, 3)]
        services[0]["unit_count"] = {"municipality": {"helsinki": 0}}
        services[1]["unit_count"] = {"municipality": {"helsinki": 9}}
        units = [{"id": 1, "services": [2, 2]}, {"id": 2, "services": [2, 4]},
                 {"id": 3, "services": [3]}, {"id": 4, "services": [2]}]
        rows = discovery.summarize(services, units, {1: "A", 2: "", 4: "A"}, {3})
        self.assertEqual([r["service_id"] for r in rows], [1, 2, 3, 4, 5])
        self.assertIsNone(rows[0]["catalogue_count"])
        self.assertIsNone(rows[0]["count_disagreement"])
        self.assertTrue(rows[1]["count_disagreement"])
        self.assertFalse(rows[4]["count_disagreement"])
        self.assertEqual([(r["registry_units"], r["point_units"], r["assigned_units"],
                           r["districts_with_points"]) for r in rows],
                         [(0, 0, 0, 0), (3, 3, 2, 1), (1, 0, 0, 0), (1, 1, 0, 0), (0, 0, 0, 0)])

    def test_membership_must_reconcile(self):
        service = {"id": 1, "name": {"en": "example"}}
        unit = {"id": 2, "services": [1]}
        for points, missing in [({}, set()), ({2: "A"}, {2}), ({3: "B"}, set())]:
            with self.assertRaisesRegex(ValueError, "coverage"):
                discovery.summarize([service], [unit], points, missing)
        with self.assertRaisesRegex(ValueError, "unknown service"):
            discovery.summarize([], [unit], {2: "A"}, set())
        with self.assertRaisesRegex(ValueError, "nonnegative integer"):
            discovery.summarize([{**service, "unit_count": {"municipality": {"helsinki": True}}}],
                                [unit], {2: "A"}, set())

    def test_catalogue_link_alone_fails_before_data_access(self):
        with self.assertRaisesRegex(ValueError, "licensed snapshot lock"):
            discovery.trace_asset({"url": discovery.RECORD}, {}, None, None)
        for args in [dict(search=2), dict(offset=False), dict(limit=0), dict(limit=2.5)]:
            with self.assertRaises(ValueError):
                discovery.discover(**args)

    def test_lock_receipt_query_and_license_have_to_agree(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "snapshot.zip"
            archive.write_bytes(b"fixture")
            manifest = Path(directory) / "harvest.json"
            manifest.write_bytes(b"receipt")
            lock = {"url": "https://github.com/polisplexity/urban-mcp/releases/download/test/a.zip",
                    "bytes": 7, "data_license": "CC-BY-4.0", "snapshot": "test", "acquired_at": "fixture",
                    "sha256": sources.digest(archive), "manifest_sha256": sources.digest(manifest)}
            urls = sources.recipe()["sources"]
            receipt = {"snapshot": "test", "acquired_at": "fixture", "sources": {
                k: {"pages": [{"url": urls[k]}], "obtained": 1} for k in ("services", "units", "districts")}}
            self.assertEqual(discovery.trace_asset(lock, receipt, archive, manifest)["archive"], lock)
            for bad in ({"bytes": True}, {"bytes": 1}, {"snapshot": "another"}, {"data_license": "unknown"},
                        {"sha256": "0"*64}, {"manifest_sha256": "0"*64}, {"url": discovery.RECORD}):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    discovery.trace_asset({**lock, **bad}, receipt, archive, manifest)
            receipt["sources"]["units"]["pages"][0]["url"] = urls["services"]
            with self.assertRaisesRegex(ValueError, "endpoint"):
                discovery.trace_asset(lock, receipt, archive, manifest)
