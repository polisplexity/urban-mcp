"""Align active grid imports and compute coincidence on one common support."""
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
import csv
from pathlib import Path
import re

from .prepare import SITES, START, stamp

CSV = Path(__file__).resolve().parents[1] / "cases/electric-load/import.csv"
SHA = "8ff270a9e7d269be9331112f2c7c2951c5550e823b17c3cff5737794625d7397"
LIMITS = ("Active grid import only. No feeder topology, reactive power, losses, "
          "equipment limits, safety assessment, tariff or forecast.")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def reference(path=CSV):
    text = path.read_text(encoding="utf-8")
    require(sha256(text.encode()).hexdigest() == SHA, "Unexpected import extract")
    rows = list(csv.DictReader(text.splitlines()))
    require(len(rows) == 720, "Expected 720 UTC hours")
    flags = []
    for i, row in enumerate(rows):
        require(row["utc_timestamp"] == stamp(START + timedelta(hours=i)), "Time misalignment")
        marker = set(row["flagged"].split("|")) if row["flagged"] else set()
        require(marker <= SITES.keys(), "Unknown marker")
        flags.append(marker)
    # Each interval lasts one hour, so its integer Wh also gives mean watts.
    watts = {site: [int(row[site + "_wh"]) for row in rows] for site in SITES}
    require(all(v >= 0 for values in watts.values() for v in values), "Negative import")
    return watts, flags


def operator(start_utc, interval_minutes, unit, series):
    require(type(interval_minutes) is int and interval_minutes in (15, 60),
            "interval_minutes must be 15 or 60")
    require(unit in ("W", "kW", "MW"), "unit must be W, kW or MW of mean active power")
    require(isinstance(start_utc, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:00Z",
                                                        start_utc), "start_utc must use YYYY-MM-DDTHH:MM:00Z")
    try:
        start = datetime.fromisoformat(start_utc.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Invalid start_utc") from exc
    require(1900 <= start.year <= 2100 and start.minute % interval_minutes == 0,
            "start_utc must align with the interval and fall within 1900 to 2100")
    require(type(series) is dict and 2 <= len(series) <= 12, "Supply 2 to 12 series")
    watts = {}
    factor = {"W": 1, "kW": 1000, "MW": 1000000}[unit]
    for name, values in series.items():
        require(type(name) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,23}", name),
                "Use short lowercase series IDs with letters, numbers and underscores")
        require(type(values) is list and 2 <= len(values) <= 7 * 24 * 60 // interval_minutes,
                "Each series needs at least two intervals and at most seven days")
        row = []
        for v in values:
            require(type(v) in (float, int) and 0 <= v <= 1e9 / factor,
                    "Supply finite, nonnegative mean loads up to 1 GW per site")
            w = Decimal(str(v)) * factor
            require(w == int(w), "Values must resolve to whole watts")
            row.append(int(w))
        watts[name] = row
    require(len({len(row) for row in watts.values()}) == 1, "All series must have equal length")
    return start, watts


def summary(start, minutes, watts, flags, include_flagged, *, daily=False):
    require(type(include_flagged) is bool, "include_flagged must be boolean")
    names = list(watts)
    n = len(flags)
    require(n > 0 and all(len(v) == n for v in watts.values()), "Unaligned series")
    times = [stamp(start + timedelta(minutes=i * minutes)) for i in range(n)]
    marked = [sorted(f.intersection(names)) for f in flags]
    use = [i for i, f in enumerate(marked) if include_flagged or not f]
    totals = [sum(row[i] for row in watts.values()) for i in range(n)]
    entries = {}
    for name, row in watts.items():
        idx = max(use, key=row.__getitem__) if use else None
        entries[name] = {
            "peak_kw": row[idx] / 1000 if use else None,
            "peak_utc": times[idx] if use else None,
            "energy_kwh": sum(row[i] for i in use) * minutes / 60000 if use else None,
            "flagged_intervals": sum(name in f for f in marked),
        }
    index = max(use, key=totals.__getitem__) if use else None
    high = totals[index] if use else None
    separate = sum(max(row[i] for i in use) for row in watts.values()) if use else None
    total = sum(totals[i] for i in use)
    result = dict(
        start_utc=times[0], end_exclusive_utc=stamp(start + timedelta(minutes=n * minutes)),
        interval_minutes=minutes, intervals=n, included_intervals=len(use),
        flagged_intervals=sum(bool(f) for f in marked), include_flagged=include_flagged,
        energy_kwh=total * minutes / 60000 if use else None,
        coincident_peak_kw=high / 1000 if use else None,
        peak_utc=times[index] if use else None,
        contributions_kw={name: row[index] / 1000 for name, row in watts.items()} if use else None,
        sum_individual_peaks_kw=separate / 1000 if use else None,
        peak_gap_kw=(separate - high) / 1000 if use else None,
        coincidence_factor=round(high / separate, 6) if separate else None,
        load_factor=round(total / (len(use) * high), 6) if high else None,
        sites=entries, limits=LIMITS,
    )
    if daily:
        result["hours"] = [
            dict(utc=times[i], flagged_sites=marked[i], included=i in use,
                 total_kw=totals[i] / 1000 if i in use else None,
                 site_kw={k: v[i] / 1000 for k, v in watts.items()} if i in use else None)
            for i in range(n)
        ]
    return result


def historical(dataset, sites=None, include_flagged=False, day=None):
    watts, flags = dataset
    if sites is None:
        sites = list(watts)
    require(type(sites) is list and 2 <= len(sites) <= 4 and all(k in watts for k in sites)
            and len(set(sites)) == len(sites), "Use 2 to 4 distinct published sites")
    require(day is None or type(day) is int and 1 <= day <= 30, "day must be 1 through 30")
    offset = (day - 1) * 24 if day else 0
    period = slice(offset, offset + 24 if day else None)
    result = summary(START + timedelta(hours=offset), 60, {k: watts[k][period] for k in sites},
                     flags[period], include_flagged, daily=day is not None)
    result.update(source="Open Power System Data / CoSSMic, Konstanz, 2020-04-15, adapted, CC BY 4.0",
                  source_url="https://data.open-power-system-data.org/household_data/2020-04-15/",
                  timing="Later UTC bucket label. Difference of successive last cumulative readings.",
                  quality="Flag either endpoint. All metrics share the selected intervals. "
                          "Unflagged data can still include publisher processing.")
    return result
