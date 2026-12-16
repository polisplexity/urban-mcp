"""Compare an independently retained hourly event with both prepared SWMM inputs."""
import argparse
import csv
import datetime as dt
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo


class RainMismatch(ValueError):
    """An input does not meet the paired recipe's rainfall contract."""


def require(condition, reason):
    if not condition:
        raise RainMismatch(reason)


def millimetres(value):
    require(re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,6})?", value),
            "Expected a nonnegative amount in mm with at most six decimal places")
    return Decimal(value)


def unique_fields(pairs):
    require(len(dict(pairs)) == len(pairs), "Duplicate field in the reference")
    return dict(pairs)


def read_event(event, data):
    start = dt.datetime.fromisoformat(event["start_local"])
    require(start.tzinfo is None and start.time() == dt.time() and
            start.isoformat() == event["start_local"], "Expected local midnight")
    zone = dt.timezone.utc if event["timezone"] == "UTC" else ZoneInfo(event["timezone"])
    times = [start + dt.timedelta(hours=i) for i in range(73)]
    require(event["end_local"] == times[-1].isoformat() and event["hourly_intervals"] == 72,
            "Expected a 72-hour window with an exclusive end")
    offsets = {t.replace(tzinfo=zone, fold=fold).utcoffset() for t in times for fold in (0, 1)}
    require(len(offsets) == 1, "Clock change or ambiguous local hour requires a separate method")

    rows = list(csv.reader(io.StringIO(data.decode("utf-8")), strict=True))
    require(len(rows) == 73 and rows[0] == [
        "interval_start_local", "rainfall_mm", "trace_midpoint_used"
    ], "Expected the event header and exactly 72 intervals")
    midpoint = event["trace_midpoint_mm"]
    if midpoint is not None:
        require(type(midpoint) in (int, Decimal) and midpoint > 0, "Invalid trace midpoint")
        millimetres(str(midpoint))
    rain = []
    traces = 0
    for t, row in zip(times[:-1], rows[1:], strict=True):
        require(len(row) == 3 and row[0] == t.isoformat(), f"Expected interval {t.isoformat()}")
        value = millimetres(row[1])
        require(row[2] in ("true", "false"), "Missing or invalid trace flag")
        if row[2] == "true":
            require(value == midpoint, "Trace differs from the declared midpoint")
            traces += 1
        rain.append((t, value))
    expected_values = {
        "trace_intervals": traces,
        "trace_total_uncertainty_mm": traces * midpoint if traces else 0,
        "forcing_total_mm": sum(v for _, v in rain),
    }
    if "wet_day" in event:
        require(event["wet_day"] == times[24].date().isoformat(), "Expected middle calendar day")
        day = [v for _, v in rain[24:48]]
        expected_values["event_day_mm"] = sum(day)
        expected_values["selection_day_lower_bound_mm"] = sum(
            v for v, row in zip(day, rows[25:49], strict=True) if row[2] == "false")
    for field, expected in expected_values.items():
        require(type(event[field]) in (int, Decimal) and event[field] == expected,
                f"Reference disagrees with {field}")
    return rain


def parse_sections(data):
    sections = {}
    section = None
    for line in data.decode("utf-8-sig").splitlines():
        text = line.partition(";")[0].strip().upper()
        if text.startswith("["):
            require(text.endswith("]") and text not in sections, "Invalid or repeated INP section")
            section = text
            sections[section] = []
        elif text and section:
            sections[section].append(text.split())
    return sections


def topology(sections, counts):
    gauges = {row[0] for row in sections["[RAINGAGES]"]}
    require(len(gauges) == len(sections["[RAINGAGES]"]), "Duplicate rain gauge")
    assignments = {}
    for row in sections["[SUBCATCHMENTS]"]:
        require(len(row) >= 2 and row[1] in gauges and row[0] not in assignments,
                "Unknown gauge or duplicate subcatchment")
        assignments[row[0]] = row[1]
    for field, actual in (("raingages", gauges), ("subcatchments", assignments)):
        require(actual and type(counts[field]) is int and len(actual) == counts[field],
                f"Unexpected count for {field}")
    return gauges, assignments


