"""Keep admission tags, route selection and threshold status separate."""
import csv
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from tools import check_walking_access as access


def feature(kind, number, tag=None, element="node"):
    return {"properties": {"element": element, "id": number, "amenity": kind,
                           "name": "Shared name", "access": tag}}


class LibraryReview(unittest.TestCase):
    def setUp(self):
        self.features = [feature("school", 1), feature("library", 1, element="way"),
                         feature("library", 2, "yes"), feature("library", 3, "private"),
                         feature("library", 4, "no")]
        self.objects = {f'{p["element"]}/{p["id"]}': dict(p)
                        for f in self.features for p in [f["properties"]]}
        self.objects["way/1"]["wheelchair"] = "no"
        self.objects["node/2"]["opening_hours"] = "Mo-Fr 12:00-14:00"
        self.schools, self.libraries = access.facilities(self.features, self.objects)
        self.row = {"origin_id": "node/1", "status": "routed", "destination_id": "way/1",
                    "within_threshold": "True", "total_m": "1200"}
        self.baseline = access.routes([self.row], self.schools, self.libraries)
        self.closure = {"node/1": ("node/2", False)}
        self.diagnostic = {"origin_id": "node/1", "destination_id_before": "way/1",
                           "destination_id_after": "node/2", "within_before": True, "within_after": False}
        self.comparison = {"origin_count": 1, "within_before": 1, "within_after": 0,
                           "schools": [self.diagnostic], "left_threshold_coverage_origin_ids": ["node/1"]}

    def test_typed_ids_keep_repeated_names_and_unused_libraries(self):
        csv_bytes, summary = access.reconcile(self.libraries, self.baseline, self.closure, self.comparison)
        rows = {r["library_id"]: r for r in csv.DictReader(io.StringIO(csv_bytes.decode()))}
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows["way/1"]["access_tag"], "missing")
        self.assertEqual(rows["way/1"]["wheelchair_tag"], "present")
        self.assertEqual(rows["node/2"]["opening_hours_tag"], "present")
        self.assertEqual(rows["way/1"]["switched_away"], "1")
        self.assertEqual(rows["way/1"]["lost_coverage_from_baseline"], "1")
        self.assertEqual(rows["node/2"]["closure_routes"], "1")
        self.assertEqual(rows["node/2"]["closure_within_1200m"], "0")
        self.assertEqual(rows["node/3"]["baseline_routes"], "0")
        self.assertEqual(summary["baseline"]["within_missing_tag"], 1)
        self.assertEqual(summary["baseline"]["within_missing_access_and_hours"], 1)
        self.assertEqual(summary["closure"]["within_yes_tag"], 0)

    def test_duplicate_and_unreviewed_access_values_stop_the_join(self):
        self.objects["node/5"] = feature("library", 5, "customers")["properties"]
        for bad in (feature("school", 1), feature("library", 2), feature("library", 5, "customers")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                access.facilities(self.features + [bad], self.objects)

    def test_removed_private_tag_cannot_turn_into_an_eligible_library(self):
        self.features[3]["properties"]["access"] = None
        with self.assertRaisesRegex(ValueError, "source response"):
            access.facilities(self.features, self.objects)

    def test_schedule_field_does_not_imply_permission(self):
        self.objects["way/1"]["opening_hours"] = "24/7"
        _, libraries = access.facilities(self.features, self.objects)
        _, summary = access.reconcile(libraries, self.baseline, self.closure, self.comparison)
        self.assertEqual(summary["baseline"]["within_missing_tag"], 1)
        self.assertEqual(summary["baseline"]["within_missing_access_and_hours"], 0)
        self.assertEqual(summary["baseline"]["within_yes_tag"], 0)

    def test_excluded_unknown_and_repeated_objects_cannot_enter_routes(self):
        for change in ({"destination_id": "node/3"}, {"destination_id": "node/4"},
                       {"destination_id": "node/999"}, {"origin_id": "way/1"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                access.routes([{**self.row, **change}], self.schools, self.libraries)
        with self.assertRaisesRegex(ValueError, "repeated school"):
            access.routes([self.row, self.row], self.schools, self.libraries)

    def test_threshold_is_inclusive_and_never_rounded_first(self):
        self.assertEqual(self.baseline["node/1"], ("way/1", True))
        for value in ("1200.00001", "nan", "inf", "-1"):
            with self.subTest(distance=value), self.assertRaises(ValueError):
                access.routes([{**self.row, "total_m": value}], self.schools, self.libraries)

    def test_disconnection_loses_coverage_without_switching_to_another_library(self):
        unreachable = {**self.row, "status": "unreachable", "within_threshold": "False",
                       "destination_id": "", "total_m": ""}
        closure = access.routes([unreachable], self.schools, self.libraries)
        self.diagnostic["destination_id_after"] = None
        table, totals = access.reconcile(self.libraries, self.baseline, closure, self.comparison)
        row = next(r for r in csv.DictReader(io.StringIO(table.decode())) if r["library_id"] == "way/1")
        self.assertEqual((row["switched_away"], row["lost_coverage_from_baseline"]), ("0", "1"))
        self.assertEqual(totals["closure"]["origins"], 1)
        with self.assertRaisesRegex(ValueError, "unreachable"):
            access.routes([{**unreachable, "destination_id": "node/2"}], self.schools, self.libraries)

    def test_missing_or_conflicting_diagnostic_cannot_hide_behind_equal_counts(self):
        for change in ({"schools": []}, {"schools": [self.diagnostic, self.diagnostic]},
                       {"schools": [{**self.diagnostic, "destination_id_after": "way/1"}]},
                       {"left_threshold_coverage_origin_ids": []}, {"within_after": 1}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                access.reconcile(self.libraries, self.baseline, self.closure, {**self.comparison, **change})
        with self.assertRaisesRegex(ValueError, "denominators"):
            access.reconcile(self.libraries, self.baseline, {}, self.comparison)

    def test_locked_manifest_and_features_are_required_before_reading_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "manifest.json").write_bytes((access.REFERENCE / "helsinki/harvest.json").read_bytes())
            (folder / "features.geojson").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "manifest.json"):
                access.review("amsterdam", folder)
            with self.assertRaisesRegex(ValueError, "features.geojson"):
                access.review("helsinki", folder)

    def test_response_timestamps_and_retrieval_times_are_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "raw").mkdir()
            files = {}

            def save(name, data):
                raw = json.dumps(data).encode()
                (folder / name).write_bytes(raw)
                files[name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

            ledger = [{"method": "POST", "status": 502}]
            for number, query, day in (("001", "highway", "15"), ("003", "amenity school library", "01")):
                name = number + ".response"
                metadata = {"timestamp_osm_base": f"2020-01-{day}T01:00:00Z"}
                save("raw/" + name, {"osm3s": metadata, "elements": []})
                ledger.append({"method": "POST", "status": 200, "request_body": query, "osm3s": metadata,
                               "response_file": name, "url": "https://example.org/",
                               "retrieved_at": "2020-02-01T00:00:00Z", **files["raw/" + name]})
            save("raw/requests.json", ledger)
            sources, _ = access.observations(folder, {"files": files})
            self.assertEqual(sources["facilities"]["timestamp_osm_base"], "2020-01-01T01:00:00Z")
            self.assertEqual(sources["network"]["timestamp_osm_base"], "2020-01-15T01:00:00Z")
            self.assertEqual(sources["network"]["retrieved_at"], sources["facilities"]["retrieved_at"])
            ledger[-1]["osm3s"] = ledger[1]["osm3s"]
            save("raw/requests.json", ledger)
            with self.assertRaisesRegex(ValueError, "inconsistent OSM timestamp"):
                access.observations(folder, {"files": files})
            save("raw/requests.json", ledger[:-1])
            with self.assertRaisesRegex(ValueError, "Missing successful"):
                access.observations(folder, {"files": files})

    def test_published_rows_match_both_historical_route_tables_and_comparisons(self):
        # The Docker workflow separately verifies the names and tags in the restored features.
        for city, expected in (("helsinki", (31, 41, 36, 11, 5)), ("amsterdam", (21, 22, 22, 1, 0))):
            with self.subTest(city=city):
                table = (access.TABLES / (city + ".csv")).read_bytes()
                rows = list(csv.DictReader(io.StringIO(table.decode())))
                libraries = {r["library_id"]: {k: r[k] for k in access.IDENTITY} for r in rows}
                directory = access.REFERENCE / city
                comparison = json.loads((directory / "native-comparison.json").read_bytes())
                schools = {r["origin_id"] for r in comparison["schools"]}
                runs = []
                for name in ("baseline.csv", "closure.csv"):
                    with (directory / name).open(encoding="utf-8", newline="") as stream:
                        runs.append(access.routes(csv.DictReader(stream), schools, libraries))
                rebuilt, summary = access.reconcile(libraries, *runs, comparison)
                self.assertEqual(table, rebuilt)
                receipt = json.loads((access.TABLES / (city + ".json")).read_bytes())
                self.assertEqual(receipt["csv_sha256"], hashlib.sha256(table).hexdigest())
                self.assertFalse(receipt["access_verified_in_field"])
                for stage in ("baseline", "closure"):
                    self.assertEqual(summary[stage], receipt[stage])
                self.assertEqual((len(rows), summary["baseline"]["within_missing_tag"],
                                  summary["closure"]["within_missing_tag"],
                                  sum(int(r["switched_away"]) for r in rows),
                                  sum(int(r["lost_coverage_from_baseline"]) for r in rows)), expected)
