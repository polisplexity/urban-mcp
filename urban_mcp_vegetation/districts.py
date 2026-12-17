"""Read-only district queries against the two verified municipal captures."""
from __future__ import annotations

import json
import math
from urllib.parse import parse_qs, urlsplit

import geopandas as gpd
from shapely.geometry import box
from shapely.ops import unary_union

from . import data, engine


def validate(city, crs, bounds, offset, limit):
    cfg = data.city_config(city)
    if crs != cfg["analysis_crs"]:
        raise ValueError("Use " + cfg["analysis_crs"] + " in metres, easting first")
    if (not isinstance(bounds, list) or len(bounds) != 4
            or any(type(x) not in (int, float) or not -1e7 <= x <= 1e7 for x in bounds)):
        raise ValueError("Expected four finite projected bounds")
    left, bottom, right, top = bounds
    if not (1 <= right - left <= 100000 and 1 <= top - bottom <= 100000):
        raise ValueError("Window width and height must each be 1 to 100000 metres")
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 25:
        raise ValueError("Expected a nonnegative offset and a limit of 1 to 25")


def source_ids(city, response):
    """Reject partial pages even if the features present look plausible."""
    if city == "amsterdam":
        rows = response["features"]
        if (response["crs"]["properties"]["name"] != "urn:ogc:def:crs:EPSG::28992"
                or response["numberMatched"] != len(rows) or len(rows) >= 1000
                or response.get("numberReturned", len(rows)) != len(rows)
                or any(link.get("rel") == "next" for link in response.get("links", []))):
            raise ValueError("Unexpected CRS or incomplete WFS response")
        props = [f["properties"] for f in rows]
        if any(p["gemeentecode"] != "GM0363" or p["jaar"] != 2025 for p in props):
            raise ValueError("Wrong municipality or year in the WFS layer")
        ids = [p["wijkcode"] for p in props]
    else:
        rows = response["results"]
        if (response["count"] != len(rows) or response["next"] is not None
                or response["previous"] is not None or any(r["municipality"] != city for r in rows)):
            raise ValueError("Incomplete or unrelated Helsinki district response")
        ids = [str(r["origin_id"]) for r in rows]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("Missing or duplicate source districts")
    return set(ids)


def binding(city, manifest, quality, zones):
    base = data.root() / "inputs" / city
    lock = json.loads((data.CASE / "snapshot.lock.json").read_bytes())[city]
    if quality["input_manifest_sha256"] != lock["manifest_sha256"]:
        raise ValueError("Use the locked district snapshot in a separate workspace")
    request = json.loads((base / "requests.json").read_bytes())[0]
    cfg = data.city_config(city)
    if city == "amsterdam":
        url = request["url"]
        params = parse_qs(urlsplit(url).query)
        expected = {"service": "WFS", "version": "2.0.0", "request": "GetFeature",
                    "typeNames": "wijkenbuurten:wijken", "srsName": "EPSG:28992", "count": "1000"}
        if (url.split("?")[0] != cfg["wfs_url"] or request["status"] != 200
                or any(params.get(k) != [v] for k, v in expected.items())):
            raise ValueError("Unexpected district WFS request")
        filename, source_crs = "wijken.geojson", "EPSG:28992"
    else:
        if len(request["pages"]) != 1 or not request["complete_pagination"]:
            raise ValueError("Expected the single complete Helsinki district page")
        request = request["pages"][0]
        url = request["url"]
        if url != cfg["district_url"]:
            raise ValueError("Unexpected Helsinki district query")
        filename, source_crs = "districts-0001.json", "EPSG:4326"

    raw = base / "raw" / filename
    if request["file"] != filename or request["sha256"] != data.sha(raw):
        raise ValueError("Source page does not match the recorded request")
    ids = source_ids(city, json.loads(raw.read_bytes()))
    if len(ids) != manifest["zones"] or len(ids) != len(zones) or ids != set(zones.zone_id):
        raise ValueError("District identities differ between source and preparation")
    return {
        "url": url, "source_crs": source_crs, "source_pages": 1, "source_districts": len(ids),
        "response_sha256": request["sha256"], "captured_at": manifest["acquired_at"],
        "manifest_sha256": lock["manifest_sha256"], "archive_url": lock["url"],
        "archive_sha256": lock["sha256"], "credits": cfg["licenses"],
    }


def intersect(zones, bounds, offset, limit):
    window = box(*bounds)
    rows, pieces = [], []
    for zone in zones.sort_values("zone_id").itertuples():
        part = zone.geometry.intersection(window)
        if part.area <= 0:
            continue
        pieces.append(part)
        rows.append({
            "zone_id": zone.zone_id, "name": zone.name, "area_in_window_m2": round(part.area, 3),
            "share_of_district": round(part.area / zone.geometry.area, 8),
            "whole_district": window.covers(zone.geometry),
            "whole_district_population": None if math.isnan(zone.population) else int(zone.population),
        })
    covered = unary_union(pieces).area
    end = offset + limit
    return {
        "window_area_m2": window.area, "covered_m2": round(covered, 3),
        "outside_districts_m2": round(max(0, window.area - covered), 3),
        "matched": len(rows), "offset": offset, "next_offset": end if end < len(rows) else None,
        "results": rows[offset:end],
    }


def query(city, crs, bounds, offset=0, limit=10):
    validate(city, crs, bounds, offset, limit)
    folder, quality, manifest = engine.prepared(city)
    if "zones_metric.gpkg" not in quality["files"]:
        raise ValueError("Missing metric district receipt")
    zones = gpd.read_file(folder / "zones_metric.gpkg")
    if zones.crs is None or zones.crs.to_string() != crs or not zones.geometry.is_valid.all():
        raise ValueError("Prepared geometry or projected CRS is invalid")
    return {
        "city": city, "crs": crs, "bounds": bounds, "source": binding(city, manifest, quality, zones),
        "population_date": data.city_config(city)["population_date"],
        **intersect(zones, bounds, offset, limit),
        "limits": ("Polygon area includes water. Population belongs to the entire district, "
                   "never to the clipped area. Missing counts remain null."),
    }
