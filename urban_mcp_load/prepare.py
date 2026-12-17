"""Prepare one public UTC month of grid import from cumulative OPSD readings."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import argparse
import csv
import io
from pathlib import Path

SOURCE = "https://data.open-power-system-data.org/household_data/2020-04-15/household_data_60min_singleindex.csv"
SOURCE_SHA = "15956440b27465686eae2abf5895cbc3dab80f934a891bcb2f4f944428e97d60"
START = datetime(2016, 9, 1, tzinfo=timezone.utc)
SITES = {"warehouse": "DE_KN_industrial1_grid_import", "craft": "DE_KN_industrial2_grid_import",
         "institute": "DE_KN_industrial3_grid_import", "school": "DE_KN_public1_grid_import"}


def stamp(instant):
    return instant.strftime("%Y-%m-%dT%H:%M:%SZ")


def increment(previous, current, name):
    first, last = Decimal(previous[name]), Decimal(current[name])
    if not first.is_finite() or not last.is_finite() or not 0 <= first <= last:
        raise ValueError("Invalid or decreasing cumulative reading")
    value = (last - first) * 1000
    if value != int(value):
        raise ValueError("Expected integral Wh")
    return int(value)


def extract(path):
    with path.open("rb") as f:
        raw = f.read(15654560)
    if sha256(raw).hexdigest() != SOURCE_SHA:
        raise ValueError("Expected the pinned OPSD hourly table")
    stamps = [stamp(START + timedelta(hours=h)) for h in range(-1, 720)]
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    source = [r for r in reader if stamps[0] <= r["utc_timestamp"] <= stamps[-1]]
    if [r["utc_timestamp"] for r in source] != stamps:
        raise ValueError("Need 721 consecutive readings including the preceding hour")
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["utc_timestamp", *(k + "_wh" for k in SITES), "flagged"])
    for previous, current in zip(source, source[1:]):
        flags = set(previous["interpolated"].split(" | ")) | set(current["interpolated"].split(" | "))
        values = [increment(previous, current, name) for name in SITES.values()]
        writer.writerow([current["utc_timestamp"], *values,
                         "|".join(k for k, name in SITES.items() if name in flags)])
    return out.getvalue().encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hourly_csv", type=Path)
    parser.add_argument("new_output_csv", type=Path)
    args = parser.parse_args()
    result = extract(args.hourly_csv)
    with args.new_output_csv.open("xb") as f:
        f.write(result)
    print(sha256(result).hexdigest())
