"""Historical ShakeMap exposure, using the published angular grid coordinates."""
from bisect import bisect_left
import csv
from functools import lru_cache
from hashlib import sha256
import json
import math
from pathlib import Path

CASE = Path(__file__).resolve().parents[1] / "cases/shaking-exposure"
GRID_SHA = "ca202557c56752d0d33895b906c179d23ae8e3acda91b24919f9af794120e98b"
STOP_SHA = "14f2411999cbca032b987f8c3107b1ea922cddd6dce8b817ea1680cbb7323366"
LINES = ("01", "02", "03", "04", "05", "06", "07", "08", "09", "12", "A", "B")
GRID_URL = "https://earthquake.usgs.gov/product/shakemap/us2000ar20/atlas/1594399976203/download/grid.xml"
STOPS_URL = "https://datos.cdmx.gob.mx/dataset/lineas-y-estaciones-del-metro"


def checked(name, digest):
    text = (CASE / name).read_text(encoding="utf-8")
    if sha256(text.encode()).hexdigest() != digest:
        raise ValueError(f"Source extract differs from the reviewed version: {name}")
    return text


@lru_cache(maxsize=1)
def grid():
    return json.loads(checked("grid.json", GRID_SHA))


@lru_cache(maxsize=1)
def inventory():
    rows = list(csv.DictReader(checked("stops.csv", STOP_SHA).splitlines()))
    for row in rows:
        for field in ("longitude", "latitude"):
            row[field] = float(row[field])
    return rows


def number(value, minimum, maximum):
    return type(value) in (int, float) and minimum <= value <= maximum and math.isfinite(value)


def context(threshold, metro):
    if not number(threshold, 1, 10):
        raise ValueError("threshold must be a number from 1 to 10 MMI")
    data = {
        "event": "us2000ar20", "event_utc": "2017-09-19T18:14:38Z",
        "source": "USGS ShakeMap Atlas v4, automatic map version 1", "grid_url": GRID_URL,
        "bounds_lon_lat": [-99.5, 19.0, -98.8, 19.75], "threshold_mmi": threshold,
        "method": "Nearest published longitude and latitude. At or above the specified MMI.",
        "limits": "Modelled historical shaking only. Out-of-window points are unknown. "
                  "No measurements at sites, damage, service status, safety rating or forecast.",
    }
    if metro:
        data.update(unit="line-stop record, including each transfer line separately",
                    inventory="Sistema de Transporte Colectivo / SEMOVI, 2026-08-28, adapted from KMZ",
                    license="https://creativecommons.org/licenses/by/4.0/",
                    inventory_url=STOPS_URL)
    else:
        data.update(unit="input point, in supplied order including repeats")
    return data


def bracket(axis, value):
    """Return nearest index and the enclosing indices. Break ties to the smaller coordinate."""
    if value < axis[0] or value > axis[-1]:
        return None
    hi = bisect_left(axis, value)
    if value == axis[hi]:
        return hi, (hi,)
    lo = hi - 1
    nearest = lo if value <= (axis[lo] + axis[hi]) / 2 else hi
    return nearest, (lo, hi)


def sample(lon, lat, threshold):
    if not number(lon, -180, 180) or not number(lat, -90, 90):
        raise ValueError("Expected valid WGS84 longitude and latitude")
    dataset = grid()
    xs, ys, z = dataset["longitude"], dataset["latitude"], dataset["mmi_tenths"]
    i, j = bracket(xs, lon), bracket(ys, lat)
    if i is None or j is None:
        return dict(node=None, mmi=None, meets_threshold=None, local_range=None,
                    crosses_threshold=None)
    values = [z[y][x] / 10 for x in i[1] for y in j[1]]
    mmi = z[j[0]][i[0]] / 10
    return dict(node=[xs[i[0]], ys[j[0]]], mmi=mmi, meets_threshold=mmi >= threshold,
                local_range=[min(values), max(values)],
                crosses_threshold=min(values) < threshold <= max(values))


def counts(rows):
    covered = sum(r["mmi"] is not None for r in rows)
    matches = sum(r["meets_threshold"] is True for r in rows)
    return dict(total=len(rows), covered=covered, unknown=len(rows) - covered,
                at_or_above=matches, below=covered - matches,
                pct_of_covered=round(100 * matches / covered, 2) if covered else None,
                local_range_crosses_threshold=sum(r["crosses_threshold"] is True for r in rows))


def points(coordinates, threshold):
    result = context(threshold, False)
    if not isinstance(coordinates, list) or not 1 <= len(coordinates) <= 50:
        raise ValueError("coordinates must contain 1 to 50 pairs")
    rows = []
    for index, pair in enumerate(coordinates):
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("Supply each point as [longitude, latitude]")
        rows.append(dict(index=index, **sample(*pair, threshold)))
    return dict(result, counts=counts(rows), points=rows)


def stops(threshold, line=None):
    return [dict(r, **sample(r["longitude"], r["latitude"], threshold))
            for r in inventory() if line is None or r["line"] == line]


def summary(threshold):
    result = context(threshold, True)
    rows = stops(threshold)
    return dict(result, counts=counts(rows),
                lines={k: counts([r for r in rows if r["line"] == k]) for k in LINES})


def stations(line, threshold):
    result = context(threshold, True)
    if line not in LINES:
        raise ValueError("Use an exact line code from metro_shaking_summary")
    rows = stops(threshold, line)
    return dict(result, line=line, counts=counts(rows), stops=rows)
