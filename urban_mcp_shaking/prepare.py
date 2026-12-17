"""Rebuild two small extracts from the exact USGS and SEMOVI source files."""
import argparse
import csv
from decimal import Decimal
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

GRID = "0f8071cb0e110390aab113a864e325e6b2fae54191e1e2a1b7a63b71249b2f03"
METRO = "00df55afef5ab3c9738c6d1f4b751bfd2e6856f99f5c096cadcb0a67a85401ab"
COLUMNS = ["code", "line", "sequence", "station", "longitude", "latitude"]


def checked(path, expected, size):
    with path.open("rb") as f:
        data = f.read(size + 1)
    if len(data) != size or sha256(data).hexdigest() != expected:
        raise ValueError(f"Source size or SHA-256 mismatch for {path.name}")
    return data


def cut_grid(path):
    root = ET.fromstring(checked(path, GRID, 23593780))
    fields = [f.get("name") for f in root.findall("{*}grid_field")]
    if fields[:3] != ["LON", "LAT", "MMI"] or root.get("event_id") != "us2000ar20":
        raise ValueError("Unexpected ShakeMap schema")
    values = {}
    count = 0
    for row in root.findtext("{*}grid_data").strip().splitlines():
        count += 1
        lon, lat, value = row.split()[:3]
        x, y = float(lon), float(lat)
        if -99.5 <= x <= -98.8 and 19 <= y <= 19.75:
            scaled = Decimal(value) * 10
            if (x, y) in values or not 10 <= scaled <= 100 or scaled != int(scaled):
                raise ValueError("Invalid grid node")
            values[x, y] = int(scaled)

    xs = sorted({x for x, _ in values})
    ys = sorted({y for _, y in values})
    if (count, len(xs), len(ys), len(values)) != (416875, 85, 91, 7735):
        raise ValueError("Unexpected grid coverage")
    # Keep each printed coordinate rather than accumulating the rounded nominal step.
    matrix = [[values[x, y] for x in xs] for y in ys]
    return json.dumps({"longitude": xs, "latitude": ys, "mmi_tenths": matrix},
                      separators=(",", ":")).replace("],[", "],\n[") + "\n"


def stops(path):
    with ZipFile(BytesIO(checked(path, METRO, 50897))) as outer:
        kmz = outer.read("stcmetro_kmz/STC_Metro_estaciones.kmz")
    with ZipFile(BytesIO(kmz)) as inner:
        root = ET.fromstring(inner.read("doc.kml"))
    output = StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(COLUMNS)
    codes = set()
    for point in root.findall(".//{*}Placemark"):
        # In this pinned export the attributes are plain cells in the description.
        cells = re.findall(r"<td>([^<>]*)</td>", point.findtext("{*}description"))
        if len(cells) != 21 or cells[0] != "STC Metro":
            raise ValueError("Unexpected KML description")
        props = dict(zip(cells[1::2], cells[2::2]))
        code = props["CVE_EST"]
        if not code or code in codes:
            raise ValueError("Missing or duplicate line-stop identifier")
        codes.add(code)
        x, y, _ = point.findtext("{*}Point/{*}coordinates").strip().split(",")
        writer.writerow([code, props["LINEA"], props["EST"], props["NOMBRE"], x, y])
    if len(codes) != 195:
        raise ValueError("Station coverage changed")
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("grid", type=Path)
    parser.add_argument("metro", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    files = {"grid.json": cut_grid(args.grid), "stops.csv": stops(args.metro)}
    args.output.mkdir(parents=True, exist_ok=False)
    for name, content in files.items():
        data = content.encode("utf-8")
        (args.output / name).write_bytes(data)
        print(name, len(data), sha256(data).hexdigest())


if __name__ == "__main__":
    main()
