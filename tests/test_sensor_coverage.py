"""Real-station regressions plus small synthetic checks for missing and invalid readings."""
from copy import deepcopy
import unittest

from urban_mcp_sensor import counts, prepare


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.start = "2026-01-01T00:00:00Z"
        self.row = dict(sensor="x", unit="count", start_utc=self.start,
                        count=0, result_utc="2026-01-01T00:30:00.000Z")

    def test_complete_week_and_local_boundary(self):
        week = counts.week()
        self.assertEqual(week["station"], "0006910")
        self.assertEqual(week["start_utc"], "2026-12-06T23:00:00Z")
        self.assertEqual(week["end_exclusive_utc"], "2026-12-13T23:00:00Z")
        self.assertEqual((week["observed"], week["zero_slots"]), (672, 145))
        self.assertEqual(week["status"], dict(within=155, late=517))
        self.assertEqual((week["observed_sum"], week["within_sum"]), (3793, 528))
        self.assertEqual([d["observed_sum"] for d in week["days"]], [851, 747, 499, 508, 669, 369, 150])
        self.assertEqual(counts.day("2026-12-07")["rows"][0]["delay_ms"], 62204898)
        self.assertEqual(counts.week(10080)["within_sum"], 3793)
        self.assertIsNone(counts.week(0)["within_sum"])

    def test_rolling_peaks_and_ties(self):
        peak = counts.peak()
        self.assertEqual((peak["complete"], peak["peak_detections"]), (669, 122))
        self.assertEqual(peak["tied_windows"][0]["start_cet"], "2026-12-07T07:45:00+01:00")
        late_filter = counts.peak(60, 15)
        self.assertEqual(late_filter["complete"], 147)
        self.assertEqual(late_filter["peak_detections"], 62)
        self.assertEqual(len(counts.peak(30)["tied_windows"]), 4)
        self.assertIsNone(counts.peak(120, 0)["peak_detections"])
        self.assertEqual(counts.peak(120, 0)["tied_windows"], [])

    def test_api_contract(self):
        stream = dict(prepare.IDENTITY)
        doc = {"@iot.id": stream["stream"], "Thing": {"@iot.id": stream["thing"],
               "properties": {"assetID": stream["station"]}}, "Sensor": {"@iot.id": 5669},
               "ObservedProperty": {"@iot.id": 5671}, "unitOfMeasurement": {"name": "Anzahl"},
               "observationType": "http://www.opengis.net/def/ogc-om/OM_CountObservation",
               "properties": {"layerName": "Anzahl_Fahrraeder_Zaehlstelle_15-Min",
                              "serviceName": "HH_STA_Verkehrsdaten_Rad_Infrarotdetektoren",
                              "aggregationMethod": "count", "resultNature": "processed"}}
        page = {"@iot.count": 1, "value": [dict.fromkeys(prepare.COLUMNS)]}
        prepare.validate(doc, page)
        for key, field in [("Sensor", "@iot.id"), ("ObservedProperty", "@iot.id"),
                           ("unitOfMeasurement", "name"), ("properties", "layerName")]:
            altered = deepcopy(doc)
            altered[key][field] = "other"
            with self.assertRaises(ValueError):
                prepare.validate(altered, page)
        for invalid in [{"@iot.nextLink": "next"}, {"@iot.count": 2}, {"value": [{"resultQuality": 1}]}]:
            with self.assertRaises(ValueError):
                prepare.validate(doc, {**page, **invalid})

    def test_digest_guards(self):
        raw = counts.FILE.read_bytes()
        self.assertEqual(len(counts.parse(raw)), 672)
        with self.assertRaisesRegex(ValueError, "digest"):
            counts.parse(raw[:-1])
        with self.assertRaisesRegex(ValueError, "revision"):
            prepare.extract(b"{}", b"{}")

    def test_zeros_absences_and_two_clocks(self):
        later = dict(self.row, start_utc="2026-01-01T00:30:00Z", count=None)
        report = counts.supplied("x", self.start, 3, [later, self.row])
        self.assertEqual(report["status"], dict(within=1, absent=1, null_count=1))
        self.assertEqual(report["within_sum"], 0)
        self.assertIsNone(counts.supplied("x", self.start, 2, [])["observed_sum"])
        for result, expected in [(None, "unknown_time"), ("2026-01-01T00:30:00.001Z", "late"),
                                 ("2026-01-01T00:14:59.999Z", "before_end")]:
            r = counts.supplied("x", self.start, 1, [dict(self.row, result_utc=result)])
            self.assertEqual(r["status"], {expected: 1})
            self.assertIsNone(r["within_sum"])

    def test_reject_invalid_rows(self):
        for patch in [dict(start_utc="2026-01-01T00:15:00Z"), dict(start_utc="2026-01-01T00:14:59Z"),
                      dict(result_utc=self.start[:-1]), dict(result_utc="2026-01-01T00:30:00.0001Z"),
                      dict(count=-1), dict(count=True), dict(count=1.5), dict(sensor="y"), dict(unit="W")]:
            with self.assertRaises(ValueError):
                counts.supplied("x", self.start, 1, [dict(self.row, **patch)])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            counts.supplied("x", self.start, 2, [self.row, self.row])

    def test_limits(self):
        for bad in [0, 97, True]:
            with self.assertRaises(ValueError):
                counts.supplied("x", self.start, bad, [])
        for query in [lambda: counts.peak(45), lambda: counts.week(10081), lambda: counts.day("2026-12-14"),
                      lambda: counts.supplied("x", "9999-12-31T23:45:00Z", 2, []),
                      lambda: counts.supplied("x", "2026-01-01T00:01:00Z", 1, [])]:
            with self.assertRaises(ValueError):
                query()
