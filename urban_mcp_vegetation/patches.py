"""Describe connected groups of mapped vegetation inside one statistical zone."""
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_window, shapes
from shapely.geometry import shape

from . import data, engine


def patch_sizes(mask, connectivity):
    """Polygonize the binary mask in pixel coordinates, retaining interior holes."""
    if connectivity not in (4, 8):
        raise ValueError("Expected four or eight neighbours")
    sizes = []
    for geometry, _ in shapes(mask.astype("uint8"), mask=mask, connectivity=connectivity):
        area = shape(geometry).area
        if area <= 0 or not area.is_integer():
            raise ValueError("Expected a whole number of connected pixels")
        sizes.append(int(area))
    if sum(sizes) != np.count_nonzero(mask):
        raise ValueError("Patches do not account for every vegetation pixel")
    return sorted(sizes, reverse=True)


def describe(sizes, land, cell_m2):
    largest = max(sizes, default=0)
    total = sum(sizes)
    return {
        "patches": len(sizes) if land else None,
        "single_pixel_patches": sizes.count(1) if land else None,
        "patches_at_least_one_ha": sum(n * cell_m2 >= 10000 for n in sizes) if land else None,
        "largest_pixels": largest if land else None,
        "largest_ha": largest * cell_m2 / 10000 if land else None,
        "largest_share_of_vegetation": largest / total if total else None,
        "largest_share_of_valid_land": largest / land if land else None,
    }


def measure(pixels, inside):
    spec = data.recipe()
    codes, counts = np.unique(pixels[inside], return_counts=True)
    metrics = engine.counts_to_metrics(dict(zip(codes, counts)), spec["vegetation_classes"])
    mask = inside & np.isin(pixels, spec["vegetation_classes"])
    land = metrics["valid_land_pixels"]
    for key, rule in (("edge", 4), ("edge_or_corner", 8)):
        sizes = patch_sizes(mask, rule)
        if sum(sizes) != metrics["vegetation_pixels"]:
            raise ValueError("Patch area differs from classified vegetation")
        metrics[key] = describe(sizes, land, spec["resolution_m"] ** 2)
    return metrics


def profile(city, zone_id):
    folder, quality, manifest = engine.prepared(city)
    zones = gpd.read_file(folder / "zones_metric.gpkg")
    selected = zones[zones.zone_id == zone_id]
    if len(selected) != 1:
        raise ValueError("Unknown zone ID. Use a zone_id from this city's zone_metrics.csv")
    zone = selected.iloc[0]
    spec = data.recipe()
    with rasterio.open(folder / "landcover.tif") as src, rasterio.open(folder / "zone_ids.tif") as labels:
        if (src.crs != labels.crs or src.crs != zones.crs or src.shape != labels.shape
                or src.transform != labels.transform or src.res != (spec["resolution_m"],) * 2):
            raise ValueError("Zone labels and land cover must share the prepared metric grid")
        window = geometry_window(src, [zone.geometry])
        inside = labels.read(1, window=window) == zone.zone_index
        metrics = measure(src.read(1, window=window), inside)
    return {
        "city": city, "zone_id": zone_id, "name": zone["name"], "water_zone": bool(zone.water_zone),
        "population": None if pd.isna(zone.population) else int(zone.population),
        "population_date": manifest["population"]["population_date"],
        "landcover_year": spec["landcover"]["year"], "landcover_version": spec["landcover"]["version"],
        "acquired_at": manifest["acquired_at"], "analysis_crs": quality["grid"]["crs"],
        "resolution_m": spec["resolution_m"], "vegetation_classes": spec["vegetation_classes"],
        "input_manifest_sha256": quality["input_manifest_sha256"],
        "preparation_sha256": quality["implementation_sha256"], "patch_method_sha256": data.sha(Path(__file__)),
        **metrics,
        "attribution": [spec["landcover"]["attribution"],
                        *(item["attribution"] for item in spec["cities"][city]["licenses"])],
        "limits": "Zone boundaries cut patches. Vegetation classes are pooled, including cropland. "
                  "Corner contact joins pixels only in edge_or_corner. Water and NoData are excluded. "
                  "Historical map patterns cannot establish habitat connectivity, canopy, access or individual exposure.",
    }
