"""Read published land-use aggregates. Keep hypothetical transfers out of the data."""
import csv
from functools import lru_cache
import hashlib
import io
import math

from .prepare import DATA, DISTRICT, FIELDS, GROUPS, ODS_SHA256, SOURCE

CSV_SHA256 = "53c9ff7156dd4a3fba8506120fdbb3829e522b2035dfdf0a553bdd80a0aaad15"
PROVENANCE = {
    "observation": "April 2022",
    "boundary": "England local authority districts, 2021 boundaries at mean high tide",
    "source": "DLUHC, Land use in England 2022, P400b group totals in hectares",
    "url": SOURCE, "workbook_sha256": ODS_SHA256, "extract_sha256": CSV_SHA256,
    "attribution": "Contains public sector information licensed under the Open Government Licence v3.0. "
                   "Crown copyright 2022. Adapted from DLUHC.",
    "license_url": "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
}
LIMITS = ("Shares use the published grand total including water. A dash is returned as null. "
          "Gardens are separate from residential use. Vacant land is a separate class. "
          "These figures do not establish zoning, buildability or current use.")
TYPES = {"developed": "Developed use", "non_developed": "Non-developed use"}
LABELS = {**TYPES, **{key: label for key, (_, label) in GROUPS.items()}}


def category(key):
    col = GROUPS[key][0]
    if col == 43:
        return "vacant"
    return "developed" if col < 27 else "non_developed"


def parse(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8")))
    if reader.fieldnames != FIELDS:
        raise ValueError("Unexpected extract schema")
    records = {}
    for row in reader:
        code = row["code"]
        if (not DISTRICT.fullmatch(code) or code in records or not row["name"].strip()
                or None in row or None in row.values()):
            raise ValueError("Invalid or duplicate district")
        total = float(row["total_ha"])
        values = {key: float(row[key+"_ha"]) for key in TYPES}
        values.update({k: None if row[k] == "-" else float(row[k]) for k in GROUPS})
        if not math.isfinite(total) or total <= 0 or any(
                v is not None and not 0 <= v <= total for v in values.values()):
            raise ValueError("Invalid hectare value")
        # Check the sum of reported values without assigning numbers to dashes.
        for kind in TYPES:
            subtotal = math.fsum(values[k] for k in GROUPS if category(k) == kind and values[k] is not None)
            if abs(subtotal - values[kind]) > 0.000005:
                raise ValueError("Inconsistent subtotal")
        if abs(math.fsum(values[k] for k in GROUPS if values[k] is not None) - total) > 0.000008:
            raise ValueError("Inconsistent grand total")
        records[code] = {"code": code, "name": row["name"], "total_ha": total, "values": values}
    if len(records) != 309:
        raise ValueError("Incomplete district list")
    return records


@lru_cache(maxsize=1)
def database():
    raw = DATA.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CSV_SHA256:
        raise ValueError("Extract digest mismatch")
    return parse(raw)


def district(code):
    if not isinstance(code, str) or code not in database():
        raise ValueError("Unknown district. Find a 2021 ONS code with find_land_use_areas.")
    return database()[code]


def identity(row):
    return {k: row[k] for k in ("code", "name", "total_ha")}


def find(query="", offset=0, limit=20):
    if not isinstance(query, str) or len(query) > 80:
        raise ValueError("Use a name fragment or district code up to 80 characters")
    if type(offset) is not int or not 0 <= offset <= 309 or type(limit) is not int or not 1 <= limit <= 30:
        raise ValueError("Use an offset from 0 to 309 and a limit from 1 to 30")
    term = query.strip().casefold()
    matches = [identity(row) for code, row in database().items()
               if term in row["name"].casefold() or term in code.casefold()]
    return {"count": len(matches), "areas": matches[offset:offset+limit],
            "next_offset": offset+limit if offset+limit < len(matches) else None,
            "source": PROVENANCE}


def metric(area, total):
    return {"ha": area, "percent": None if area is None else round(100*area/total, 6)}


def compare(left_code, right_code):
    left, right = district(left_code), district(right_code)
    if left_code == right_code:
        raise ValueError("Choose two distinct districts")
    results = {}
    for key, label in LABELS.items():
        a, b = left["values"][key], right["values"][key]
        complete = a is not None and b is not None
        results[key] = {
            "label": label,
            "left": metric(a, left["total_ha"]), "right": metric(b, right["total_ha"]),
            "difference_ha": round(a - b, 6) if complete else None,
            "difference_pp": round(100*(a/left["total_ha"] - b/right["total_ha"]), 6) if complete else None,
        }
    return {"left": identity(left), "right": identity(right), "direction": "left minus right",
            "subtotals": {k: results[k] for k in TYPES},
            "groups": {k: {"type": category(k), **results[k]} for k in GROUPS},
            "source": PROVENANCE, "limits": LIMITS}


def transfer(code, from_group, to_group, hectares):
    row = district(code)
    if from_group not in GROUPS or to_group not in GROUPS or from_group == to_group:
        raise ValueError("Choose two distinct group keys from compare_land_use, excluding subtotals")
    if type(hectares) not in (float, int) or not 0 < hectares <= row["total_ha"] or round(hectares, 6) != hectares:
        raise ValueError("Use a positive hectare amount within the district total with up to six decimals")
    values = row["values"]
    if values[from_group] is None or values[to_group] is None:
        raise ValueError("Source dash prevents this transfer")
    if hectares > values[from_group]:
        raise ValueError("Transfer exceeds reported area in the source group")
    total = row["total_ha"]
    changes = {}
    for key, delta in ((from_group, -hectares), (to_group, hectares)):
        before = values[key]
        changes[key] = {"reported": metric(before, total),
                        "hypothetical": metric(round(before + delta, 6), total),
                        "difference_pp": round(100*delta/total, 6)}
    return {"district": identity(row), "from_group": from_group, "to_group": to_group,
            "hypothetical_transfer_ha": hectares, "changes": changes,
            "assumption": "Fixed total. Only the two group areas change. No parcels identified, "
                          "no planning permission implied and no forecast.",
            "source": PROVENANCE, "limits": LIMITS}
