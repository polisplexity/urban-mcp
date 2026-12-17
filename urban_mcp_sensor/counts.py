"""Align quarter-hour counts on observation time and inspect the second clock."""
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import hashlib
import io
from pathlib import Path
import re

from .prepare import COLUMNS, IDENTITY

FILE = Path(__file__).resolve().parents[1] / "cases/sensor-coverage/observations.csv"
DIGEST = "0183d5757106b07b0d49ce33a7f6c9692f7e06fe196269a93587bcfdab473244"
STEP = timedelta(minutes=15)
CET = timezone(timedelta(hours=1))
START = datetime(2026, 12, 7, tzinfo=CET).astimezone(timezone.utc)
CREDIT = dict(IDENTITY, snapshot=DIGEST, unit="bicycle detections per quarter hour",
              source="https://suche.transparenz.hamburg.de/dataset/verkehrsdaten-rad-infrarotdetektoren-hamburg20",
              license="dl-de/by-2-0 https://www.govdata.de/dl-de/by-2-0",
              credit="Freie und Hansestadt Hamburg, Behörde für Verkehr und Mobilitätswende. "
                     "Selected station, UTC alignment and derived summaries.",
              scope="Processed counts. Result time is not evidence of first publication, "
                    "device uptime or unique riders.")


def utc(stamp):
    return stamp.isoformat().replace("+00:00", "Z")


def parse_time(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,3})?Z", value):
        raise ValueError("Expected UTC timestamp with Z and at most millisecond precision")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def check_delay(delay):
    if type(delay) is not int or not 0 <= delay <= 10080:
        raise ValueError("Use a result delay budget of 0 to 10080 minutes")


def align(start, slots, readings, sensor):
    if start.minute % 15 or start.second or start.microsecond:
        raise ValueError("Expected a quarter-hour boundary")
    try:
        end = start + slots * STEP
    except OverflowError as exc:
        raise ValueError("Window end outside supported dates") from exc
    found = {}
    for item in readings:
        if item["sensor"] != sensor or item["unit"] != "count":
            raise ValueError("Mixed sensor or unit. Use one sensor and count units.")
        at = parse_time(item["start_utc"])
        if not start <= at < end or (at - start) % STEP:
            raise ValueError("Observation outside the grid or off a quarter-hour boundary")
        if at in found:
            raise ValueError("Duplicate quarter hour")
        count = item["count"]
        if count is not None and (type(count) is not int or not 0 <= count <= 1000000000):
            raise ValueError("Use nonnegative integer counts up to one billion or null")
        result_time = item["result_utc"]
        delay = None
        if result_time is not None:
            delta = parse_time(result_time) - (at + STEP)
            delay = delta // timedelta(milliseconds=1)
        found[at] = dict(start_utc=utc(at), count=count, result_utc=result_time,
                         delay_ms=delay, observation_id=item.get("observation_id"))
    return [found.get(start + i * STEP, dict(start_utc=utc(start + i * STEP), count=None,
                                             result_utc=None, delay_ms=None, observation_id=None,
                                             missing=True)) for i in range(slots)]


def parse(raw):
    data = raw.replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Hamburg observation digest mismatch")
    reader = csv.DictReader(io.StringIO(data.decode("ascii")), strict=True)
    if tuple(reader.fieldnames) != COLUMNS:
        raise ValueError("Incorrect observation header")
    readings = []
    seen = set()
    for row in reader:
        key = int(row["@iot.id"])
        begin, last = row["phenomenonTime"].split("/")
        if key in seen or parse_time(last) - parse_time(begin) != STEP - timedelta(seconds=1):
            raise ValueError("Duplicate observation ID or incorrect interval")
        seen.add(key)
        readings.append(dict(sensor=IDENTITY["sensor"], unit="count", observation_id=key,
                             start_utc=begin, count=int(row["result"]), result_utc=row["resultTime"]))
    return align(START, 672, readings, IDENTITY["sensor"])


