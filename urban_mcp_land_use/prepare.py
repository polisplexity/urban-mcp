"""Rebuild a compact district extract from one hash-locked DLUHC publication."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

SOURCE = "https://assets.publishing.service.gov.uk/media/63590544d3bf7f0bda9c614b/Live_Tables_-_Land_Use_Stock_2022.ods"
ODS_SHA256 = "395007ff30ae0b1648d92d6d85679d08ba1fc2d582dc96a2463df41d7e425677"
DATA = Path(__file__).resolve().parents[1] / "cases" / "england-land-use" / "stock.csv"
TABLE = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
OFFICE = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
DISTRICT = re.compile(r"E0[6789][0-9]{6}")
# Zero-based P400 group totals. Keep the publisher's separate vacant class.
GROUPS = {
    "community": (4, "Community service"),
    "defence": (5, "Defence"),
    "industry": (10, "Industry and commerce"),
    "minerals": (13, "Minerals and landfill"),
    "residential": (16, "Residential"),
    "transport": (20, "Transport and utilities"),
    "unknown_developed": (25, "Unknown developed use"),
    "agriculture": (31, "Agriculture"),
    "forest_open_water": (36, "Forest, open land and water"),
    "recreation": (37, "Outdoor recreation"),
    "gardens": (38, "Residential gardens"),
    "undeveloped": (39, "Undeveloped land"),
    "vacant": (43, "Vacant"),
}
FIELDS = ["code", "name", "total_ha", "developed_ha", "non_developed_ha", *GROUPS]


def sheet_rows(root, name):
    sheet, = [s for s in root.iter(TABLE+"table") if s.get(TABLE+"name") == name]
    for row in sheet.iter(TABLE+"table-row"):
        values = []
        for cell in row:
            count = int(cell.get(TABLE+"number-columns-repeated", "1"))
            value = cell.get(OFFICE+"value", "".join(cell.itertext()))
            values.extend([value] * min(count, 46 - len(values)))
        yield values


def extract(raw):
    if hashlib.sha256(raw).hexdigest() != ODS_SHA256:
        raise ValueError("Unexpected workbook digest")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        root = ET.fromstring(z.read("content.xml"))
    shares, areas = [list(sheet_rows(root, s)) for s in ("P400a", "P400b")]
    for rows in (shares, areas):
        for index, label in GROUPS.values():
            if rows[3 if index == 43 else 4][index] != label or rows[5][index] != "Total":
                raise ValueError("Unexpected group binding")
        if (rows[4][27], rows[4][41], rows[3][45]) != ("Developed use", "Non-developed", "Grand Total"):
            raise ValueError("Unexpected subtotal binding")

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(FIELDS)
    seen = set()
    flagged = checked = 0
    max_error = 0.0
    for i, row in enumerate(areas):
        if not DISTRICT.fullmatch(row[0]):
            continue
        code, name = row[:2]
        ref = shares[i]
        if code in seen or row[:2] != ref[:2] or float(ref[45]) != 100:
            raise ValueError("Authority identity or reference denominator changed")
        seen.add(code)
        values = []
        total = float(row[45])
        for col in [27, 41, *(col for col, _ in GROUPS.values())]:
            if row[col] == ref[col] == "-" and col not in (27, 41):
                flagged += 1
                values.append("-")
                continue
            ha = float(row[col])
            difference = abs(100 * ha / total - float(ref[col]))
            if not math.isfinite(difference) or difference > 1e-8:
                raise ValueError(f"Percentage mismatch in {code} at column {col+1}")
            max_error = max(difference, max_error)
            checked += 1
            values.append(f"{ha:.6f}")
        writer.writerow([code, name, f"{total:.6f}", *values])
    if len(seen) != 309 or flagged != 123:
        raise ValueError("Coverage or source markers changed")
    result = output.getvalue().encode()
    return result, {"authorities": len(seen), "paired_dashes": flagged, "percentages_checked": checked,
                    "max_error_pp_before_rounding": max_error, "source_sha256": ODS_SHA256,
                    "csv_sha256": hashlib.sha256(result).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--output", type=Path, help="Write a new copy instead of comparing with stock.csv")
    args = parser.parse_args()
    payload, receipt = extract(args.workbook.read_bytes())
    if args.output:
        with args.output.open("xb") as f:
            f.write(payload)
    elif DATA.read_bytes() != payload:
        raise SystemExit("The checked-in extract differs from the source")
    print(json.dumps(receipt, indent=2))
