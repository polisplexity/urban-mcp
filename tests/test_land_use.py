"""Source integrity, group definitions, denominators and scenario separation."""
import json
import unittest

from urban_mcp_land_use import prepare, stock


MANCHESTER = "E08000003"
BIRMINGHAM = "E08000025"


class LandUseTests(unittest.TestCase):
    def test_workbook_identity_checked_before_parsing(self):
        with self.assertRaisesRegex(ValueError, "digest"):
            prepare.extract(b"wrong workbook")

    def test_extract_schema_and_numeric_guards(self):
        raw = prepare.DATA.read_bytes()
        records = raw.splitlines()
        for broken in (raw.replace(b"total_ha", b"total_m2", 1),
                       raw + records[1] + b"\n", b"\n".join(records[:-1]),
                       raw.replace(b"5908.229556", b"NaN", 1),
                       raw.replace(b"5908.229556", b"1", 1),
                       raw.replace(b"5908.229556", b"-5", 1)):
            with self.assertRaises(ValueError):
                stock.parse(broken)

    def test_universe_and_group_structure(self):
        rows = stock.database()
        self.assertEqual(len(rows), 309)
        self.assertNotIn("E92000001", rows)
        self.assertNotIn("E12000001", rows)
        self.assertEqual(sum(v is None for r in rows.values() for v in r["values"].values()), 123)
        groups = stock.compare(MANCHESTER, BIRMINGHAM)["groups"]
        self.assertEqual(len(groups), 13)
        self.assertEqual(groups["gardens"]["type"], "non_developed")
        self.assertEqual(groups["residential"]["type"], "developed")
        self.assertEqual(groups["unknown_developed"]["type"], "developed")
        self.assertEqual(groups["vacant"]["type"], "vacant")

    def test_comparison_direction_and_individual_denominators(self):
        ab = stock.compare(MANCHESTER, BIRMINGHAM)["subtotals"]["developed"]
        ba = stock.compare(BIRMINGHAM, MANCHESTER)["subtotals"]["developed"]
        # P400a, column AB, Manchester and Birmingham respectively.
        self.assertAlmostEqual(ab["left"]["percent"], 51.087876618259301, places=6)
        self.assertAlmostEqual(ab["right"]["percent"], 41.423916928457402, places=6)
        self.assertAlmostEqual(ab["difference_pp"], 9.66396)
        self.assertLess(ab["difference_ha"], 0)
        self.assertEqual(ab["difference_pp"], -ba["difference_pp"])
        self.assertEqual(ab["difference_ha"], -ba["difference_ha"])

    def test_search_and_bounds(self):
        self.assertEqual(stock.find("MAncHester")["areas"], stock.find(MANCHESTER)["areas"])
        self.assertEqual(stock.find("Bristol, City of")["count"], 1)
        self.assertEqual(stock.find(offset=309)["areas"], [])
        for args in (("", True), ("", 0, False), ("", -1), ("x"*81,), ("", 1, 31)):
            with self.assertRaises(ValueError):
                stock.find(*args)
        for code in (MANCHESTER, "E92000001", "E08000099"):
            with self.assertRaises(ValueError):
                stock.compare(MANCHESTER, code)

    def test_source_markers_survive_comparison(self):
        row = stock.compare("E06000053", BIRMINGHAM)["groups"]["vacant"]
        for value in (row["left"]["ha"], row["left"]["percent"], row["difference_pp"], row["difference_ha"]):
            self.assertIsNone(value)
        self.assertGreater(row["right"]["ha"], 0)
        with self.assertRaisesRegex(ValueError, "dash"):
            stock.transfer("E06000053", "residential", "vacant", 1)

    def test_scenario_conserves_area_and_cannot_mutate_stock(self):
        before = stock.compare(MANCHESTER, BIRMINGHAM)
        for amount in (1, 1.25, 52.116605):
            result = stock.transfer(MANCHESTER, "vacant", "residential", amount)["changes"]
            self.assertAlmostEqual(result["vacant"]["hypothetical"]["ha"], 52.116605 - amount)
            self.assertAlmostEqual(result["residential"]["hypothetical"]["ha"], 1049.900342 + amount)
            self.assertEqual(sum(v["difference_pp"] for v in result.values()), 0)
        self.assertEqual(stock.compare(MANCHESTER, BIRMINGHAM), before)

    def test_invalid_transfers(self):
        for amount in (True, "1", 0, -3, float("inf"), float("nan"), 52.116606, .0000001):
            with self.assertRaises(ValueError):
                stock.transfer(MANCHESTER, "vacant", "residential", amount)
        for group in ("vacant", "developed", "non_developed", "../missing"):
            with self.assertRaises(ValueError):
                stock.transfer(MANCHESTER, "vacant", group, 1)

    def test_public_receipts_match_native(self):
        evidence = prepare.DATA.parent / "evidence"
        reply = json.loads((evidence / "stdio.json").read_bytes())
        receipt = json.loads((evidence / "preparation.json").read_bytes())
        self.assertEqual(receipt["csv_sha256"], stock.CSV_SHA256)
        self.assertEqual(receipt["source_sha256"], prepare.ODS_SHA256)
        self.assertEqual(receipt["percentages_checked"] + receipt["paired_dashes"], 309 * 15)
        self.assertEqual(reply["source"], stock.PROVENANCE)
        self.assertEqual(reply["developed"], stock.compare(MANCHESTER, BIRMINGHAM)["subtotals"]["developed"])
        self.assertEqual(reply["synthetic_transfer"],
                         stock.transfer(MANCHESTER, "vacant", "residential", 10)["changes"])
