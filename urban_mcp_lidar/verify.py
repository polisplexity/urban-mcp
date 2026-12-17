"""Compare the original PDAL pipeline output with every supported Swiss match."""
import csv
import sys

from .heights import reference, sample


def compare(stream):
    reader = csv.reader(stream)
    if next(reader) != ["X", "Y", "Z", "Classification", "HeightAboveGround"]:
        raise ValueError("Unexpected PDAL columns")
    ground = []
    targets = {}
    for row in reader:
        x, y, z, label, h = map(int, row)
        if label == 2 and h == 0:
            ground.append((x, y, z, label))
        elif label == 6 and (x, y, z) not in targets:
            targets[x, y, z] = h
        else:
            raise ValueError("Review PDAL point or classification")
    if sorted(ground) != sorted(r for r in reference() if r[3] == 2):
        raise ValueError("Unexpected ground sample")
    for radius in range(1, 6):
        rows = sample(radius)
        if set(targets) != {r[:3] for r in rows}:
            raise ValueError("Unexpected building sample")
        heights = [h for x, y, z, h, _ in rows if h is not None and h == targets[x, y, z]]
        if len(heights) != sum(r[3] is not None for r in rows):
            raise ValueError("PDAL height mismatch")
        print(f"{radius} m: {len(heights)} matches verified against PDAL · © swisstopo")


if __name__ == "__main__":
    compare(sys.stdin)
