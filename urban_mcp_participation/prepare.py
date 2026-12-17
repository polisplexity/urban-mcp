"""Project only survey labels and channel counts from the reviewed municipal CSV."""
import csv
import hashlib
import io
from pathlib import Path
import sys

SOURCE = "2451766a25c7f45e80a89fef05d9466d7d9f317c558ca2118b80db7d2d6e621a"
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
FIELDS = ("month", "label", "responses", "in_person", "online", "mobile")


def extract(raw):
    if hashlib.sha256(raw).hexdigest() != SOURCE:
        raise ValueError("Source changed. Check the new edition, field definitions and channel exceptions.")
    rows = csv.reader(io.StringIO(raw.decode("latin1")), delimiter=";", strict=True)
    header = next(rows)
    if header[:2] != ["Distrito", "Año"] or not header[5].endswith("encuestas online"):
        raise ValueError("Check the survey header")
    records = []
    for row in rows:
        if not any(row):
            continue
        name, period = row[:2]
        month, year = period.split("-")
        date = f"20{year}-{MONTHS.index(month) + 1:02d}"
        total, in_person, online = row[3:6]
        mobile = ""
        if name == "Centro" and date == "2004-06":
            # The catalog and the workbook footnote both identify this as mobile.
            mobile, online = online, ""
        records.append((date, name, total, in_person, online, mobile))
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(sorted(records))
    return text.getvalue().encode("utf-8")


if __name__ == "__main__":
    source, target = map(Path, sys.argv[1:])
    data = extract(source.read_bytes())
    with target.open("xb") as out:
        out.write(data)
    print(hashlib.sha256(data).hexdigest())