@lru_cache(maxsize=1)
def reference():
    return parse(FILE.read_bytes())


def classify(row, budget_ms):
    if row.get("missing"):
        return "absent"
    if row["count"] is None:
        return "null_count"
    delay = row["delay_ms"]
    if delay is None:
        return "unknown_time"
    if delay < 0:
        return "before_end"
    return "within" if delay <= budget_ms else "late"


def summarize(rows, delay_minutes, detail=False):
    check_delay(delay_minutes)
    result = [dict(r, status=classify(r, delay_minutes * 60000)) for r in rows]
    counts = Counter(r["status"] for r in result)
    values = [r["count"] for r in rows if r["count"] is not None]
    timely = [r["count"] for r in result if r["status"] == "within"]
    report = dict(start_utc=rows[0]["start_utc"], end_exclusive_utc=utc(parse_time(rows[-1]["start_utc"]) + STEP),
                  delay_minutes=delay_minutes, slots=len(rows), observed=len(values),
                  zero_slots=values.count(0), observed_sum=sum(values) if values else None,
                  within_sum=sum(timely) if timely else None, status=dict(counts))
    if detail:
        report["rows"] = result
    return report


def week(delay_minutes=15):
    rows = reference()
    days = [summarize(rows[i:i + 96], delay_minutes) for i in range(0, 672, 96)]
    for i, summary in enumerate(days):
        summary["date_cet"] = f"2026-12-{7 + i:02d}"
    return dict(CREDIT, **summarize(rows, delay_minutes), days=days)


def day(date_cet, delay_minutes=15):
    if date_cet not in [f"2026-12-{d:02d}" for d in range(7, 14)]:
        raise ValueError("Choose a Hamburg date from 2026-12-07 through 2026-12-13")
    i = (int(date_cet[-2:]) - 7) * 96
    return dict(CREDIT, date_cet=date_cet, **summarize(reference()[i:i + 96], delay_minutes, True))


def peak(window_minutes=60, delay_minutes=None):
    if type(window_minutes) is not int or window_minutes not in (15, 30, 60, 120):
        raise ValueError("Choose a 15, 30, 60 or 120 minute window")
    if delay_minutes is not None:
        check_delay(delay_minutes)
    rows = reference()
    size = window_minutes // 15
    possible = len(rows) - size + 1
    valid = []
    for i in range(possible):
        span = rows[i:i + size]
        if any(r["count"] is None for r in span):
            continue
        if delay_minutes is not None and any(classify(r, delay_minutes * 60000) != "within" for r in span):
            continue
        valid.append((sum(r["count"] for r in span), i))
    high = max((v for v, _ in valid), default=None)
    peaks = [dict(start_cet=(START + i * STEP).astimezone(CET).isoformat(),
                  end_exclusive_cet=(START + (i + size) * STEP).astimezone(CET).isoformat())
             for value, i in valid if value == high]
    return dict(CREDIT, window_minutes=window_minutes, delay_minutes=delay_minutes, candidates=possible,
                complete=len(valid), peak_detections=high, tied_windows=peaks)


def supplied(sensor, start_utc, slots, readings, delay_minutes=15):
    if not isinstance(sensor, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", sensor):
        raise ValueError("Use an anonymous sensor ID of 1 to 32 letters, digits, underscores or hyphens")
    if type(slots) is not int or not 1 <= slots <= 96 or not isinstance(readings, list) or len(readings) > slots:
        raise ValueError("Supply 1 to 96 slots and at most one observation per slot")
    rows = align(parse_time(start_utc), slots, readings, sensor)
    return dict(source="operator supplied", sensor=sensor, unit="count per quarter hour",
                scope="Delay from exclusive end to result timestamp. Missing counts remain unknown. "
                      "Caller verifies sensor identity, timing and calibration.",
                **summarize(rows, delay_minutes, True))
