"""Integer centimetres in a single projected frame and a single height datum."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

DIGEST = "b28fa947a475882d80529b74c990bd9365d9053b5352861030a043d40dfd0521"
FILE = Path(__file__).resolve().parents[1] / "cases/lidar-heights/points.csv"
SWISS = dict(source="swissSURFACE3D 2018 · © swisstopo", horizontal="LV95 EPSG:2056",
             vertical="LN02 EPSG:5728", origin_m=[2683520, 1247760, 0])
LIMIT = "Signed building return minus nearest ground. No terrain fit or surveyed building height."


@lru_cache(maxsize=1)
def reference():
    data = FILE.read_bytes().replace(b"\r\n", b"\n")
    if sha256(data).hexdigest() != DIGEST:
        raise ValueError("Check Swiss data integrity")
    return tuple(tuple(map(int, row.split(b","))) for row in data.splitlines()[1:])


def measure(points, radius_m):
    if type(radius_m) is not int or not 1 <= radius_m <= 5:
        raise ValueError("Choose an integer radius in metres from 1 to 5")
    scale = 100 * radius_m
    buckets = defaultdict(list)
    targets = []
    for x, y, z, label in points:
        if label == 2:
            buckets[x // scale, y // scale].append((x, y, z))
        elif label == 6:
            targets.append((x, y, z))
        else:
            raise ValueError("Supply only class 2 or 6")
    results = []
    for x, y, z in targets:
        nearest = scale ** 2 + 1
        delta = None
        state = "outside"
        for i in range(x // scale - 1, x // scale + 2):
            for j in range(y // scale - 1, y // scale + 2):
                for a, b, c in buckets.get((i, j), ()):
                    distance = (x - a) ** 2 + (y - b) ** 2
                    if distance < nearest:
                        nearest, delta, state = distance, z - c, "matched"
                    elif distance == nearest and state != "outside":
                        delta, state = None, "tied"
        results.append((x, y, z, delta, state))
    return tuple(results)


@lru_cache(maxsize=5)
def sample(radius_m):
    return measure(reference(), radius_m)


def stats(rows):
    valid = sorted(r[3] for r in rows if r[3] is not None)
    n = len(valid)
    return dict(building_points=len(rows), matched=n,
                outside=sum(r[4] == "outside" for r in rows), tied=sum(r[4] == "tied" for r in rows),
                negative=sum(h < 0 for h in valid), min_cm=valid[0] if n else None,
                p95_cm=valid[(95 * n - 1) // 100] if n else None, max_cm=valid[-1] if n else None)


def summary(radius_m):
    rows = sample(radius_m)
    return dict(**SWISS, radius_m=radius_m, ground_with_buffer=len(reference()) - len(rows),
                **stats(rows), limit=LIMIT)


def grid(radius_m):
    cells = defaultdict(list)
    for row in sample(radius_m):
        cells[row[0] // 500, row[1] // 500].append(row)
    return dict(**SWISS, radius_m=radius_m, cell_m=5, limit=LIMIT, cells=[
        dict(east_m=x * 5, north_m=y * 5, **stats(cells[x, y]))
        for y in range(4) for x in range(4)])


def strip(north_m, radius_m, offset):
    if type(north_m) is not int or not 0 <= north_m < 20:
        raise ValueError("Choose a north offset from 0 to 19")
    rows = sorted((r for r in sample(radius_m) if r[1] // 100 == north_m), key=lambda r: r[:3])
    if type(offset) is not int or not 0 <= offset <= len(rows):
        raise ValueError("Invalid page offset")
    return dict(**SWISS, radius_m=radius_m, north_m=north_m, limit=LIMIT, **stats(rows),
                columns=["east_cm", "north_cm", "ln02_cm", "height_cm", "status"],
                points=[list(row) for row in rows[offset:offset + 100]],
                next_offset=offset + 100 if offset + 100 < len(rows) else None)


def supplied(points, radius_m):
    if not 1 <= len(points) <= 500:
        raise ValueError("Provide 1 to 500 classified returns")
    for row in points:
        if len(row) != 4 or any(type(v) is not int or abs(v) > 10**9 for v in row):
            raise ValueError("Provide four bounded integers per point")
    rows = measure(points, radius_m)
    return dict(source="Caller-supplied, frame and classification unverified", radius_m=radius_m,
                ground_points=len(points) - len(rows), **stats(rows), limit=LIMIT)
