# What did WorldCover map within 500 metres of a point?

Around 24.922° E, 60.22° N in Helsinki, 5,323 of 7,844 valid land
cells had tree cover as their 2021 class. That gives **67.86%** when
the cell centre must lie in the circle. Counting every cell with positive
overlap raises the tree count to 5,447 but lowers its land share to
**67.65%**. More non-tree cells entered the sample too.

This comparison tests how the boundary rule affects a local estimate.
Both results use the same 2021 classification. It cannot establish a
change over time, a count of trees or the fraction of canopy today.

## Request the class counts

Follow the [snapshot instructions](README.md#reproduce-without-an-agent-account)
and prepare the selected city. On the vegetation server, call
[`landcover_radius`](../../urban_mcp_vegetation/server.py) with these arguments.

```json
{"city":"helsinki","longitude":24.922,"latitude":60.22,"radius_m":500}
```

Use WGS84 longitude first and an integer radius from 10 to 3,000 metres.
The default is 500. The entire circle must fit the prepared grid. The
tool rejects reversed coordinates in the examples and refuses a partial
window. It counts only cells with an assigned municipal district and
reports the excluded cells separately. A grid can extend beyond the
district polygons.

Use `vegetation_class_catalog` for the 11 class definitions. Read
`centre.class_counts["10"]` for the mapped tree cells. For their share,
divide by `centre.valid_land_pixels`. The matching fields under
`positive_overlap` let you repeat the calculation with the second rule.

| City and longitude, latitude | Tree cells / valid land, centre | Centre share | Positive-overlap share | Excluded centres outside districts |
| --- | ---: | ---: | ---: | ---: |
| Helsinki 24.940, 60.170 | 589 / 7,849 | 7.50% | 7.74% | 0 |
| Helsinki 24.922, 60.220 | 5,323 / 7,844 | 67.86% | 67.65% | 0 |
| Helsinki 24.850, 60.207 | 2,356 / 4,280 | 55.05% | 55.10% | 2,052 |
| Amsterdam 4.900, 52.370 | 305 / 7,452 | 4.09% | 4.24% | 0 |
| Amsterdam 4.860, 52.380 | 1,554 / 7,557 | 20.56% | 20.48% | 0 |
| Amsterdam 4.830, 52.330 | 2,139 / 3,920 | 54.57% | 54.58% | 391 |

All six rows use 500 m. These are selected examples of different land
and water mixes. They are not representative city samples. The
[Helsinki](evidence/helsinki/radius-20261216.json) and
[Amsterdam](evidence/amsterdam/radius-20261216.json) receipts also
include 100 m and 250 m results.

## Grid and boundary decisions

The [recipe](recipe.json) identifies [ESA WorldCover 2021 v200](https://esa-worldcover.org/en/data-access).
The [locked captures](snapshot.lock.json) include native EPSG:4326
crops with a spacing of 1/12,000 degree. Preparation reprojects by nearest
neighbour into 10 m squares in EPSG:3067 for Helsinki and EPSG:28992 for
Amsterdam. This preserves categorical values. It does not add detail.
The preparation labels districts by the pixel centre.

1. Project the point and read the smallest aligned window enclosing
   the circle. The class and district rasters must share the grid,
   resolution, transform and zero NoData convention.
2. For the centre rule, count a cell when its centre is no farther than
   the radius. For positive overlap, use the distance to the closest
   point of its square and require strictly less than the radius.
   Tangency alone contributes no area. Both rules retain the same
   district mask, including at the municipal edge.
3. Remove unassigned cells first. Among assigned cells, remove class 0
   from valid surface and class 80 (permanent water) from valid land.
   An empty denominator gives null. A real zero remains zero. Each
   selected tree cell contributes 100 m² to `tree_class_grid_m2`,
   including a boundary cell selected by either rule. This is a sum of
   full-cell areas, never an exact fractional intersection with the disk.

## Two extraction paths

The [operation](../../urban_mcp_vegetation/radius.py) uses
[Rasterio windows](https://rasterio.readthedocs.io/en/stable/topics/windowed-rw.html),
array distances and a histogram on the aligned class and district grids.
The [reference](../../urban_mcp_vegetation/checks.py) builds explicit
points and squares, measures [GEOS distances via Shapely](https://shapely.readthedocs.io/en/stable/reference/shapely.distance.html)
and tests equality against each code separately. For each 500 m request
the second path first calls the original MIT-licensed
[GDAL MCP](https://github.com/JordanGunn/gdal-mcp/tree/418f401c7987e388eaaee6ad13289798a1ff69b6)
`raster_query` and checks its pixels, CRS and transform. The original
tool extracts a rectangle. Counting class 10 across that entire rectangle
would include cells outside the requested circle. The reference applies
the two circle masks to the returned cells.

All 18 responses were tested over stdio. The two paths share the prepared
classification and projection libraries. Agreement tests computation
only. The [synthetic contracts](../../urban_mcp_vegetation/test_contracts.py)
cover a centre exactly on the radius, a tangent square, water-only,
NoData-only and unassigned samples.

## Alternatives reviewed for [#24](https://github.com/polisplexity/urban-mcp/issues/24)

| Interface | Relevant operation | What a separate run would need |
| --- | --- | --- |
| [Orfeo ToolBox BandMath](https://www.orfeo-toolbox.org/CookBook/Applications/app_BandMath.html) | Make a binary class-10 image with a band expression. | Preserve the validity mask before turning other classes into zero. Use the same projected grid and boundary tests. |
| [Open Data Cube](https://opendatacube.readthedocs.io/en/1.8.20/api/indexed-data/generate/datacube.Datacube.load.html) | Load a measurement with a selected CRS, resolution and resampling. | An indexed product, the exact grid origin, matching validity rules and the source versions. |
| [openEO](https://openeo.org/documentation/1.0/developers/profiles/processes.html) | Filter, mask and aggregate a spatial cube. | A backend with the same collection and documented aggregation semantics. Verify process availability and terms first. |
| [PySTAC Client](https://pystac-client.readthedocs.io/en/latest/usage.html) | Find items by collection and spatial extent. | Resolve each item to a licensed raster and verify asset hashes before class extraction. |

These four alternatives were reviewed through documentation only. The
[repository registry](../../registry/tools.json) records Apache-2.0 for
OTB, Open Data Cube and the openEO client and processes. The PySTAC Client
licence detection there is inconclusive. No new library, external backend,
model or training data was used.

## Rights and further evidence

© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data
(2021) processed by ESA WorldCover consortium. CC BY 4.0. Modifications
include cropping, reprojection, circle selection and class counts.
Credit City of Helsinki Service Map for district geometry (CC BY 4.0)
and CBS Wijken en Buurten 2025 via PDOK (CC0-1.0). Retain all
[case credits and terms](LICENSE.md) when sharing the inputs. Population
plays no role in the calculation.

A new city needs licensed, versioned tiles with a known class legend
and NoData code, district polygons, a suitable metric CRS and a checked
grid alignment. Current canopy or tree inventories would require dated
local observations and an accuracy assessment. These examples include
no new agent evaluation, field calibration or independent validation.
