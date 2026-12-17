"""Select Madrid's 2024 and 2025 monthly indicator rows from one local snapshot."""
import csv
import hashlib
import io
from pathlib import Path
import re
import sys

SOURCE_SHA256 = "ef5235d72797937ce2dd673858d248f39de241ce4e39946306faa66b14e06ddc"
SOURCE = ("https://datos.madrid.es/dataset/211356-0-contaminacion-acustica/resource/"
          "211356-0-contaminacion-acustica-csv/download/ruido_mensual_acumulado.csv")
FIELDS = ["station", "name", "month", "Ld", "Le", "Ln", "LAeq"]


def extract(raw):
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError("Monthly archive changed. Review source, license, schema and time coverage.")
    rows = csv.reader(io.StringIO(raw.decode("latin1")), delimiter=";", strict=True)
    if next(rows) != "Estación;Nombre;Año;Mes;Ld;Le;Ln;LAeq;L1;L10;L50;L90;L99".split(";"):
        raise ValueError("Unexpected header")
    selected = []
    for row in rows:
        if row[2] not in ("2024", "2025"):
            continue
        code, name, year, month, *levels = row[:8]
        if len(row) != 13 or any(not re.fullmatch(r"(?:[0-9]{1,3}(?:,[0-9])?|N/D)?", x)
                                for x in levels):
            raise ValueError("Check Madrid monthly data format")
        selected.append([code, name, f"{year}-{int(month):02d}", *(
            "" if level == "N/D" else level.replace(",", ".") for level in levels)])
    result = io.StringIO()
    writer = csv.writer(result, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(sorted(selected, key=lambda row: (row[0], row[2])))
    return result.getvalue().encode("utf-8")


if __name__ == "__main__":
    source, destination = map(Path, sys.argv[1:])
    data = extract(source.read_bytes())
    with destination.open("xb") as out:
        out.write(data)
    print(hashlib.sha256(data).hexdigest())
