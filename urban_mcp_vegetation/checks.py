"""Native per-zone oracle and every exposed operation through a real stdio MCP."""
from __future__ import annotations

import csv
import json
import math
import os
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote
from uuid import uuid4

import geopandas as gpd
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import numpy as np
from pydantic import AnyUrl
import rasterio
import shapely
from rasterio.features import geometry_mask, geometry_window
from rasterio.windows import Window, bounds as window_bounds

from . import atlas, data, engine, patches
from .interface import public_summary
from . import interface


def payload(result):
    value = result.structuredContent
    if value is None:
        value = json.loads(next(c.text for c in result.content if hasattr(c, "text")))
    return value["result"] if isinstance(value, dict) and set(value) == {"result"} else value


def semantic(summary):
    return {k: v for k, v in summary.items() if k != "run_id"}


def reference_sizes(mask, corners):
    """Visit pixel neighbours directly, without GDAL polygonization or the zone ID raster."""
    remaining = set(zip(*np.nonzero(mask)))
    steps = [(0, 1), (1, 0), (0, -1), (-1, 0)]
    if corners:
        steps.extend([(1, 1), (-1, -1), (1, -1), (-1, 1)])
    sizes = []
    while remaining:
        stack = [remaining.pop()]
        count = 0
        while stack:
            y, x = stack.pop()
            count += 1
            for dy, dx in steps:
                point = y + dy, x + dx
                if point in remaining:
                    remaining.remove(point)
                    stack.append(point)
        sizes.append(count)
    return sorted(sizes, reverse=True)


async def check_windows(city, invoke, check, out, work, metric, zones):
    """Compare every page to source polygons and the original metric clip."""
    import hashlib
    from shapely.geometry import box, shape

    cfg = data.city_config(city)
    crs = cfg["analysis_crs"]
    raw = data.root() / "inputs" / city / "raw"
    if city == "amsterdam":
        original = gpd.read_file(raw / "wijken.geojson").set_index("wijkcode").to_crs(4326)
    else:
        records = json.loads((raw / "districts-0001.json").read_bytes())["results"]
        original = gpd.GeoDataFrame(geometry=[shape(r["boundary"]) for r in records],
                                    index=[str(r["origin_id"]) for r in records], crs=4326)
    native = original.to_crs(crs).geometry.sort_index()
    zone_meta = zones.set_index("zone_id")
    extents = {
        "helsinki": {
            "center": [383700, 6670600, 387700, 6673600], "edge": [373000, 6669000, 383000, 6679000],
            "full": [375000, 6644000, 404000, 6687000], "outside": [372000, 6669000, 373000, 6670000],
        },
        "amsterdam": {
            "center": [119800, 485500, 123800, 488500], "edge": [127000, 485000, 137000, 495000],
            "full": [109000, 476000, 137000, 495000], "outside": [105000, 479000, 106000, 480000],
        },
    }[city]
    evidence, all_rows, comparison = {}, {}, {}
    for label, bounds in extents.items():
        window = box(*bounds)
        remaining = native.difference(window).area
        areas = native.area - remaining
        expected = areas[areas > 0.001]
        args = {"city": city, "crs": crs, "bounds": bounds, "limit": 4 if label == "center" else 25}
        rows = []
        offsets = list(range(0, len(expected), args["limit"])) or [0]
        for index, offset in enumerate(offsets):
            page = await invoke("query_district_window", {**args, "offset": offset})
            if index == 0:
                first = page
            check("district page / " + label + " / " + str(offset), (
                page["offset"] == offset and page["matched"] == len(expected)
                and page["next_offset"] == (offsets[index+1] if index+1 < len(offsets) else None)
                and page["source"] == first["source"] and page["bounds"] == bounds
                and page["crs"] == crs and page["city"] == city
                and len(page["results"]) == min(args["limit"], len(expected)-offset)
            ))
            rows.extend(page["results"])
        ids = [r["zone_id"] for r in rows]
        check("ordered district IDs from original source / " + label, ids == list(expected.index))
        check("district areas and metadata / " + label, all(
            abs(r["area_in_window_m2"] - expected[k]) < 0.01
            and abs(r["share_of_district"] - expected[k] / native[k].area) < 1e-7
            and r["whole_district"] == (remaining[k] == 0)
            and r["name"] == zone_meta.loc[k, "name"]
            and r["whole_district_population"] == (
                None if math.isnan(zone_meta.loc[k, "population"]) else int(zone_meta.loc[k, "population"]))
            for k, r in zip(ids, rows, strict=True)))
        covered = native.union_all().intersection(window).area
        check("district union and uncovered area / " + label, (
            abs(first["covered_m2"] - covered) < 0.01
            and abs(first["outside_districts_m2"] + covered - window.area) < 0.01
        ))
        if label == "center":
            path = work / "center-districts.gpkg"
            await invoke("vector_clip", {"uri": str(metric), "output": str(path), "bounds": bounds})
            clipped = gpd.read_file(path).set_index("zone_id")
            # The existing reprojection test starts from a second GeoJSON export.
            # Isolate its coordinate drift from the clipping operation itself.
            projected = gpd.read_file(metric).set_index("zone_id")
            same_input = projected.loc[ids].intersection(window).area
            check("original clip agrees with native clipping of its reprojected input",
                  sorted(clipped.index) == ids and np.allclose(clipped.area.sort_index(), same_input,
                                                               rtol=0, atol=0.01))
            direct = work / "prepared-center.gpkg"
            await invoke("vector_clip", {"uri": str(engine.paths(city) / "zones_metric.gpkg"),
                                         "output": str(direct), "bounds": bounds})
            prepared_clip = gpd.read_file(direct).set_index("zone_id")
            check("original clip of the prepared layer agrees with the source calculation",
                  sorted(prepared_clip.index) == ids and np.allclose(prepared_clip.area.sort_index(), expected,
                                                                     rtol=0, atol=0.01))
            diff = (clipped.area - prepared_clip.area).abs()
            comparison = {"extra_round_trip_max_abs_change_m2": round(float(diff.max()), 6),
                          "changed_over_0_01_m2": int((diff > 0.01).sum())}
        all_rows[label] = rows
        evidence[label] = {
            "arguments": args, "offsets": offsets, "matched": len(rows),
            "whole_districts": sum(r["whole_district"] for r in rows),
            "covered_m2": first["covered_m2"], "outside_districts_m2": first["outside_districts_m2"],
            "rows_sha256": hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "largest": max(rows, key=lambda r: r["area_in_window_m2"], default=None),
        }
    for bad, message in [({"crs": "EPSG:4326"}, "Use EPSG:"), ({"limit": 26}, "limit"),
                         ({"bounds": [0, 3, 1, 1]}, "width"), ({"offset": -1}, "offset"),
                         ({"bounds": [0, 0, True, 1]}, "not of type 'number'")]:
        await invoke("query_district_window", {**args, **bad}, error=message)
    data.dump(out / "district-windows.json", {"source": first["source"], "windows": evidence,
                                               "center_clip_comparison": comparison})
    data.dump(out / "district-window-rows.json", all_rows)