def check_model(data, rain, counts, original):
    """Read only the explicit, single-series dialect emitted by the paired recipe."""
    sections = parse_sections(data)
    require(topology(sections, counts) == original,
            "Gauge identities or subcatchment assignments changed")
    start = rain[0][0]
    options = {
        "FLOW_UNITS": "CMS", "START_DATE": start.strftime("%m/%d/%Y"),
        "REPORT_START_DATE": start.strftime("%m/%d/%Y"),
        "END_DATE": (start + dt.timedelta(days=3)).strftime("%m/%d/%Y"),
        "START_TIME": "00:00:00", "REPORT_START_TIME": "00:00:00", "END_TIME": "00:00:00",
    }
    seen = set()
    for row in sections["[OPTIONS]"]:
        require(row[0] not in seen, "Repeated model option")
        seen.add(row[0])
        if row[0] in ("IGNORE_RAINFALL", "IGNORE_RUNOFF"):
            require(row[1:] == ["NO"], "Disabled forcing is unsupported")
        if row[0] in options:
            require(row[1:] == [options[row[0]]], f"Unexpected {row[0]}")
    require(options.keys() <= seen, "Incomplete clock or units")
    require(not sections.get("[ADJUSTMENTS]") and
            not any(r[0] == "USE" for r in sections.get("[FILES]", [])),
            "Adjustments or reused interface files require separate review")

    for row in sections["[RAINGAGES]"]:
        require(row[1:] == [
            "VOLUME", "1:00", "1.0", "TIMESERIES", "OBS_RAIN"
        ], "Incompatible rain gauge")

    series = [row for row in sections["[TIMESERIES]"] if row[0] == "OBS_RAIN"]
    require(len(series) == len(rain), "Incomplete or extended OBS_RAIN series")
    for (t, value), row in zip(rain, series, strict=True):
        require(len(row) == 4 and row[1:3] == [t.strftime("%m/%d/%Y"), t.strftime("%H:%M")]
                and millimetres(row[3]) == value, f"OBS_RAIN mismatch at {t.isoformat()}")


def check(source, reference, models):
    files = {"model.inp": source.read_bytes(),
             "quality.json": (reference / "quality.json").read_bytes(),
             "rainfall.csv": (reference / "rainfall.csv").read_bytes(),
             "baseline.inp": (models / "baseline.inp").read_bytes(),
             "capacity75.inp": (models / "capacity75.inp").read_bytes()}
    digests = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    quality = json.loads(files["quality.json"], parse_float=Decimal, object_pairs_hook=unique_fields)
    require(digests["model.inp"] == quality["source_binding"]["original_model_sha256"],
            "Original model hash differs from reference")
    source_sections = parse_sections(files["model.inp"])
    units = [row[1:] for row in source_sections["[OPTIONS]"] if row[0] == "FLOW_UNITS"]
    require(quality["flow_units"] == "CMS" and units == [["CMS"]], "Expected metric CMS reference")
    require(all(row[0] != "OBS_RAIN" for row in source_sections.get("[TIMESERIES]", [])),
            "Original model already uses OBS_RAIN")
    original = topology(source_sections, quality["counts"])
    event = quality["event"]
    rain = read_event(event, files["rainfall.csv"])
    for name in ("baseline.inp", "capacity75.inp"):
        try:
            check_model(files[name], rain, quality["counts"], original)
        except RainMismatch as exc:
            raise RainMismatch(f"{name}: {exc}") from exc
    return {
        "rain_binding_matches": True,
        "sha256": digests,
        "start_local": event["start_local"], "timezone": event["timezone"],
        "hours_per_model": len(rain), "gauges": len(original[0]),
        "subcatchments": len(original[1]), "trace_intervals": int(event["trace_intervals"]),
        "total_mm": str(event["forcing_total_mm"]),
        "trace_uncertainty_mm": str(event["trace_total_uncertainty_mm"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Original model INP")
    parser.add_argument("--reference", type=Path, required=True, help="Retained quality.json and rainfall.csv")
    parser.add_argument("--models", type=Path, required=True, help="Prepared baseline.inp and capacity75.inp")
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.source, args.reference, args.models), indent=2))
    except (ValueError, KeyError, TypeError, OSError, csv.Error, ArithmeticError) as exc:
        reason = str(exc) if isinstance(exc, RainMismatch) else type(exc).__name__
        print(json.dumps({"rain_binding_matches": False, "reason": reason}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
