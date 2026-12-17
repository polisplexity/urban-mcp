# Does mapped vegetation form one large patch or many small ones?

In Mellunkylä, Helsinki, 60,706 of 98,090 valid land cells are classified
as vegetation. That is **61.89%** in both calculations below. Requiring a
shared edge puts **51.02% of the vegetation** in the largest patch. Allowing
contact at a corner puts **92.65%** in the largest patch. The total remains
607.06 hectares. The difference measures sensitivity to a spatial rule.

## Ask the server about one zone

Follow the [Docker guide](README.md#reproduce-without-an-agent-account).
Call `harvest_vegetation_data` in snapshot mode followed by
`prepare_vegetation_data`. Use the exact text identifier from the
zone table. For Mellunkylä, call `vegetation_patch_profile` with:

```json
{"city":"helsinki","zone_id":"703"}
```

For a second example use `{"city":"amsterdam","zone_id":"WK036399"}`.
The operation reads the verified prepared grid and returns both adjacency
rules in one call. It does not create a run or alter the cutoffs used by
`analyze_vegetation`. A name, partial identifier or ID absent from the
chosen city fails the lookup.

| Statistical zone | Vegetation / valid land | Patches with shared edges | Patches including corners | Largest area in ha, edges → corners |
|---|---:|---:|---:|---:|
| Mellunkylä, Helsinki · 703 | 61.89% | 693 | 383 | 309.75 → 562.42 |
| Kallio, Helsinki · 301 | 14.35% | 222 | 160 | 7.48 → 8.09 |
| Landlust, Amsterdam · WK0363EE | 26.04% | 146 | 121 | 1.59 → 2.20 |
| Westindische Buurt, Amsterdam · WK0363ER | 26.07% | 65 | 55 | 1.54 → 1.54 |
| Groot water, Amsterdam · WK036399 | 26.06% | 640 | 361 | 7.25 → 7.33 |

Landlust and Westindische Buurt have almost equal vegetation shares.
With shared edges, the largest patch contains 5.75% of the first zone's
vegetation and 17.87% of the second's. The zones differ in area, so patch
counts alone would make a poor comparison.

All [34 Helsinki zones](evidence/helsinki/patches-20261216.csv) and
[111 Amsterdam zones](evidence/amsterdam/patches-20261216.csv) have fewer
patches when diagonal neighbours can join. The maximum area increases in
33 and 87 zones respectively. The [Helsinki](evidence/helsinki/patches-20261216.json)
and [Amsterdam](evidence/amsterdam/patches-20261216.json) example responses
retain class counts, both denominators, population, dates and credits.

## How to read the two rules

* **edge** connects cells sharing a side. **edge_or_corner** also connects
  diagonal neighbours. Two tree cells touching only at a corner therefore
  form two patches under the first rule and one under the second.
* The [method](../../urban_mcp_vegetation/patches.py) restricts cells to the
  selected zone before grouping. It pools classes 10, 20, 30, 40, 90, 95
  and 100. Cropland and herbaceous wetlands count. A grass cell next to a
  tree cell can belong to the same patch. Tree class remains separately
  countable. Water (80), missing data (0) and outside cells do not join.
* Each local analysis cell represents 100 m². A patch with 100 cells meets
  the 1 ha reporting size. Single cells remain in the totals. The largest
  patch is reported as a fraction of vegetation and of valid land. The
  usual vegetation share divides **all** vegetation cells by valid land.
  Do not average zone fractions to estimate the pooled city share.
* Without valid land, patch counts and land fractions are unknown. Valid
  land with no vegetation has zero patches and an undefined fraction of
  vegetation in the largest patch. A zone's source label never decides
  these cases. Groot water retains 212,943 water cells, 16,297 land cells
  and 4,247 vegetation cells. Its population is unknown.
* Zone boundaries split patches. A one-cell bridge can join two large
  groups. Changing the definition, grid or boundary can change the result.
  Inspect these locations locally before drawing ecological conclusions.

## Why use the existing server?

The [source audit](upstream-audit.md) describes the MIT GDAL MCP server.
Its raster query reads a window. The municipal binding supplies the zone
mask, classification and dates. [Rasterio shapes](https://rasterio.readthedocs.io/en/stable/api/rasterio.features.html#rasterio.features.shapes)
supports both adjacency rules on the binary mask. Polygon area in pixel
coordinates counts cells and preserves interior holes. Only the resulting
counts and areas are exposed.

| Alternative for [issue #17](https://github.com/polisplexity/urban-mcp/issues/17) | Applicable operation | Additional work and terms |
|---|---|---|
| [PyLandStats](https://pylandstats.readthedocs.io/en/latest/landscape.html) | `Landscape` accepts a neighbourhood rule for patch statistics. | Supply the same binary classes, cell size, zone mask and missing values. Review the [GPL v3 license](https://github.com/martibosch/pylandstats/blob/master/LICENSE) before distribution. |
| [landscapemetrics](https://r-spatialecology.github.io/landscapemetrics/reference/lsm_c_np.html) | R's `lsm_c_np` counts patches by class using four or eight directions. | Reclassify pooled vegetation first. Use a separate R environment and preserve [GPL-3 terms](https://github.com/r-spatialecology/landscapemetrics/blob/main/DESCRIPTION). |
| [PyGeoprocessing](https://github.com/natcap/pygeoprocessing/blob/main/src/pygeoprocessing/geoprocessing.py) | Zonal statistics can check raster totals against polygons. | A sum alone cannot recover patch membership. Retain the [source and binary redistribution notices](https://github.com/natcap/pygeoprocessing/blob/main/LICENSE.txt). |
| [InVEST Habitat Quality](https://storage.googleapis.com/releases.naturalcapitalproject.org/invest-userguide/latest/en/habitat_quality.html) | Models habitat quality from land cover, threats and sensitivities. | Requires local ecological assumptions and threat layers beyond these inputs. [Apache-2.0 code](https://github.com/natcap/invest/blob/main/LICENSE.txt). |

These four alternatives were reviewed through documentation or source only.
The [replay](evidence/patch-replay-20261216.json) uses the original pinned
GDAL stack. The [suite](../../urban_mcp_vegetation/checks.py) independently
masks each polygon window, walks pixel neighbours without polygonization,
and compares the results with actual MCP responses for all 145 zones.
[Small fixtures](../../urban_mcp_vegetation/test_contracts.py) cover corner
contact, a hole, zone cuts, an exact hectare, water, NoData and bare land.

## Source dates and use in another municipality

[Snapshot hashes](snapshot.lock.json), [class recipe](recipe.json) and
[terms](LICENSE.md) bind the November 2026 harvest. The source map uses
EPSG:4326. Nearest-neighbour resampling to 10 m in EPSG:3067 for Helsinki
and EPSG:28992 for Amsterdam preserves categories without adding detail.
Zone membership uses pixel centres. The attached aggregate counts date
to 31 December 2025 in Helsinki and 1 January 2025 in Amsterdam. CBS
randomly rounds counts to multiples of five. No people are placed in pixels.

For another city obtain permitted classified imagery, a dated legend,
water and NoData definitions, valid non-overlapping statistical units with
stable IDs, suitable metric projection and contemporaneous population with
missing-value rules. To evaluate movement of a particular species, obtain
its habitat requirements, independently surveyed crossings and barriers,
and inspect links across administrative boundaries. This calculation
cannot establish habitat quality, movement, access or current canopy.
Field validation and independent third-city review remain open.

© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium.
CC BY 4.0. Modified through cropping, reprojection and patch analysis.
City of Helsinki Service Map, City of Helsinki Urban Research and Statistics
and Statistics Finland, CC BY 4.0. CBS Wijken en Buurten 2025 via PDOK, CC0.
