"""Recreate the small Swiss sample from the exact provider ZIP, offline."""
import hashlib
from pathlib import Path
import sys
import zipfile

import laspy


def extract(archive):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != (
            "70058da637d95e9a2212ed61a8da5eb82e75b7396990c5287c4a514e26869e68"):
        raise ValueError("Unexpected swissSURFACE3D ZIP")
    yield "X,Y,Z,Classification\n"
    with zipfile.ZipFile(archive) as z, z.open("2683_1247.las") as stream, laspy.open(stream) as src:
        head = src.header
        if list(head.scales) != [0.01] * 3 or list(head.offsets) != [2683000, 1247000, 0]:
            raise ValueError("Review LAS units and offsets")
        for p in src.chunk_iterator(500000):
            x, y = p.X - 52000, p.Y - 76000
            ground = (p.classification == 2) & (x >= -500) & (x < 2500) & (y >= -500) & (y < 2500)
            building = (p.classification == 6) & (x >= 0) & (x < 2000) & (y >= 0) & (y < 2000)
            keep = (ground | building) & (p.withheld == 0)
            for row in zip(x[keep], y[keep], p.Z[keep], p.classification[keep]):
                yield ",".join(map(str, row)) + "\n"


if __name__ == "__main__":
    sys.stdout.buffer.write("".join(extract(Path(sys.argv[1]))).encode("ascii"))
