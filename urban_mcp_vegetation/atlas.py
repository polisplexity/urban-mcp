"""Two projections of one auditable zone legend on verified WorldCover inputs."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import geopandas as gpd
from pyproj import Transformer
import rasterio
from rasterio.features import geometry_window
import shapely
from shapely.geometry import Point

from . import data, districts, engine

PALETTE = ("#f5d49b", "#c2dbae", "#72ba99", "#27877e", "#104e56", "#c8cbd2")
LABELS = ("0 to <20%", "20 to <40%", "40 to <60%", "60 to <80%", "80 to 100%", "No valid land")
HEIGHT_RULE = "20 display metres per percentage point. Symbolic height only."
DENOMINATOR = "Share of valid land pixels in each zone. Water and NoData excluded."
METRICS = {"vegetation": "Vegetation including cropland", "tree": "Tree class"}
KML = "http://www.opengis.net/kml/2.2"


def symbol(zone_id, name, count, land):
    if type(count) is not int or type(land) is not int or not 0 <= count <= land:
        raise ValueError("Invalid numerator or denominator")
    band = min(4, 5 * count // land) if land else 5
    return {"zone_id": zone_id, "name": name, "pixels": count, "valid_land_pixels": land,
            "percent": round(100 * count / land, 6) if land else None,
            "band": band, "color": PALETTE[band],
            "display_m": round(2000 * count / land, 6) if land else None}


def inputs(city, metric):
    if metric not in METRICS:
        raise ValueError("Choose vegetation or tree")
    folder, quality, manifest = engine.prepared(city)
    if not {"zones_metric.gpkg", "landcover.tif", "zone_ids.tif"}.issubset(quality["files"]):
        raise ValueError("Incomplete prepared atlas inputs")
    zones = gpd.read_file(folder / "zones_metric.gpkg").sort_values("zone_index")
    crs = data.city_config(city)["analysis_crs"]
    if (zones.crs is None or zones.crs.to_string() != crs or not zones.geometry.is_valid.all()
            or zones.geometry.is_empty.any() or zones.zone_index.tolist() != list(range(1, len(zones)+1))):
        raise ValueError("Invalid zone geometry, CRS or index")
    source = districts.binding(city, manifest, quality, zones)
    spec = data.recipe()
    codes = spec["vegetation_classes"] if metric == "vegetation" else [10]
    cover = spec["landcover"]
    credit = source["credits"][0]
    return folder, zones, {
        "city": city, "metric": metric, "codes": codes, "analysis_crs": crs,
        "title": f"{city.title()}  /  {METRICS[metric]}  /  2021",
        "denominator": DENOMINATOR, "height_rule": HEIGHT_RULE,
        "source": source, "landcover": cover,
        "credits": [cover["attribution"], "WorldCover v200 · CC BY 4.0 · Reprojected and aggregated by zone",
                    credit["attribution"] + " · " + credit["license"]],
        "limits": "Historical classification. No present canopy, tree height, access or heat inference.",
    }


def at_point(city, longitude, latitude, metric="vegetation"):
    if (any(type(x) not in (int, float) for x in (longitude, latitude))
            or not -180 <= longitude <= 180 or not -90 <= latitude <= 90):
        raise ValueError("Use finite WGS84 coordinates, longitude first")
    folder, zones, meta = inputs(city, metric)
    xy = Transformer.from_crs(4326, zones.crs, always_xy=True).transform(longitude, latitude, errcheck=True)
    point = Point(*xy)
    hits = zones.loc[zones.geometry.covers(point)]
    records = []
    with rasterio.open(folder/"landcover.tif") as cover, rasterio.open(folder/"zone_ids.tif") as ids:
        for zone in hits.itertuples():
            window = geometry_window(cover, [zone.geometry])
            selected = cover.read(1, window=window)[ids.read(1, window=window) == zone.zone_index]
            counts = Counter(map(int, selected))
            metrics = engine.counts_to_metrics(counts, meta["codes"])
            records.append(symbol(zone.zone_id, zone.name, metrics["vegetation_pixels"], metrics["valid_land_pixels"]))
    return {**meta, "longitude": longitude, "latitude": latitude, "matches": records,
            "legend": dict(zip(PALETTE, LABELS, strict=True)),
            "interpretation": "Whole zones covering this point, including shared edges. An empty list means outside."}


def tag(parent, element, content=None, **attrs):
    node = ET.SubElement(parent, element, attrs)
    if content is not None:
        node.text = str(content)
    return node


def render_svg(zones, records, meta):
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox="0 0 1200 930",
                      width="1200", height="930", role="img")
    tag(root, "title", meta["title"])
    tag(root, "desc", DENOMINATOR + " " + meta["limits"])
    tag(root, "rect", width="1200", height="930", fill="#f7f6ef")

    def label(x, y, text, size=17, weight="400"):
        tag(root, "text", text, x=str(x), y=str(y), fill="#163d39",
            **{"font-family": "Arial, sans-serif", "font-size": str(size), "font-weight": weight})

    label(42, 48, "URBAN MCP     /     WORLDCOVER     /     " + meta["analysis_crs"], 15, "700")
    label(40, 98, meta["title"], 36, "700")
    label(42, 132, DENOMINATOR + " Grid north up.", 18)
    x0, y0, x1, y1 = zones.total_bounds
    scale = min(718/(x1-x0), 610/(y1-y0))
    ox, oy = 401 - (x1+x0)*scale/2, 467 + (y0+y1)*scale/2
    for zone in zones.itertuples():
        row = records[zone.zone_id]
        paths = []
        for poly in shapely.get_parts(zone.geometry):
            for ring in (poly.exterior, *poly.interiors):
                xy = " ".join(f"{ox+x*scale:.5f},{oy-y*scale:.5f}" for x, y in ring.coords)
                paths.append("M" + xy + "Z")
        path = tag(root, "path", d=" ".join(paths), fill=row["color"], stroke="#ffffff",
                   **{"stroke-width": "0.7", "fill-rule": "evenodd", "data-zone": zone.zone_id,
                      "data-count": str(row["pixels"]), "data-land": str(row["valid_land_pixels"])})
        tag(path, "title", caption(row))
    label(802, 195, "Share of valid land", 23, "700")
    label(1090, 195, "Zones", 16, "700")
    for i, key in enumerate(meta["legend"]):
        y = 220 + i*43
        tag(root, "rect", x="802", y=str(y), width="37", height="28", rx="3", fill=key["color"])
        label(854, y+21, key["label"], 18)
        label(1093, y+21, str(key["zones"]), 18, "700")
    label(802, 528, "Five lowest shares", 23, "700")
    for i, row in enumerate(lowest(records)):
        label(802, 567+i*34, row["name"], 16)
        label(1090, 567+i*34, f'{row["percent"]:.2f}%', 16, "700")
    tag(root, "rect", x="802", y="754", width=f"{scale*5000:.5f}", height="5", fill="#163d39")
    label(802, 747, "5 km", 15)
    label(42, 815, meta["limits"], 17, "700")
    for i, credit in enumerate(meta["credits"]):
        label(42, 846+i*22, credit, 15)
    label(42, 913, "https://creativecommons.org/licenses/by/4.0/   ·   Boundary capture " +
          meta["source"]["captured_at"][:10], 14)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def lowest(records):
    return sorted((r for r in records.values() if r["valid_land_pixels"]),
                  key=lambda r: (r["pixels"]/r["valid_land_pixels"], r["zone_id"]))[:5]


def caption(row):
    value = f'{row["percent"]:.4f}%' if row["percent"] is not None else "No valid land"
    return f'{row["name"]} ({row["zone_id"]}) · {value} · {row["pixels"]}/{row["valid_land_pixels"]} pixels'


def render_kml(zones, records, meta):
    # Keep OGR's WGS84 polygon and ring encoding. Replace its default unfilled style.
    geo = zones[["zone_id", "geometry"]].to_crs(4326)
    geo.geometry = shapely.orient_polygons(geo.geometry)
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"zones.kml"
        geo.to_file(path, driver="KML", index=False)
        layer = ET.parse(path)
    for element in layer.iter():
        element.tag = element.tag.removeprefix("{" + KML + "}")
    root = ET.Element("kml", xmlns=KML)
    doc = tag(root, "Document")
    tag(doc, "name", meta["title"] + " · Symbolic heights")
    tag(doc, "description", "\n".join([DENOMINATOR, HEIGHT_RULE, meta["limits"], *meta["credits"],
        "https://creativecommons.org/licenses/by/4.0/", "Boundary capture " + meta["source"]["captured_at"][:10],
        *(f'{e["color"]}  {e["label"]}  ({e["zones"]} zones)' for e in meta["legend"])]))
    for i, color in enumerate(PALETTE):
        style = tag(doc, "Style", id=f"band{i}")
        tag(tag(style, "LineStyle"), "color", "fffcfcfc")
        tag(tag(style, "PolyStyle"), "color", "ff" + color[5:7] + color[3:5] + color[1:3])
    found = set()
    for feature in layer.iter("Placemark"):
        key = feature.findtext("name")
        if key in found or key not in records:
            raise ValueError("Unexpected OGR district identity")
        found.add(key)
        row = records[key]
        mark = tag(doc, "Placemark")
        tag(mark, "name", caption(row))
        tag(mark, "description", HEIGHT_RULE + " " + DENOMINATOR)
        tag(mark, "styleUrl", f'#band{row["band"]}')
        extra = tag(mark, "ExtendedData")
        for field in ("zone_id", "pixels", "valid_land_pixels", "percent", "display_m"):
            tag(tag(extra, "Data", name=field), "value", row[field])
        multi = tag(mark, "MultiGeometry")
        for poly in feature.iter("Polygon"):
            poly.insert(0, ET.Element("extrude"))
            poly[0].text = "1" if row["display_m"] else "0"
            poly.insert(1, ET.Element("altitudeMode"))
            poly[1].text = "relativeToGround"
            for coords in poly.iter("coordinates"):
                coords.text = " ".join(f'{xy},{row["display_m"] or 0}' for xy in coords.text.split())
            multi.append(poly)
        if not len(multi):
            raise ValueError("Missing OGR polygon")
    if found != set(records):
        raise ValueError("Incomplete OGR conversion")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def export(city, run_id, metric="vegetation"):
    engine.token(run_id)
    _, zones, meta = inputs(city, metric)
    summary = engine.analyze(city, run_id)
    if summary["input_manifest_sha256"] != meta["source"]["manifest_sha256"]:
        raise ValueError("Source identity changed")
    folder = data.root()/"results"/city/run_id
    field = "vegetation_pixels" if metric == "vegetation" else "tree_class_pixels"
    records = {r["zone_id"]: symbol(r["zone_id"], r["name"], r[field], r["valid_land_pixels"])
               for r in summary["zones"]}
    totals = Counter(r["band"] for r in records.values())
    meta["legend"] = [{"label": label, "color": PALETTE[i], "zones": totals[i]} for i, label in enumerate(LABELS)]
    files = {}
    for name, render in (("atlas.svg", render_svg), ("atlas.kml", render_kml)):
        path = folder/name
        with path.open("xb") as stream:
            stream.write(render(zones, records, meta))
        files[name] = {"sha256": data.sha(path), "bytes": path.stat().st_size}
    receipt = {**meta, "zones": len(records), "lowest": lowest(records), "files": files,
               "renderer_sha256": data.sha(Path(__file__))}
    data.dump(folder/"atlas.json", receipt)
    return {**receipt, "run_id": run_id, "directory": str(folder)}
