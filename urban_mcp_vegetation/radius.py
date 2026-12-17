"""Historical WorldCover classes near a point on the prepared metric grid."""
from __future__ import annotations

import math

import numpy as np
from pyproj import Transformer
from pyproj.exceptions import ProjError
import rasterio
from rasterio.windows import Window

from . import data, engine


def masks(transform, shape, x, y, radius_m):
    """Compare centre inclusion with positive-area overlap on a north-up square grid."""
    rows, cols = shape
    size = transform.a
    if size <= 0 or transform.e != -size or transform.b != 0 or transform.d != 0:
        raise ValueError("Expected a north-up square grid")
    dx = np.abs(transform.c + size * (np.arange(cols) + 0.5) - x)
    dy = np.abs(transform.f - size * (np.arange(rows)[:, None] + 0.5) - y)
    centres = np.hypot(dx, dy) <= radius_m
    overlap = np.hypot(np.maximum(dx - size / 2, 0), np.maximum(dy - size / 2, 0)) < radius_m
    return {"centre": centres, "positive_overlap": overlap}


def summarize(pixels, labels, mask, spec):
    inside = mask & (labels > 0)
    codes, counts = np.unique(pixels[inside], return_counts=True)
    metrics = engine.counts_to_metrics(dict(zip(codes, counts, strict=True)), spec["vegetation_classes"])
    return {
        "selected_grid_cells": int(mask.sum()),
        "outside_district_cells": int(mask.sum() - inside.sum()),
        "tree_class_grid_m2": metrics["tree_class_pixels"] * spec["resolution_m"] ** 2,
        **metrics,
    }


def profile(city, longitude, latitude, radius_m=500):
    cfg = data.city_config(city)
    if any(type(value) not in (int, float) or not -bound <= value <= bound
           for value, bound in ((longitude, 180), (latitude, 90))):
        raise ValueError("Expected finite WGS84 longitude and latitude")
    if type(radius_m) is not int or not 10 <= radius_m <= 3000:
        raise ValueError("radius_m must be an integer from 10 to 3000")
    try:
        x, y = Transformer.from_crs(4326, cfg["analysis_crs"], always_xy=True).transform(
            longitude, latitude, errcheck=True)
    except ProjError as exc:
        raise ValueError("Cannot project this origin") from exc

    folder, quality, manifest = engine.prepared(city)
    if not {"landcover.tif", "zone_ids.tif"} <= quality["files"].keys():
        raise ValueError("Missing prepared grid receipt")
    spec = data.recipe()
    size = spec["resolution_m"]
    with rasterio.open(folder / "landcover.tif") as cover, rasterio.open(folder / "zone_ids.tif") as zones:
        if (cover.crs != zones.crs or cover.crs != rasterio.crs.CRS.from_string(cfg["analysis_crs"])
                or cover.transform != zones.transform or cover.shape != zones.shape
                or cover.res != (size, size) or cover.nodata != 0 or zones.nodata != 0
                or cover.tags().get("resampling") != "nearest"):
            raise ValueError("Expected aligned metric class and district grids with NoData 0")
        left, bottom, right, top = cover.bounds
        if not (left + radius_m <= x <= right - radius_m and bottom + radius_m <= y <= top - radius_m):
            raise ValueError("Full circle must fit the prepared grid. Check city, longitude, latitude and radius")
        col = math.floor((x - radius_m - left) / size)
        row = math.floor((top - y - radius_m) / size)
        end_col = math.ceil((x + radius_m - left) / size)
        end_row = math.ceil((top - y + radius_m) / size)
        window = Window(col, row, end_col - col, end_row - row)
        pixels, labels = cover.read(1, window=window), zones.read(1, window=window)
        transform = cover.window_transform(window)
        bounds = list(cover.window_bounds(window))

    selections = masks(transform, pixels.shape, x, y, radius_m)
    return {
        "city": city, "longitude": longitude, "latitude": latitude, "radius_m": radius_m,
        "crs": cfg["analysis_crs"], "resolution_m": size, "window_bounds_m": bounds,
        "resampling": spec["resampling"], "year": spec["landcover"]["year"],
        "version": spec["landcover"]["version"], "captured_at": manifest["acquired_at"],
        "input_manifest_sha256": quality["input_manifest_sha256"],
        "attribution": spec["landcover"]["attribution"], "district_credits": cfg["licenses"],
        **{name: summarize(pixels, labels, mask, spec) for name, mask in selections.items()},
        "limits": ("Counts use district-assigned cells only. Both rules count whole cells. "
                   "Class 10 is mapped tree cover in 2021, not a tree count or current canopy. "
                   "Positive overlap is a boundary sensitivity check, not fractional area."),
    }
