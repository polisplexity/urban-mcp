"""Pure offline operations. Keep publisher periods separate from supplied intervals."""
import csv
from datetime import datetime, timedelta
from functools import lru_cache
import hashlib
import io
import math
from pathlib import Path
import re

from .prepare import FIELDS, SOURCE

FILE = Path(__file__).resolve().parents[1] / "cases/environmental-noise/observations.csv"
DIGEST = "68a72a6112ea5981f54f40c9771ed99f3ef325cecf10a5727bd16082ed1aef7c"
PERIODS = {"Ld": "07–19", "Le": "19–23", "Ln": "23–07", "LAeq": "whole month"}
MONTHS = tuple(f"{y}-{m:02d}" for y in (2024, 2025) for m in range(1, 13))
CREDIT = {
    "source": SOURCE, "snapshot": DIGEST,
    "credit": "Ayuntamiento de Madrid, SIVCA. Selected and reformatted monthly data, 2024–25.",
    "license": "https://creativecommons.org/licenses/by/4.0/",
    "scope": "Monitored station summaries in dB. Uptime unknown. No cause, exposure or compliance inference.",
}


def parse(raw):
    data = raw.replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Madrid extract digest mismatch")
    rows = csv.DictReader(io.StringIO(data.decode("utf-8")), strict=True)
    if rows.fieldnames != FIELDS:
        raise ValueError("Unexpected fields")
    sites = {}
    for row in rows:
        code, month = row["station"], row["month"]
        series = sites.setdefault(code, {})
        if not re.fullmatch("RF-[0-9]{2}", code) or not row["name"] or month in series or None in row:
            raise ValueError("Invalid station or duplicate label")
        levels = {k: None if row[k] == "" else float(row[k]) for k in PERIODS}
        if any(v is not None and not 0 <= v <= 200 for v in levels.values()):
            raise ValueError("Invalid level")
        series[month] = dict(month=month, name=row["name"], **levels)
    if len(sites) != 31 or any(tuple(s) != MONTHS for s in sites.values()):
        raise ValueError("Incomplete month index")
    return sites


@lru_cache(maxsize=1)
def reference():
    return parse(FILE.read_bytes())


def station(station_id):
    if station_id not in reference():
        raise ValueError("Unknown station. Use noise_month for the station list.")
    rows = list(reference()[station_id].values())
    return dict(CREDIT, station=station_id, madrid_periods=PERIODS, rows=rows,
                name_changed=len({r["name"] for r in rows}) > 1,
                observed_months={k: sum(r[k] is not None for r in rows) for k in PERIODS})


def select(month, metric):
    if month not in MONTHS:
        raise ValueError("Use YYYY-MM from 2024-01 through 2025-12")
    if metric not in PERIODS:
        raise ValueError("Choose Ld, Le, Ln or LAeq")
    return {code: (s[month]["name"], s[month][metric]) for code, s in reference().items()}


def monthly(month, metric="Ln"):
    rows = [dict(station=code, name=name, db=db)
            for code, (name, db) in select(month, metric).items()]
    rows.sort(key=lambda r: (r["db"] is None, -(r["db"] or 0), r["station"]))
    return dict(CREDIT, month=month, metric=metric, madrid_period=PERIODS[metric],
                observed=sum(r["db"] is not None for r in rows), total=len(rows), rows=rows)


def change(before, after, metric="Ln"):
    first, last = select(before, metric), select(after, metric)
    if before >= after:
        raise ValueError("Expected two months in chronological order")
    rows = []
    for code, (name, start) in first.items():
        new_name, end = last[code]
        issue = None
        if name != new_name:
            issue = "station_label_changed"
        elif start is None or end is None:
            issue = "missing_level"
        rows.append(dict(station=code, name_before=name, name_after=new_name,
                         before_db=start, after_db=end, excluded=issue,
                         delta_db=None if issue else round(end - start, 1)))
    rows.sort(key=lambda r: (r["excluded"] is not None, -(r["delta_db"] or 0), r["station"]))
    return dict(CREDIT, before=before, after=after, metric=metric, madrid_period=PERIODS[metric],
                pairing="Same code and label only. Instrument and location continuity unverified.",
                paired=sum(r["excluded"] is None for r in rows), total=len(rows), rows=rows)


def equivalent(start_utc, laeq_db, seconds):
    if not isinstance(start_utc, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", start_utc):
        raise ValueError("Supply a UTC start as YYYY-MM-DDTHH:MM:SSZ")
    if not isinstance(laeq_db, list) or not isinstance(seconds, list) or not (
            1 <= len(laeq_db) == len(seconds) <= 288):
        raise ValueError("Use 1 to 288 levels and matching durations")
    if any(type(x) not in (int, float) or not -50 <= x <= 200 for x in laeq_db):
        raise ValueError("Expected finite LAeq in dB from -50 to 200")
    if any(type(t) is not int or t < 1 for t in seconds) or sum(seconds) > 86400:
        raise ValueError("Use positive whole seconds spanning at most 24 hours")
    total = sum(seconds)
    try:
        end = datetime.fromisoformat(start_utc) + timedelta(seconds=total)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Invalid UTC date or end outside range") from exc
    energy = math.fsum(t * 10 ** (db / 10) for db, t in zip(laeq_db, seconds))
    return dict(source="operator supplied", start_utc=start_utc,
                end_exclusive_utc=end.isoformat().replace("+00:00", "Z"),
                seconds=total, intervals=len(seconds), laeq_db=round(10 * math.log10(energy / total), 6),
                scope="Consecutive A-weighted intervals at one receiver assumed. No gaps or overlaps allowed. "
                      "The caller must verify timing, units and calibration. No compliance assessment.")
