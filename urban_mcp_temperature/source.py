"""Read a single locally mounted publication. Never fetch or extract files."""
from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
from io import BytesIO
import math
from pathlib import Path
from zipfile import ZipFile

ARCHIVE = Path("/data/24REDMET.zip")
ZIP_SHA = "6a8047004fdc9a9d52f5556e463dd821135b80ebdde3a4a15901109ca9e23031"
XLS_SHA = "e74aa1fa50a0a0ea8c44cf0e402cf8473ab00f7c1df9fe0fcc3c34750d990f69"
URL = "https://www.aire.cdmx.gob.mx/descargas/Opendata/Bases_publicas/REDMET/24REDMET.zip"
CODES = tuple("ACO AJM AJU BJU CHO CUA CUT FAC FAR GAM HGM INN LAA MER MGH MON MPA NEZ PED SAC SAG SFE TAH TLA UAX UIZ VIF XAL".split())


@dataclass(frozen=True)
class Table:
    label: str
    codes: tuple[str, ...]
    # Integer tenths preserve exact differences. Absent rows differ from empty cells.
    rows: dict[tuple[date, int], tuple[int | None, ...]]


def whole(x):
    return type(x) in (float, int) and math.isfinite(x) and int(x) == x


def tenths(x):
    if type(x) not in (float, int) or not whole(x * 10):
        raise ValueError("Expected numeric TMP at tenth-degree resolution")
    return None if x == -99 else int(x * 10)


def parse(records, codes, label):
    rows = {}
    for serial, hour, *values in records:
        if not whole(serial) or not 45292 <= serial <= 45657:
            raise ValueError("Expected a 2024 Excel day")
        if not whole(hour) or not 1 <= hour <= 24:
            raise ValueError("Expected HORA 1 through 24")
        key = (date(2024, 1, 1) + timedelta(days=int(serial) - 45292), int(hour))
        if key in rows or len(values) != len(codes):
            raise ValueError("Duplicate slot or wrong station count")
        rows[key] = tuple(map(tenths, values))
    return Table(label, codes, rows)


def load(path=ARCHIVE):
    with path.open("rb") as stream:
        data = stream.read(1681299)
    if hashlib.sha256(data).hexdigest() != ZIP_SHA:
        raise ValueError("Expected the pinned 24REDMET.zip")
    with ZipFile(BytesIO(data)) as archive:
        raw = archive.read("2024TMP.xls")
    if hashlib.sha256(raw).hexdigest() != XLS_SHA:
        raise ValueError("Unexpected temperature workbook")

    import xlrd
    book = xlrd.open_workbook(file_contents=raw)
    if book.datemode != 0 or book.sheet_names() != ["tmp"]:
        raise ValueError("Unexpected date convention or sheets")
    sheet = book.sheet_by_index(0)
    if sheet.row_values(0) != ["FECHA", "HORA", *CODES] or sheet.nrows != 8777:
        raise ValueError("Unexpected station schema or record count")
    return parse((sheet.row_values(i) for i in range(1, sheet.nrows)), CODES, URL)