async def check_radius(city, invoke, check, justify, folder, work, out):
    """Compare the window histogram with GDAL extraction and GEOS cell distances."""
    import hashlib
    import shapely

    sites = {
        "helsinki": [(24.94, 60.17), (24.922, 60.22), (24.85, 60.207)],
        "amsterdam": [(4.90, 52.37), (4.86, 52.38), (4.83, 52.33)],
    }[city]
    spec = data.recipe()
    crs = data.city_config(city)["analysis_crs"]
    reports = []
    with rasterio.open(folder / "landcover.tif") as grid, rasterio.open(folder / "zone_ids.tif") as zones:
        for i, (lon, lat) in enumerate(sites):
            args = {"city": city, "longitude": lon, "latitude": lat}
            origin = gpd.GeoSeries([shapely.Point(lon, lat)], crs=4326).to_crs(crs)[0]
            for distance in (100, 250, 500):
                result = await invoke("landcover_radius", args if distance == 500 else {**args, "radius_m": distance})
                reports.append(result)
                left, bottom, right, top = result["window_bounds_m"]
                check("radius / enclosing grid window and CRS", (
                    result["crs"] == crs and result["radius_m"] == distance
                    and result["input_manifest_sha256"] == data.sha(data.root() / "inputs" / city / "manifest.json")
                    and all(0 <= delta < 10 for delta in (
                        origin.x-distance-left, origin.y-distance-bottom,
                        right-origin.x-distance, top-origin.y-distance))
                ))
                window = grid.window(left, bottom, right, top).round_offsets().round_lengths()
                pixels = grid.read(1, window=window)
                labels = zones.read(1, window=window)
                if distance == 500:
                    query = {"geometry": [left, bottom, right, top],
                             "purpose": "Extract the 10 m WorldCover cells enclosing the 500 m study circle"}
                    await justify("raster_query", "spatial_query", "justify_query_extent", query, "Integer pixel window")
                    tile = work / f"circle-{i}.tif"
                    await invoke("raster_query", {"uri": str(folder / "landcover.tif"), "output": str(tile), **query})
                    with rasterio.open(tile) as extracted:
                        check("radius / original GDAL MCP grid matches native pixels", (
                            extracted.transform == grid.window_transform(window)
                            and extracted.crs == grid.crs and np.array_equal(extracted.read(1), pixels)))
                        pixels = extracted.read(1)
                rr, cc = np.indices(pixels.shape)
                x, y = rasterio.transform.xy(grid.window_transform(window), rr.ravel(), cc.ravel())
                x, y = np.asarray(x), np.asarray(y)
                centres = shapely.points(x, y)
                squares = shapely.box(x-5, y-5, x+5, y+5)
                for rule, selected in (
                    ("centre", shapely.distance(origin, centres) <= distance),
                    ("positive_overlap", shapely.distance(origin, squares) < distance),
                ):
                    row = result[rule]
                    inside = selected & (labels.ravel() != 0)
                    values = pixels.ravel()[inside]
                    counts = {str(code): int(np.count_nonzero(values == int(code)))
                              for code in [0, *spec["classes"]]}
                    trees = counts["10"]
                    valid = len(values) - counts["0"]
                    land = valid - counts["80"]
                    green = sum(counts[str(k)] for k in spec["vegetation_classes"])
                    check(f"radius / site {i} / {distance} / {rule}", (
                        row["class_counts"] == counts and row["tree_class_pixels"] == trees
                        and row["tree_class_grid_m2"] == trees * 100 and row["vegetation_pixels"] == green
                        and row["selected_grid_cells"] == int(selected.sum())
                        and row["outside_district_cells"] == int(selected.sum()) - len(values)
                        and row["total_pixels"] == len(values) and row["valid_land_pixels"] == land
                        and row["valid_pixels"] == valid and row["water_pixels"] == counts["80"]
                        and row["nodata_pixels"] == counts["0"]
                        and row["tree_class_share_of_valid_land"] == (trees / land if land else None)
                        and row["vegetation_share_of_valid_land"] == (green / land if land else None)
                        and row["vegetation_share_of_valid_all"] == (green / valid if valid else None)
                    ))
    for bad, message in [({"radius_m": 9}, "radius_m"), ({"radius_m": 3001}, "radius_m"),
                         ({"radius_m": True}, "not of type 'integer'"), ({"latitude": 91}, "WGS84"),
                         ({"longitude": lat, "latitude": lon}, "Full circle")]:
        await invoke("landcover_radius", {**args, **bad}, error=message)
    data.dump(out / "radius-results.json", reports)
    data.dump(out / "radius.json", {
        "city": city, "crs": crs, "attribution": spec["landcover"]["attribution"],
        "district_credits": data.city_config(city)["licenses"],
        "input_manifest_sha256": reports[0]["input_manifest_sha256"],
        "year": spec["landcover"]["year"], "version": spec["landcover"]["version"],
        "resolution_m": spec["resolution_m"], "resampling": spec["resampling"],
        "reports_sha256": hashlib.sha256(json.dumps(reports, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "examples": [{
            "longitude": r["longitude"], "latitude": r["latitude"], "radius_m": r["radius_m"],
            **{rule: {k: r[rule][k] for k in ("selected_grid_cells", "outside_district_cells", "water_pixels",
                                              "nodata_pixels", "valid_land_pixels", "tree_class_pixels")}
               for rule in ("centre", "positive_overlap")},
        } for r in reports],
    })


def verify_maps(folder, meta, zones, indexed, original):
    """Decode both files and check each symbol against independently verified class counts."""
    svg = ET.parse(folder/"atlas.svg")
    kml = ET.parse(folder/"atlas.kml")
    ns = "{http://www.opengis.net/kml/2.2}"
    paths = list(svg.iter("{http://www.w3.org/2000/svg}path"))
    marks = list(kml.iter(ns+"Placemark"))
    restored = gpd.read_file(folder/"atlas.kml")
    raw = gpd.read_file(original)
    styles = {style.attrib["id"]: style.findtext(ns+"PolyStyle/"+ns+"color")
              for style in kml.iter(ns+"Style")}
    if not all(len(v) == len(zones) for v in (paths, marks, raw, restored)):
        raise ValueError("Zone count changed during export")
    for doc in (svg, kml):
        visible = " ".join(doc.getroot().itertext())
        if any(text not in visible for text in [*meta["credits"], meta["denominator"]]):
            raise ValueError("Missing attribution or denominator")
    x0, y0, x1, y1 = zones.total_bounds
    scale = min(718/(x1-x0), 610/(y1-y0))
    errors = []
    counts = [0]*6
    for i, (zone, path, mark) in enumerate(zip(zones.itertuples(), paths, marks, strict=True)):
        key = zone.zone_id
        row = indexed[key]
        pixels = sum(row["class_counts"][str(code)] for code in meta["codes"])
        land = row["valid_land_pixels"]
        band = sum(pixels/land >= bound for bound in (.2, .4, .6, .8)) if land else 5
        counts[band] += 1
        color = atlas.PALETTE[band]
        fields = {item.attrib["name"]: item.findtext(ns+"value") for item in mark.iter(ns+"Data")}
        style = mark.findtext(ns+"styleUrl")[1:]
        geometry = restored.geometry.iloc[i]
        height = 2000*pixels/land if land else 0
        rings = [ring for part in shapely.get_parts(zone.geometry) for ring in (part.exterior, *part.interiors)]
        segments = [s.strip() for s in path.attrib["d"].rstrip("Z").split("Z")]
        same_shape = len(rings) == len(segments)
        for ring, segment in zip(rings, segments):
            coords = np.array([list(map(float, pair.split(","))) for pair in segment.removeprefix("M").split()])
            projected = (coords - [401, 467]) / [scale, -scale] + [(x0+x1)/2, (y0+y1)/2]
            same_shape &= np.allclose(projected, np.asarray(ring.coords), atol=.001, rtol=0)
        if not (same_shape and path.attrib["fill-rule"] == "evenodd"
                and path.attrib["data-zone"] == key == fields["zone_id"]
                and int(fields["pixels"]) == pixels == int(path.attrib["data-count"])
                and int(fields["valid_land_pixels"]) == land == int(path.attrib["data-land"])
                and path.attrib["fill"] == color and style == f"band{band}"
                and styles[style] == "ff" + bytes.fromhex(color[1:])[::-1].hex()
                and all(p.findtext(ns+"altitudeMode") == "relativeToGround"
                        and p.findtext(ns+"extrude") == str(int(height > 0)) for p in mark.iter(ns+"Polygon"))
                and geometry.is_valid and geometry.has_z
                and np.allclose(shapely.get_coordinates(geometry, include_z=True)[:, 2], height, atol=1e-6, rtol=0)
                and geometry.hausdorff_distance(raw.geometry.iloc[i]) < 1e-8
                and abs(geometry.area - raw.geometry.iloc[i].area) < 1e-10):
            errors.append(key)
    return counts, errors


async def check_atlas(city, prefix, invoke, check, out, work, vector, zones, indexed):
    plain = work/"plain.kml"
    await invoke("vector_convert", {"uri": str(vector), "output": str(plain), "driver": "KML"})
    point = {"helsinki": [24.9414, 60.1719], "amsterdam": [4.8936, 52.3731]}[city]
    examples = {}
    for metric in ("vegetation", "tree"):
        native = atlas.export(city, prefix+"-local-"+metric, metric)
        request = {"city": city, "run_id": prefix+"-atlas-"+metric, "metric": metric}
        remote = await invoke("export_vegetation_atlas", request)
        folder = Path(remote["directory"])
        check("identical native and MCP atlas outputs " + metric,
              {k: v for k, v in native.items() if k not in ("directory", "run_id")} ==
              {k: v for k, v in remote.items() if k not in ("directory", "run_id")}
              and all(data.sha(folder/name) == rec["sha256"] for name, rec in remote["files"].items()))
        counts, errors = verify_maps(folder, remote, zones, indexed, plain)
        check("SVG vertices, original KML geometry, colour and height for every zone " + metric,
              not errors and counts == [r["zones"] for r in remote["legend"]], errors)
        args = {"city": city, "longitude": point[0], "latitude": point[1], "metric": metric}
        result = await invoke("vegetation_map_at_point", args)
        match, = result["matches"]
        field = "vegetation_pixels" if metric == "vegetation" else "tree_class_pixels"
        check("map point matches named zone totals " + metric,
              result == atlas.at_point(**args) and match["pixels"] == indexed[match["zone_id"]][field]
              and match["zone_id"] == {"helsinki": "101", "amsterdam": "WK0363AE"}[city])
        examples[metric] = {"legend": remote["legend"], "point": point, "match": match,
                            "codes": remote["codes"], "lowest": remote["lowest"]}
    await invoke("export_vegetation_atlas", request, error="already exists")
    await invoke("export_vegetation_atlas", {**request, "run_id": "../outside"}, error="run_id must")
    await invoke("vegetation_map_at_point", {**args, "longitude": 200}, error="WGS84")
    await invoke("vegetation_map_at_point", {**args, "metric": "canopy"}, error="Choose vegetation")
    outside = await invoke("vegetation_map_at_point", {**args, "longitude": 0, "latitude": 0})
    check("outside all zone boundaries", not outside["matches"])
    data.dump(out/"atlas.json", {"city": city, "zones": len(zones), "credits": remote["credits"],
              "manifest_sha256": remote["source"]["manifest_sha256"], "height_rule": atlas.HEIGHT_RULE,
              "denominator": atlas.DENOMINATOR, "maps": examples})


async def run(city):
    prefix = "check-" + uuid4().hex[:8]
    evidence = {"city": city, "transport": "MCP SDK real stdio subprocess", "checks": [], "tools_exercised": [], "failures": []}
    out = data.root()/"evidence"/city
    out.mkdir(parents=True, exist_ok=True)

    def check(name, condition, detail=None):
        value = bool(condition)
        evidence["checks"].append({"name": name, "passed": value, "detail": detail})
        if not value:
            evidence["failures"].append(name)
        print(json.dumps({"check": name, "passed": value}), flush=True)

    quality = engine.prepare(city)
    folder, _, manifest = engine.prepared(city)
    baseline = engine.analyze(city, prefix+"-native")
    sensitivity = engine.analyze(city, prefix+"-native-sensitivity", .4)
    comparison = engine.compare(city, baseline["run_id"], sensitivity["run_id"])
    zones = gpd.read_file(folder/"zones_metric.gpkg").sort_values("zone_index")
    indexed = {r["zone_id"]: r for r in baseline["zones"]}
    mismatches = []
    probes = {"helsinki": ["101", "301"], "amsterdam": ["WK036399", "WK0363EE", "WK0363ER"]}[city]
    reference = {}
    # Separate per-polygon windows/masks and np.unique, not the composite label/bincount implementation.
    with rasterio.open(folder/"landcover.tif") as src:
        for zone in zones.itertuples():
            window = geometry_window(src, [zone.geometry])
            pixels = src.read(1, window=window)
            inside = geometry_mask([zone.geometry], pixels.shape, src.window_transform(window), invert=True, all_touched=False)
            codes, counts = np.unique(pixels[inside], return_counts=True)
            histogram = dict(zip(map(int, codes), map(int, counts)))
            total = sum(histogram.values())
            valid = total - histogram.get(0, 0)
            land = valid - histogram.get(80, 0)
            vegetated = sum(histogram.get(code, 0) for code in data.recipe()["vegetation_classes"])
            row = indexed[zone.zone_id]
            mask = inside & np.isin(pixels, data.recipe()["vegetation_classes"])
            reference[zone.zone_id] = {
                "edge": reference_sizes(mask, False), "edge_or_corner": reference_sizes(mask, True)
            }
            share = vegetated/land if land else None
            if row["total_pixels"] != total or row["valid_land_pixels"] != land or row["vegetation_pixels"] != vegetated or row["vegetation_share_of_valid_land"] != share or any(row["class_counts"][str(code)] != histogram.get(int(code),0) for code in row["class_counts"]):
                mismatches.append(zone.zone_id)
    check("every zone/class/denominator equals independent polygon-window oracle", not mismatches and len(indexed) == len(zones) > 0, mismatches)
    check("all zones retained including unknown population or all-water", baseline["zone_count"] == manifest["zones"] and {r["zone_id"] for r in baseline["zones"]} == set(zones.zone_id))
    check("unknown population stays null and is never a negative sentinel", sorted(r["zone_id"] for r in baseline["zones"] if r["population"] is None) == manifest["population"]["unknown_population_zone_ids"] and all(r["population"] is None or r["population"] >= 0 for r in baseline["zones"]))
    check("published municipal and zone population reconciliation is explicit", sum(r["population"] for r in baseline["zones"] if r["population"] is not None) == manifest["population"]["zone_population_sum"] and baseline["population_reconciliation"]["municipal_minus_zone_population"] == manifest["population"]["municipal_population"] - manifest["population"]["zone_population_sum"])
    for summary in [baseline, sensitivity]:
        expected_ids = sorted(r["zone_id"] for r in summary["zones"] if r["vegetation_share_of_valid_land"] is not None and r["vegetation_share_of_valid_land"] < summary["threshold"])
        check("strict threshold IDs agree with all actual row fractions / " + str(summary["threshold"]), summary["low_vegetation_zone_ids"] == expected_ids and sum(r["population"] for r in summary["zones"] if r["zone_id"] in expected_ids and r["population"] is not None) == summary["population_in_low_vegetation_zones"])
        unknown = sorted(set(expected_ids) & set(manifest["population"]["unknown_population_zone_ids"]))
        report = (data.root()/"results"/city/summary["run_id"]/"report.md").read_text(encoding="utf-8")
        date = {"helsinki": "2025-12-31", "amsterdam": "2025-01-01"}[city]
        check("report dates and population coverage / " + str(summary["threshold"]), (
            summary["landcover_year"] == 2021 and summary["population_date"] == date
            and "Land cover represents 2021." in report and date in report
            and f"{len(expected_ids) - len(unknown)} of the {len(expected_ids)} zones below the threshold" in report
            and f"totals {summary['population_in_low_vegetation_zones']:,} residents." in report
            and summary["low_zones_with_unknown_population"] == unknown
            and (("Population is unknown for " + ", ".join(unknown) + ".") in report if unknown
                 else "Population is unknown for " not in report)
        ))
    # Prefer a zone with missing population, so eligibility cannot depend on
    # the population column or a water-zone label.
    probe = min((r for r in baseline["zones"] if r["valid_land_pixels"] and r["vegetation_pixels"] < r["valid_land_pixels"]),
                key=lambda r: (r["population"] is not None, r["zone_id"]))
    boundary = probe["vegetation_pixels"] / probe["valid_land_pixels"]
    equal = engine.analyze(city, prefix+"-equal", boundary)
    above = engine.analyze(city, prefix+"-above", math.nextafter(boundary, 1))
    check("equality excluded and next higher threshold includes the same land share",
          probe["zone_id"] not in equal["low_vegetation_zone_ids"] and probe["zone_id"] in above["low_vegetation_zone_ids"],
          {"zone_id": probe["zone_id"], "equal": equal["threshold"], "above": above["threshold"]})
    check("water and NoData are excluded only from declared land denominator", all(r["valid_land_pixels"] + r["water_pixels"] == r["valid_pixels"] and r["valid_pixels"] + r["nodata_pixels"] == r["total_pixels"] for r in baseline["zones"]))
    check("all-water and empty classes remain unknown rather than low", all(r["low_vegetation"] is None for r in baseline["zones"] if r["valid_land_pixels"] == 0))
    check("threshold sensitivity preserves class-count bytes", data.sha(data.root()/"results"/city/baseline["run_id"]/"class_counts.csv") == data.sha(data.root()/"results"/city/sensitivity["run_id"]/"class_counts.csv"))
    check("raising threshold cannot remove a previously low-share zone", not comparison["no_longer_below_threshold_zone_ids"] and set(baseline["low_vegetation_zone_ids"]) <= set(sensitivity["low_vegetation_zone_ids"]))
    check("tree-class metric remains a distinct component", all(r["tree_class_pixels"] <= r["vegetation_pixels"] <= r["valid_land_pixels"] for r in baseline["zones"]))
    history = data.CASE/"evidence/initial-observations/v1"/city
    check("bounded transport revision preserves original baseline CSV bytes", data.sha(data.root()/"results"/city/baseline["run_id"]/"zone_metrics.csv") == data.sha(history/"baseline.csv"))
    check("bounded transport revision preserves original sensitivity CSV bytes", data.sha(data.root()/"results"/city/sensitivity["run_id"]/"zone_metrics.csv") == data.sha(history/"sensitivity.csv"))
    params = StdioServerParameters(command=sys.executable, args=["-m", "urban_mcp_vegetation", "serve"], env=dict(os.environ))
    work = data.root()/"results"/city/(prefix+"-upstream")
    work.mkdir(parents=True)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as client:
            initial = await client.initialize()
            evidence["protocol_version"] = initial.protocolVersion
            tools = (await client.list_tools()).tools
            names = {t.name for t in tools}
            data.dump(out/"mcp-tools.json", [t.model_dump(mode="json") for t in tools])
            check("original 13 tools plus thirteen municipal tools are exposed", len(names) == 26)
            check("atlas reader and writer annotations", {t.name: t.annotations.readOnlyHint for t in tools
                  if t.name in ("vegetation_map_at_point", "export_vegetation_atlas")} ==
                  {"vegetation_map_at_point": True, "export_vegetation_atlas": False})
            radius_tool = next(t for t in tools if t.name == "landcover_radius")
            check("landcover radius is read only", radius_tool.annotations.readOnlyHint is True)
            district_tool = next(t for t in tools if t.name == "query_district_window")
            check("district window is read only", district_tool.annotations.readOnlyHint is True)

            async def invoke(name, args=None, error=None):
                started = time.monotonic()
                result = await client.call_tool(name, args or {})
                evidence["tools_exercised"].append(name)
                message = " ".join(getattr(c,"text","") for c in result.content)
                correct = bool(result.isError) == bool(error) and (not error or error in message)
                check(name + (" / expected rejection" if error else " / call"), correct, {"seconds": round(time.monotonic()-started,3), "error": message if result.isError else None})
                if result.isError and not error:
                    raise RuntimeError(message)
                return None if result.isError else payload(result)

            await invoke("vegetation_status")
            await invoke("harvest_vegetation_data", {"city":city,"mode":"snapshot"})
            remote_quality = await invoke("prepare_vegetation_data", {"city":city})
            check("native/MCP preparation receipts identical", remote_quality == quality)
            profiles = {}
            records = []
            for zone_id, row in sorted(indexed.items()):
                profile = await invoke("vegetation_patch_profile", {"city": city, "zone_id": zone_id})
                if zone_id in probes:
                    profiles[zone_id] = profile
                    check("direct and protocol patch responses " + zone_id, profile == patches.profile(city, zone_id))
                check("patch profile agrees with native analysis " + zone_id,
                      all(profile[k] == row[k] for k in ("zone_id", "name", "vegetation_share_of_valid_land",
                          "vegetation_share_of_valid_all", "vegetation_pixels", "water_pixels", "nodata_pixels",
                          "class_counts", "population", "water_zone", "valid_land_pixels"))
                      and profile["population_date"] == baseline["population_date"])
                record = {k: profile[k] for k in ("zone_id", "name", "valid_land_pixels", "water_pixels",
                          "nodata_pixels", "vegetation_pixels", "vegetation_share_of_valid_land")}
                for rule, sizes in reference[zone_id].items():
                    largest = max(sizes, default=0)
                    land = row["valid_land_pixels"]
                    check("independent connected pixels " + zone_id + " " + rule,
                          sum(sizes) == row["vegetation_pixels"] and profile[rule] == {
                              "patches": len(sizes) if land else None,
                              "single_pixel_patches": sizes.count(1) if land else None,
                              "patches_at_least_one_ha": sum(n >= 100 for n in sizes) if land else None,
                              "largest_pixels": largest if land else None,
                              "largest_ha": largest / 100 if land else None,
                              "largest_share_of_vegetation": largest / sum(sizes) if sizes else None,
                              "largest_share_of_valid_land": largest / land if land else None})
                    record.update({rule + "_" + k: v for k, v in profile[rule].items()})
                records.append(record)
            await invoke("vegetation_patch_profile", {"city": city, "zone_id": "unknown"}, "Unknown zone ID")
            data.dump(out / "patches.json", [profiles[z] for z in probes])
            with (out / "patches.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(records)
            classes = await invoke("vegetation_class_catalog")
            check("class catalog includes cropland but excludes water", {c["code"] for c in classes["classes"] if c["included_in_vegetation"]} == set(data.recipe()["vegetation_classes"]) and 80 not in classes["vegetation_classes"])
            remote = await invoke("analyze_vegetation", {"city":city,"run_id":prefix+"-mcp"})
            remote_sensitivity = await invoke("analyze_vegetation", {"city":city,"run_id":prefix+"-mcp-sensitivity","threshold":.4})
            check("complete bounded native/MCP baseline projection identical", semantic(remote) == semantic(public_summary(baseline)))
            check("complete bounded native/MCP sensitivity projection identical", semantic(remote_sensitivity) == semantic(public_summary(sensitivity)))
            check("primary diagnostic responses fit the tested host budget without dropping ID sets", all(len(json.dumps(value,ensure_ascii=True))<12000 and "zones" not in value and value["zone_details"]["complete_zone_count"]==baseline["zone_count"] for value in [remote,remote_sensitivity]))
            async def read_pages(run_id, filename, limit):
                path = data.root()/"results"/city/run_id/filename
                digest = data.sha(path)
                chunks, offset = [], 0
                while True:
                    page = await invoke("read_vegetation_artifact", {"city":city,"run_id":run_id,"name":filename,"offset":offset,"limit":limit})
                    if page["sha256"] != digest or page["bytes"] != path.stat().st_size or not 0 < len(page["text"]) <= limit:
                        raise AssertionError("Unexpected page for " + filename)
                    chunks.append(page["text"])
                    offset += len(page["text"])
                    if page["next_offset"] is None:
                        if offset != page["characters"]:
                            raise AssertionError("Incomplete final page for " + filename)
                        return "".join(chunks), digest
                    if page["next_offset"] != offset or offset >= page["characters"]:
                        raise AssertionError("Discontinuous pagination for " + filename)

            for native, observed in [(baseline, remote), (sensitivity, remote_sensitivity)]:
                label = str(native["threshold"])
                text, _ = await read_pages(observed["run_id"], "summary.json", 12000)
                check("full paged MCP summary reconstructs every native zone/class record / " + label,
                      semantic(json.loads(text)) == semantic(native))
                for filename in ["zone_metrics.csv", "class_counts.csv", "report.md"]:
                    text, digest = await read_pages(observed["run_id"], filename, 2000)
                    native_path = data.root()/"results"/city/native["run_id"]/filename
                    check(filename + " exact native/MCP bytes and complete pagination / " + label,
                          digest == data.sha(native_path) and text == native_path.read_text(encoding="utf-8"))
            remote_compare = await invoke("vegetation_compare", {"city":city,"baseline_id":remote["run_id"],"scenario_id":remote_sensitivity["run_id"]})
            normalize = lambda value: {k:v for k,v in value.items() if k not in {"baseline_id","scenario_id"}}
            check("native/MCP threshold comparison identical", normalize(remote_compare) == normalize(comparison))
            native_map = engine.render(city, baseline["run_id"])
            remote_map = await invoke("render_vegetation_map", {"city":city,"run_id":remote["run_id"]})
            check("native/MCP rendered map bytes identical", native_map["sha256"] == remote_map["sha256"] and remote_map["bytes"] > 10000)
            raster, vector = folder/"landcover.tif", folder/"zones.geojson"
            info = await invoke("vector_info", {"uri":str(vector)})
            check("original vector_info matches source zone count", info["feature_count"] == len(zones))
            converted = work/"zones.gpkg"
            await invoke("vector_convert", {"uri":str(vector),"output":str(converted),"driver":"GPKG"})
            source_zones = gpd.read_file(vector)
            restored = gpd.read_file(converted)
            check("original conversion preserves zone IDs and geometry", restored.zone_id.tolist() == source_zones.zone_id.tolist() and restored.geometry.geom_equals_exact(source_zones.geometry,1e-9).all())
            await check_atlas(city, prefix, invoke, check, out, work, vector, zones, indexed)

            async def justify(tool, domain, prompt, arguments, method):
                result = await client.get_prompt(prompt, {k:json.dumps(v) if isinstance(v,(dict,list)) else str(v) for k,v in arguments.items()})
                check(prompt + " / prompt", bool(result.messages))
                return await invoke("store_justification", {"tool_name":tool,"domain":domain,"prompt_name":prompt,"prompt_args":arguments,"justification":{"intent":"Historical categorical vegetation and aggregate municipal population context","alternatives":[],"choice":{"method":method,"rationale":"Use declared CRS, pixel grid and categorical semantics; do not infer access, canopy or temperature.","tradeoffs":"Exploratory, temporally mismatched source observations; preserve classification and boundary uncertainty."},"confidence":"high"}})

            crs = data.city_config(city)["analysis_crs"]
            metric = work/"zones_metric.gpkg"
            await justify("vector_reproject","crs_datum","justify_crs_selection",{"dst_crs":crs},crs)
            await invoke("vector_reproject", {"uri":str(vector),"output":str(metric),"dst_crs":crs})
            metric_zones = gpd.read_file(metric)
            check("original reprojection agrees with native projected geometries", metric_zones.geometry.geom_equals_exact(source_zones.to_crs(crs).geometry,1e-6).all())
            await check_windows(city, invoke, check, out, work, metric, zones)
            buffers = work/"buffers.gpkg"
            await invoke("vector_buffer", {"uri":str(metric),"output":str(buffers),"distance":100})
            buffer_zones = gpd.read_file(buffers)
            check("original 100 m buffer agrees with native area", buffer_zones.zone_id.tolist() == metric_zones.zone_id.tolist() and np.allclose(buffer_zones.area, metric_zones.buffer(100).area,rtol=.0001,atol=1))
            xmin,ymin,xmax,ymax = source_zones.total_bounds
            bbox = [xmin,ymin,(xmin+xmax)/2,(ymin+ymax)/2]
            clip = work/"clip.geojson"
            await invoke("vector_clip", {"uri":str(vector),"output":str(clip),"bounds":bbox})
            expected_clip = gpd.clip(source_zones,bbox)
            check("original clipping agrees with native zone subset", len(expected_clip)>0 and set(gpd.read_file(clip).zone_id)==set(expected_clip.zone_id))
            query_args = {"geometry":bbox,"purpose":"Bounded zone inspection in declared WGS84 coordinates"}
            await justify("vector_query","spatial_query","justify_query_extent",query_args,"Bounding window")
            query = await invoke("vector_query", {"uri":str(vector),"output":str(work/"query.geojson"),**query_args})
            check("original vector query agrees with native subset", set(gpd.read_file(work/"query.geojson").zone_id)==set(expected_clip.zone_id))
            check("original vector query resource is readable", bool((await client.read_resource(AnyUrl(query["query"]["uri"]))).contents))
            simplified = work/"simplified.gpkg"
            await invoke("vector_simplify", {"uri":str(metric),"output":str(simplified),"tolerance":20})
            simplified_zones = gpd.read_file(simplified)
            check("original simplify agrees with native geometry allowing driver single/multipart representation", simplified_zones.zone_id.tolist() == metric_zones.zone_id.tolist() and simplified_zones.geometry.geom_equals(metric_zones.geometry.simplify(20,preserve_topology=True)).all())
            raster_info = await invoke("raster_info", {"uri":str(raster)})
            stats = await invoke("raster_stats", {"uri":str(raster),"params":{"include_histogram":True}})
            with rasterio.open(raster) as source:
                pixels = source.read(1)
                masked = source.read(1,masked=True)
                crop = Window(source.width//2,source.height//2,30,30)
                extent = list(window_bounds(crop,source.transform))
                expected_crop = source.read(window=crop)
                check("original raster metadata/statistics match native cells", raster_info["width"]==source.width and stats["band_stats"][0]["valid_count"]==masked.count() and np.isclose(stats["band_stats"][0]["mean"],masked.mean(),atol=1e-9,rtol=0))
            cog = work/"classes_cog.tif"
            await invoke("raster_convert", {"uri":str(raster),"output":str(cog),"options":{"driver":"COG","compression":"deflate","overviews":[2,4],"overview_resampling":"nearest"}})
            with rasterio.open(cog) as result:
                check("original COG preserves all categorical pixels and nearest overviews", np.array_equal(result.read(1),pixels) and result.overviews(1)==[2,4] and result.tags(ns="IMAGE_STRUCTURE").get("LAYOUT")=="COG")
            raster_query = {"geometry":extent,"purpose":"Exact 30 by 30 native categorical raster window in metres"}
            await justify("raster_query","spatial_query","justify_query_extent",raster_query,"Integer pixel window")
            query = await invoke("raster_query", {"uri":str(raster),"output":str(work/"tile.tif"),**raster_query})
            with rasterio.open(work/"tile.tif") as result:
                check("original raster query matches exact native window", np.array_equal(result.read(),expected_crop))
            check("original raster query resource is readable", bool((await client.read_resource(AnyUrl(query["query"]["uri"]))).contents))
            await check_radius(city, invoke, check, justify, folder, work, out)
            await justify("raster_reproject","crs_datum","justify_crs_selection",{"dst_crs":"EPSG:3857"},"Display only")
            await justify("raster_reproject","resampling","justify_resampling_method",{"method":"nearest"},"Categorical nearest")
            await invoke("raster_reproject", {"uri":str(raster),"output":str(work/"display.tif"),"dst_crs":"EPSG:3857","resampling":"nearest"})
            with rasterio.open(work/"display.tif") as result:
                values = result.read(1)
                check("original nearest reprojection preserves classes with explicit new footprint NoData", result.crs.to_epsg()==3857 and result.nodata == 0 and (values != 0).any() and set(np.unique(values)) <= {0, *np.unique(pixels).tolist()})

            await invoke("analyze_vegetation", {"city":city,"run_id":"invalid","threshold":1.1},error="threshold must")
            await invoke("analyze_vegetation", {"city":city,"run_id":remote["run_id"]},error="already exists")
            await invoke("analyze_vegetation", {"city":city,"run_id":"../outside"},error="run_id must")
            await invoke("harvest_vegetation_data", {"city":"unknown"},error="Unknown city")
            await invoke("read_vegetation_artifact", {"city":city,"run_id":remote["run_id"],"name":"../../manifest.json"},error="not allowed")
            await invoke("read_vegetation_artifact", {"city":city,"run_id":remote["run_id"],"limit":100000},error="limit must")
            await invoke("vector_buffer", {"uri":str(vector),"output":str(work/"bad-buffer.gpkg"),"distance":100},error="degrees are not metres")
            await invoke("raster_reproject", {"uri":str(raster),"output":str(work/"bad-interpolation.tif"),"dst_crs":"EPSG:3857","resampling":"bilinear"},error="require nearest or mode")
            await invoke("raster_reproject", {"uri":str(raster),"output":str(work/"bad-dimensions.tif"),"dst_crs":crs,"resampling":"nearest","width":20,"height":20},error="Explicit bounds/width/height")
            await invoke("raster_reproject", {"uri":str(raster),"output":str(work/"bad-bounds.tif"),"dst_crs":crs,"resampling":"nearest","bounds":[0,0,100,100]},error="Explicit bounds/width/height")
            await invoke("raster_convert", {"uri":str(raster),"output":str(work/"bad-cog.tif"),"options":{"driver":"COG","overviews":[2]}},error="Categorical overviews require")
            with rasterio.open(raster) as source:
                outside = [source.bounds.left-10,source.bounds.top-10,source.bounds.left+10,source.bounds.top+10]
            await invoke("raster_query", {"uri":str(raster),"geometry":outside,"output":str(work/"bad-partial.tif")},error="fully within source bounds")
            await invoke("vector_simplify", {"uri":str(metric),"output":str(work/"bad-vw.gpkg"),"tolerance":20,"method":"visvalingam"},error="Visvalingam is not admitted")
            await invoke("vector_info", {"uri":"/etc/passwd"},error="outside")
            resources = (await client.list_resources()).resources
            templates = (await client.list_resource_templates()).resourceTemplates
            data.dump(out/"mcp-resources.json", {"resources":[r.model_dump(mode="json") for r in resources],"templates":[t.model_dump(mode="json") for t in templates]})
            file_vector,file_raster = quote(str(vector),safe=""),quote(str(raster),safe="")
            uris = [str(r.uri) for r in resources] + [f"vegetation://{city}/manifest", f"vegetation://{city}/quality", "catalog://workspace/all/prepared", "catalog://workspace/vector/prepared", "catalog://workspace/raster/prepared", "catalog://workspace/summary/current", "catalog://workspace/by-crs/"+crs.split(":")[1], "reference://compression/available/all", "reference://crs/common/all", "reference://glossary/geospatial/all", "reference://resampling/available/all", "reference://resampling/guide/nearest", f"metadata://{file_vector}/format", f"metadata://{file_vector}/vector", f"metadata://{file_raster}/raster", f"metadata://{file_raster}/bands/current", f"metadata://{file_raster}/statistics"]
            for uri in uris:
                result = await client.read_resource(AnyUrl(uri))
                check("resource " + uri, bool(result.contents))
            prompts = (await client.list_prompts()).prompts
            data.dump(out/"mcp-prompts.json", [p.model_dump(mode="json") for p in prompts])
            result = await client.get_prompt("municipal_vegetation_review", {"city":city})
            check("municipal workflow prompt", bool(result.messages))
            check("every exposed original and added tool exercised", set(evidence["tools_exercised"]) == names, {"advertised":sorted(names),"exercised":sorted(set(evidence["tools_exercised"]))})
    evidence.update(checks_passed=sum(c["passed"] for c in evidence["checks"]), native_baseline=baseline["run_id"], native_sensitivity=sensitivity["run_id"], mcp_baseline=remote["run_id"], mcp_sensitivity=remote_sensitivity["run_id"], input_manifest_sha256=data.sha(data.root()/"inputs"/city/"manifest.json"), implementation_sha256=data.sha(Path(engine.__file__)), server_sha256=data.sha(Path(__file__).with_name("server.py")), data_code_sha256=data.sha(Path(data.__file__)), interface_code_sha256=data.sha(Path(interface.__file__)))
    for filename, value in [("native.json",baseline),("native-sensitivity.json",sensitivity),("native-comparison.json",comparison),("mcp.json",evidence)]:
        data.dump(out/filename,value)
    if evidence["failures"]:
        raise AssertionError(evidence["failures"])
    return {"city":city,"checks_passed":evidence["checks_passed"],"tools_exercised":len(names),"evidence":str(out)}
