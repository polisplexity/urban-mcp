"""Use cjio to select an intact 3DBAG solid and convert to Wavefront OBJ."""
from collections import defaultdict
from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
import json
from math import hypot
from pathlib import Path

from .mesh import check, cross
from .prepare import IDS

CREDIT = "© 3DBAG by tudelft3d and 3DGI"
DIGEST = "a5ec25926f2dfd44e2b5ac7173e15da66df8a089379e105eaec2d38908f844ed"
FILE = Path(__file__).resolve().parents[1] / "cases/city-models/delft.city.jsonl"
LODS = ("1.2", "1.3", "2.2")
KEYS = {key[-4:]: key for key in IDS}


@lru_cache(maxsize=1)
def reference():
    raw = FILE.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Check Delft sample integrity")
    header, *items = map(json.loads, raw.splitlines())
    return header, {f["id"]: f for f in items}


def select(building, lod):
    if building not in KEYS:
        raise ValueError("Choose 2194, 4163 or 4167 in Delft")
    if lod not in LODS:
        raise ValueError("Choose LoD 1.2, 1.3 or 2.2")
    header, items = reference()
    item = items[KEYS[building]]
    part, = item["CityObjects"][item["id"]]["children"]
    geo, = (g for g in item["CityObjects"][part]["geometry"] if g["lod"] == lod)
    return header, item, part, geo


def source(item, part, lod):
    return dict(building_id=item["id"], part_id=part, credit=CREDIT, lod=lod,
                license="https://creativecommons.org/licenses/by/4.0/",
                crs="EPSG:7415 · RD New + NAP height · m", point_cloud="AHN5 2023")


def surfaces(building, lod):
    _, item, part, geo = select(building, lod)
    shell, = geo["boundaries"]
    codes, = geo["semantics"]["values"]
    totals = defaultdict(list)
    for (ring,), code in zip(shell, codes, strict=True):
        kind = geo["semantics"]["surfaces"][code]["type"]
        points = [item["vertices"][i] for i in ring]
        # Vector area of a simple ring. Translation cancels, scale is 1 mm.
        normals = [cross(a, b) for a, b in zip(points, points[1:] + points[:1])]
        totals[kind].append(hypot(*(sum(axis) for axis in zip(*normals))) / 2e6)
    return dict(**source(item, part, lod),
                groups={k: dict(polygons=len(v), area_m2=round(sum(v), 4)) for k, v in totals.items()},
                method="CityJSON ring vector area. Includes all walls, without exposure classification.")


def parse_obj(obj, part):
    vertices, faces, names = [], [], []
    for line in obj.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        tag, *values = line.split()
        if tag == "o":
            names.extend(values)
        elif tag == "v":
            vertices.append([round(float(n) * 1000) for n in values])
        elif tag == "f":
            faces.append([int(n) - 1 for n in values])
        else:
            raise ValueError("Review new OBJ records")
    if names != [part]:
        raise ValueError("Unexpected OBJ part")
    return vertices, faces


@lru_cache(maxsize=9)
def conversion(building, lod):
    from cjio import cityjson

    header, item, part, _ = select(building, lod)
    model = cityjson.CityJSON(j=deepcopy(header))
    model.add_cityjsonfeature(deepcopy(item))
    model.filter_lod(lod)
    obj = model.export2obj(sloppy=True).getvalue()
    vertices, faces = parse_obj(obj, part)
    audit = check(vertices, faces)
    original = item["CityObjects"][item["id"]]["attributes"]["b3_volume_lod" + lod.replace(".", "")]
    if audit["unused"]:
        raise ValueError("Review unused vertices")
    accepted = audit["passes_screen"]
    banner = (f"# {CREDIT} · https://3dbag.nl/ · https://creativecommons.org/licenses/by/4.0/\n"
              f"# Converted with cjio 0.10.1 · EPSG:7415 metres · LoD {lod} · {item['id']}\n")
    heights = [v[2] for v in vertices]
    return dict(**source(item, part, lod), mesh=audit, obj=banner + obj if accepted else None,
                z_span_m=(max(heights) - min(heights)) / 1000,
                provider_m3=round(original, 6),
                difference_m3=round(audit["volume_m3"] - original, 6) if accepted else None,
                loss="OBJ drops CityJSON semantics, attributes and hierarchy. Keep the source and CRS.")


def export(building, lod):
    result = conversion(building, lod)
    if result["obj"] is None:
        raise ValueError("Conversion blocked by geometry checks. Inspect city_model_compare")
    return result


def compare(building):
    rows = []
    for lod in LODS:
        record = conversion(building, lod)
        rows.append({k: v for k, v in record.items() if k != "obj"})
    simple, detailed = rows[0]["mesh"]["volume_m3"], rows[-1]["mesh"]["volume_m3"]
    delta = None if simple is None or detailed is None else round(detailed - simple, 6)
    return dict(levels=rows, detailed_minus_simple_m3=delta,
        limit="Different representations of the same building. No time trend or usable floor area.")
