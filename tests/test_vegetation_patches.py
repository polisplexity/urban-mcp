"""Reconcile the patch profiles with the earlier class and population evidence."""
import csv
import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "cases/two-city-vegetation"
EVIDENCE = CASE / "evidence"
RULES = ("edge", "edge_or_corner")


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def keyed(path):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    by_id = {row["zone_id"]: row for row in rows}
    if len(rows) != len(by_id):
        raise ValueError("Duplicate zone ID")
    return by_id


class PatchEvidence(unittest.TestCase):
    def test_separate_protocol_record_and_preserved_host_scope(self):
        replay = read(EVIDENCE / "patch-replay-20261216.json")
        current = read(EVIDENCE / "district-replay-20261216.json")
        self.assertEqual(current["previous_patch_replay_sha256"], digest(EVIDENCE / "patch-replay-20261216.json"))
        for name, expected in replay["source_sha256"].items():
            if name not in {"checks.py", "server.py", "test_contracts.py"}:
                self.assertEqual(expected, digest(ROOT / "urban_mcp_vegetation" / name))
        self.assertEqual(replay["recipe_sha256"], digest(CASE / "recipe.json"))
        self.assertFalse(replay["new_host_runs"])
        self.assertFalse(replay["independent_review"])
        for city, checks in [("helsinki", 270), ("amsterdam", 621)]:
            folder = EVIDENCE / city
            report = replay["cities"][city]
            self.assertEqual(report["checks_passed"], checks)
            old = set(read(folder / "mcp.json")["tools_exercised"])
            self.assertEqual(report["tools_exercised"], sorted(old | {"vegetation_patch_profile"}))
            self.assertEqual(report["input_manifest_sha256"], read(CASE / "snapshot.lock.json")[city]["manifest_sha256"])
            self.assertEqual(report["patches_csv_sha256"], digest(folder / "patches-20261216.csv"))
            self.assertEqual(report["examples_sha256"], digest(folder / "patches-20261216.json"))

    def test_district_replay_preserves_patches_and_reconciles_pages(self):
        current = read(EVIDENCE / "district-replay-20261216.json")
        previous = read(EVIDENCE / "patch-replay-20261216.json")
        for name, expected in current["source_sha256"].items():
            if name not in {"checks.py", "server.py", "test_contracts.py"}:
                self.assertEqual(expected, digest(ROOT / "urban_mcp_vegetation" / name))
        self.assertEqual(current["recipe_sha256"], digest(CASE / "recipe.json"))
        self.assertFalse(current["new_host_runs"])
        self.assertFalse(current["independent_review"])
        for city, checks, count in [("helsinki", 304, 34), ("amsterdam", 673, 111)]:
            folder = EVIDENCE / city
            record = current["cities"][city]
            old = previous["cities"][city]
            self.assertEqual(record["tools_exercised"], sorted(old["tools_exercised"] + ["query_district_window"]))
            self.assertEqual(record["checks_passed"], checks)
            self.assertEqual(record["patches_csv_sha256"], old["patches_csv_sha256"])
            self.assertEqual(record["patches_json_sha256"], old["examples_sha256"])
            receipt = folder / "district-windows-20261216.json"
            self.assertEqual(record["district_windows_sha256"], digest(receipt))
            evidence = read(receipt)
            self.assertEqual(record["input_manifest_sha256"], evidence["source"]["manifest_sha256"])
            self.assertEqual(record["input_manifest_sha256"], old["input_manifest_sha256"])
            self.assertEqual(evidence["source"]["source_districts"], count)
            self.assertEqual(evidence["windows"]["full"]["whole_districts"], count)
            self.assertEqual(evidence["windows"]["outside"]["matched"], 0)
            for row in evidence["windows"].values():
                args = row["arguments"]
                self.assertEqual(row["offsets"], list(range(0, row["matched"], args["limit"])) or [0])
                x0, y0, x1, y1 = args["bounds"]
                self.assertAlmostEqual(row["covered_m2"] + row["outside_districts_m2"], (x1-x0)*(y1-y0), places=2)

    def test_atlas_replay_preserves_prior_receipts_and_maps(self):
        latest = read(EVIDENCE / "atlas-replay-20261217.json")
        prior = EVIDENCE / "radius-replay-20261216.json"
        self.assertEqual(latest["previous_radius_replay_sha256"], digest(prior))
        self.assertEqual(latest["source_sha256"],
                         {p.name: digest(p) for p in (ROOT / "urban_mcp_vegetation").glob("*.py")})
        self.assertEqual(latest["recipe_sha256"], digest(CASE / "recipe.json"))
        self.assertFalse(latest["new_host_runs"])
        self.assertFalse(latest["independent_review"])
        self.assertEqual(latest["operations"], ["export_vegetation_atlas", "vegetation_map_at_point"])
        for city, checks, zones in [("helsinki", 376, 34), ("amsterdam", 745, 111)]:
            record = latest["cities"][city]
            old = read(prior)["cities"][city]
            self.assertEqual(record["tools_exercised"], sorted(old["tools_exercised"] + latest["operations"]))
            self.assertEqual(record["checks_passed"], checks)
            for key in ("input_manifest_sha256", "radius_sha256", "patches_csv_sha256",
                        "patches_json_sha256", "district_windows_sha256"):
                self.assertEqual(record[key], old[key])
            path = EVIDENCE / city / "atlas-20261217.json"
            self.assertEqual(record["atlas_sha256"], digest(path))
            evidence = read(path)
            self.assertEqual(evidence["manifest_sha256"], record["input_manifest_sha256"])
            for metric, codes in [("tree", [10]), ("vegetation", [10, 20, 30, 40, 90, 95, 100])]:
                layer = evidence["maps"][metric]
                self.assertEqual(layer["codes"], codes)
                self.assertEqual(sum(band["zones"] for band in layer["legend"]), zones)
                self.assertEqual(set(record["exports"][metric]), {"atlas.svg", "atlas.kml"})
                for row in [layer["match"], *layer["lowest"]]:
                    share = row["pixels"] / row["valid_land_pixels"]
                    self.assertAlmostEqual(row["percent"], share * 100, delta=1e-6)
                    self.assertAlmostEqual(row["display_m"], share * 2000, delta=1e-6)
                    self.assertEqual(row["color"], layer["legend"][min(int(share * 5), 4)]["color"])

    def test_radius_replay_preserves_prior_results_and_class_denominators(self):
        latest = read(EVIDENCE / "radius-replay-20261216.json")
        prior = EVIDENCE / "district-replay-20261216.json"
        self.assertEqual(latest["previous_district_replay_sha256"], digest(prior))
        self.assertEqual(latest["source_sha256"]["radius.py"], digest(ROOT / "urban_mcp_vegetation/radius.py"))
        self.assertEqual(latest["recipe_sha256"], digest(CASE / "recipe.json"))
        self.assertFalse(latest["new_host_runs"])
        self.assertFalse(latest["independent_review"])
        for city, checks in [("helsinki", 358), ("amsterdam", 727)]:
            record = latest["cities"][city]
            old = read(prior)["cities"][city]
            self.assertEqual(record["tools_exercised"], sorted(old["tools_exercised"] + ["landcover_radius"]))
            self.assertEqual(record["checks_passed"], checks)
            for field in ("district_windows_sha256", "patches_csv_sha256", "patches_json_sha256",
                          "input_manifest_sha256"):
                self.assertEqual(record[field], old[field])
            path = EVIDENCE / city / "radius-20261216.json"
            self.assertEqual(record["radius_sha256"], digest(path))
            fixture = read(path)
            self.assertEqual(fixture["input_manifest_sha256"], record["input_manifest_sha256"])
            self.assertEqual((fixture["year"], fixture["resolution_m"], fixture["resampling"]),
                             (2021, 10, "nearest"))
            sites = {}
            for example in fixture["examples"]:
                sites.setdefault((example["longitude"], example["latitude"]), []).append(example["radius_m"])
                centre, overlap = example["centre"], example["positive_overlap"]
                for field in centre:
                    self.assertLessEqual(centre[field], overlap[field])
                for row in (centre, overlap):
                    self.assertLessEqual(row["tree_class_pixels"], row["valid_land_pixels"])
                    self.assertEqual(row["selected_grid_cells"], row["valid_land_pixels"] +
                                     row["outside_district_cells"] + row["water_pixels"] + row["nodata_pixels"])
            self.assertEqual(len(sites), 3)
            self.assertTrue(all(radii == [100, 250, 500] for radii in sites.values()))

    def test_all_zones_have_unchanged_coverage_and_consistent_patch_areas(self):
        for city, count, increased in [("helsinki", 34, 33), ("amsterdam", 111, 87)]:
            folder = EVIDENCE / city
            rows = keyed(folder / "patches-20261216.csv")
            old = keyed(folder / "baseline.csv")
            self.assertEqual(rows.keys(), old.keys())
            self.assertEqual(len(rows), count)
            larger = 0
            for key, row in rows.items():
                for name in row.keys() & old[key].keys():
                    self.assertEqual(row[name], old[key][name])
                self.assertGreater(int(row["edge_patches"]), int(row["edge_or_corner_patches"]))
                self.assertLessEqual(int(row["edge_largest_pixels"]), int(row["edge_or_corner_largest_pixels"]))
                larger += int(row["edge_largest_pixels"]) < int(row["edge_or_corner_largest_pixels"])
                for rule in RULES:
                    largest = int(row[rule + "_largest_pixels"])
                    veg = int(row["vegetation_pixels"])
                    land = int(row["valid_land_pixels"])
                    self.assertLessEqual(largest + int(row[rule + "_patches"]) - 1, veg)
                    self.assertEqual(float(row[rule + "_largest_ha"]), largest / 100)
                    self.assertEqual(float(row[rule + "_largest_share_of_valid_land"]), largest / land)
                    self.assertEqual(float(row[rule + "_largest_share_of_vegetation"]), largest / veg)
            self.assertEqual(larger, increased)
            summary = read(EVIDENCE / "patch-replay-20261216.json")["cities"][city]
            self.assertEqual(summary["larger_maximum_with_corner_contact"], larger)
            self.assertEqual(summary["fewer_patches_with_corner_contact"], count)

    def test_examples_preserve_dates_credits_and_unknown_population(self):
        replay = read(EVIDENCE / "patch-replay-20261216.json")
        for city in ("helsinki", "amsterdam"):
            folder = EVIDENCE / city
            old = keyed(folder / "baseline.csv")
            rows = keyed(folder / "patches-20261216.csv")
            for profile in read(folder / "patches-20261216.json"):
                key = profile["zone_id"]
                expected = old[key]["population"]
                self.assertEqual(profile["population"], int(expected) if expected else None)
                self.assertEqual(profile["landcover_year"], 2021)
                self.assertEqual(profile["population_date"], read(CASE / "recipe.json")["cities"][city]["population_date"])
                self.assertEqual(profile["patch_method_sha256"], replay["source_sha256"]["patches.py"])
                self.assertIn("ESA WorldCover", profile["attribution"][0])
                for rule in RULES:
                    for metric, value in profile[rule].items():
                        self.assertEqual(rows[key][rule + "_" + metric], str(value))
        water = read(EVIDENCE / "amsterdam/patches-20261216.json")[0]
        self.assertEqual(water["zone_id"], "WK036399")
        self.assertIsNone(water["population"])
        self.assertTrue(water["water_zone"])
        self.assertEqual(water["valid_land_pixels"], 16297)
        self.assertEqual(water["vegetation_share_of_valid_land"], 4247 / 16297)
