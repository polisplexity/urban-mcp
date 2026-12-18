"""Offline transfer guards, independent of the optional GIS and Docker runtime."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from tools import check_municipal_transfer as transfer


class MunicipalTransferTests(unittest.TestCase):
    def setUp(self):
        self.folder = transfer.EXAMPLES
        self.first = transfer.load_case(self.folder / "island.json", self.folder / "island")
        self.second = transfer.load_case(self.folder / "fixture.json", transfer.GRID)

    def test_two_distinct_areas_required(self):
        a, b = self.first[0], self.second[0]
        transfer.distinct(a, b)
        for field in ("municipal_code", "boundary", "walking", "graph_sha256"):
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                transfer.distinct(a, dict(b, **{field: a[field]}))

    def test_fixed_input_hashes_and_study_identity(self):
        original = json.loads(self.first[-1])
        with TemporaryDirectory() as work:
            path = Path(work) / "case.json"
            package = Path(work) / "island"
            shutil.copytree(self.first[1], package)
            for field, value in (("schema_version", 2), ("municipal_code", "11020")):
                transfer.save(path, dict(original, **{field: value}))
                with self.assertRaises(RuntimeError):
                    transfer.load_case(path, package)
            for field in ("boundary", "cover", "walking"):
                changed = deepcopy(original)
                changed[field]["sha256"] = "0" * 64
                transfer.save(path, changed)
                with self.assertRaises(RuntimeError):
                    transfer.load_case(path, package)
            transfer.save(path, original)
            (package / "network.graphml").write_bytes(b"changed")
            with self.assertRaisesRegex(RuntimeError, "Input drift"):
                transfer.load_case(path, package)

    def test_shared_location_survives_but_mismatched_package_fails(self):
        spec, package = self.first[:2]
        _, population, schools, libraries = transfer.vectors(spec, package)
        self.assertIsNone(population)
        transfer.check_features(schools, libraries, package)
        self.assertEqual(transfer.locations(schools), dict(records=3, locations=2, shared_locations=1))
        self.assertEqual(libraries["features"][0]["properties"]["access"], "unknown")
        schools["features"][0]["geometry"]["coordinates"][0] += 0.001
        with self.assertRaisesRegex(RuntimeError, "Unmatched"):
            transfer.check_features(schools, libraries, package)
        schools["features"][1]["properties"]["key"] = schools["features"][0]["properties"]["key"]
        with self.assertRaisesRegex(RuntimeError, "Duplicate"):
            transfer.check_features(schools, libraries, package)

    def test_reference_requires_complete_counts_and_csv_digests(self):
        spec = self.first[0]
        expected = spec["expected"]
        report = dict(central_walking=deepcopy(expected["walking"]), municipal=dict(
            schools=expected["schools"], libraries=expected["libraries"], cover=dict(pixels=expected["cover"]),
            service_inventory=dict(counts=dict(district_id="fixture-02", unknown_access=1)),
            nearest_service=dict(summary=dict(origin_status=dict(matched=3)))))
        transfer.check_results(spec, report)
        report["central_walking"]["csv_sha256"]["cut"] = "1" * 64
        with self.assertRaisesRegex(RuntimeError, "Reference"):
            transfer.check_results(spec, report)
        report["central_walking"] = expected["walking"]
        report["municipal"]["cover"]["pixels"] = {"10": 3}
        with self.assertRaisesRegex(RuntimeError, "Reference"):
            transfer.check_results(spec, report)
