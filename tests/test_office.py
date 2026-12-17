"""Synthetic contracts for office schedule edits, end markers and hourly meters."""
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from urban_mcp_office import acquire, analysis, engine, review


def synthetic():
    keys = list(engine.METERS)
    lines = ["Program Version," + engine.VERSION]
    lines.extend(f"{i},1,{meter} [J] !Hourly" for i, meter in enumerate(keys, 10))
    lines.extend(["101,9,Electricity:Facility [J] !Monthly",
                  "102,9,NaturalGas:Facility [J] !Monthly",
                  "End of Data Dictionary", "1,ANNUAL,0,0,0,0"])
    counts = [0] * 13
    for m, d, h in engine.calendar_keys():
        lines.append(f"2,1,{m},{d},0,{h},0.00,60.00,Monday")
        lines.extend(f"{i},3600000" for i in range(10, 10 + len(keys)))
        counts[m] += 1
    for m in range(1, 13):
        lines.extend([f"4,1,{m}", f"101,{counts[m] * 3600000}", f"102,{counts[m] * 3600000}"])
    return "\n".join(lines + ["End of Data", ""])


class OfficeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = synthetic()

    def test_exact_schedule(self):
        data = b"other,0.9,\nUntil: 17:00,0.9,\n"
        with patch.object(engine, "MODEL_SHA", sha256(data).hexdigest()):
            self.assertEqual(engine.schedule(data, 90), data)
            self.assertEqual(engine.schedule(data, 60), b"other,0.9,\nUntil: 17:00,0.6,\n")
        with self.assertRaisesRegex(ValueError, "model"):
            engine.schedule(data, 60)
        with patch.object(engine, "MODEL_SHA", sha256(data * 2).hexdigest()):
            with self.assertRaisesRegex(ValueError, "unique"):
                engine.schedule(data * 2, 45)

    def test_boundaries_before_execution(self):
        for value in (True, 0, 89, 60.0, "60", None):
            with self.assertRaisesRegex(ValueError, "weekday_percent"):
                analysis.compare(value)
        for month in (False, "1", 13, 0, 5.5):
            with self.assertRaisesRegex(ValueError, "month"):
                analysis.peak_day(90, month)

    def test_end_status(self):
        end = "EnergyPlus Completed Successfully-- 352 Warning; 0 Severe Errors;"
        self.assertEqual(engine.completion(end), 352)
        for bad in ("", end.replace("0 Severe", "1 Severe"), "Terminated"):
            with self.assertRaises(ValueError):
                engine.completion(bad)

    def test_annual_synthetic_and_peak_tie(self):
        hours = engine.parse_meters(self.fixture)
        self.assertEqual(len(hours), 8760)
        run = engine.Run(90, "synthetic", 12, hours)
        with patch.object(engine, "run", return_value=run):
            profile = analysis.profile(90)
            self.assertEqual(profile["annual"]["electricity_kwh"], 8760)
            self.assertEqual(profile["months"][1]["gas_kwh"], 672)
            self.assertEqual(profile["native_warnings"], 12)
            feb = analysis.peak_day(90, 2)
            self.assertEqual(feb["peak"]["day"], 1)
            self.assertEqual(feb["peak"]["hour_end"], 1)
            self.assertEqual([h["hour_end"] for h in feb["hourly"]], list(range(1, 25)))
            self.assertFalse(any(analysis.compare(90)["scenario_minus_reference_kwh"].values()))

    def test_meter_integrity(self):
        for old, new in [("!Hourly", "!Daily"), ("1,ANNUAL", "1,Winter"),
                         ("2,1,1,1,0,1,", "2,1,1,1,0,2,"),
                         ("10,3600000", "10,nan"), ("10,3600000", "10,-1"),
                         ("10,3600000\n", ""), ("11,3600000", "10,3600000"),
                         ("60.00,Monday", "30.00,Monday"),
                         ("101,2678400000", "101,10"), ("End of Data\n", "")]:
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                engine.parse_meters(self.fixture.replace(old, new, 1))

    def test_reject_different_archive(self):
        with TemporaryDirectory() as d, self.assertRaisesRegex(ValueError, "SHA-256"):
            acquire.copy_checked(io.BytesIO(b"not the release"), Path(d) / "bundle")

    def test_review_rejects_drift(self):
        original = review.RECEIPT.read_bytes()
        expected = json.loads(original)
        self.assertEqual(expected["weather_sha256"], engine.WEATHER_SHA)
        self.assertEqual(expected["simulations"][0]["model_sha256"], engine.MODEL_SHA)
        self.assertEqual(sorted(r["weekday_percent"] for r in expected["simulations"]),
                         list(engine.OPTIONS))
        for key in ("electricity_kwh", "gas_kwh", "lighting_kwh"):
            other = json.loads(original)
            other["simulations"][0]["scenario"][key] += 1
            with self.assertRaisesRegex(ValueError, "Changed annual"):
                review.review(other, expected)
