"""Aggregate participation measures, missingness and invitation denominators."""
import unittest

from urban_mcp_participation import channels as c, prepare


class ParticipationTests(unittest.TestCase):
    def test_snapshot_and_revision(self):
        raw = c.FILE.read_bytes()
        self.assertEqual(len(c.parse(raw)), 19)
        with self.assertRaisesRegex(ValueError, "digest"):
            c.parse(raw.replace(b"882", b"881"))
        with self.assertRaisesRegex(ValueError, "Source changed"):
            prepare.extract(raw)

    def test_two_estimands(self):
        result = c.channels()
        self.assertEqual((result["responses"], result["comparable_responses"]), (50649, 44614))
        self.assertEqual((result["consultations"], result["comparable_consultations"]), (19, 14))
        self.assertEqual(result["response_coverage_percent"], 88.085)
        self.assertEqual(result["pooled_online_percent"], 14.693)
        self.assertEqual(result["mean_consultation_percent"], 13.841)
        self.assertEqual(result["online_comparable"] + result["in_person_comparable"], 44614)
        self.assertEqual(result["years_without_records"], [2012])

    def test_mobile_is_not_online(self):
        result = c.compare("2004-06", "2013-10")
        self.assertEqual(result["left"]["mobile"], 882)
        self.assertIsNone(result["left"]["online"])
        self.assertIsNone(result["left"]["online_percent"])
        self.assertFalse(result["comparable"])
        self.assertIsNone(result["right_minus_left_pp"])

    def test_unknown_and_empty_are_different(self):
        early, missing = c.channels(2004, 2005), c.channels(2012, 2012)
        self.assertEqual(early["response_coverage_percent"], 0)
        self.assertEqual(early["rows"][1]["excluded"], "channel_not_reported")
        self.assertIsNone(missing["response_coverage_percent"])
        self.assertEqual(missing["rows"], [])
        for result in (early, missing):
            self.assertIsNone(result["pooled_online_percent"])
            self.assertIsNone(result["mean_consultation_percent"])
            self.assertIsNone(result["online_comparable"])

    def test_comparisons(self):
        self.assertEqual(c.compare("2013-09", "2013-10")["right_minus_left_pp"], 1.045)
        self.assertEqual(c.compare("2013-10", "2013-09")["right_minus_left_pp"], -1.045)
        for a, b in [("2013-09", "2013-09"), ("2013-09", "2012-03")]:
            with self.assertRaises(ValueError):
                c.compare(a, b)
        for start, end in [(2003, 2012), (2013, 2010), (2011, 2014), (2004.0, 2005)]:
            with self.assertRaises(ValueError):
                c.channels(start, end)

    def test_unknown_modes_and_closed_frame(self):
        r = c.audit(200, 70, 90, 20, 500, 175)
        self.assertEqual(r["unclassified"], 20)
        self.assertEqual(r["channel_coverage_percent"], 90)
        self.assertEqual((r["online_lower_percent"], r["online_upper_percent"]), (35, 45))
        self.assertIsNone(r["online_percent"])
        self.assertEqual(r["invitation_response_percent"], 35)
        self.assertIsNone(c.audit(200, 70, 90, 20)["invitation_response_percent"])
        self.assertEqual(c.audit(200, 70, 90, 40)["online_percent"], 35)

    def test_zero_denominators(self):
        r = c.audit(0, 0, 0, 0, 500, 0)
        self.assertEqual(r["invitation_response_percent"], 0)
        self.assertIsNone(r["channel_coverage_percent"])
        self.assertIsNone(r["online_upper_percent"])
        self.assertEqual(c.audit(10, 0, 0, 0)["online_upper_percent"], 100)
        self.assertEqual(c.audit(10, 0, 10, 0)["online_percent"], 0)

    def test_contract(self):
        for args in [(1, 1, 1, 0), (10, True, 1, 0), (1, 0, -1, 0), (1, 0.5, 0, 0),
                     (10**9 + 1, 0, 0, 0), (10, 1, 1, 1, 3), (10, 1, 1, 1, None, 2),
                     (10, 1, 1, 1, 10, 0), (10, 1, 1, 1, 8, 9), (10, 1, 1, 1, 30, 11)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                c.audit(*args)
