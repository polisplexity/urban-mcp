# Which districts overlap a proposed study area?

A 4 km by 3 km window in central Amsterdam overlaps 29 statistical
districts. Seven fit entirely inside it. A window of the same dimensions
in central Helsinki overlaps five districts, all partially. These counts
describe the two chosen rectangles and boundary systems. They do not rank
the cities or estimate the population within the rectangles.

## Try a window

Follow the [two-city snapshot setup](README.md#reproduce-without-an-agent-account)
and prepare the selected city. Call [`query_district_window`](../../urban_mcp_vegetation/server.py)
on the vegetation server. Use local projected metres in west, south, east,
north order. These two requests reproduce the centre examples.

```json
{"city":"amsterdam","crs":"EPSG:28992","bounds":[119800,485500,123800,488500],"limit":4}
```

```json
{"city":"helsinki","crs":"EPSG:3067","bounds":[383700,6670600,387700,6673600],"limit":4}
```

For each query, request the next page by passing the returned
`next_offset` as `offset` with the other arguments unchanged. Stop at
null. Amsterdam needs eight pages at this limit and Helsinki needs two.
Each page repeats the window totals. Count those totals only once.
Districts appear in ascending source ID order. Use a returned ID with
[`vegetation_patch_profile`](patches.md) to inspect the **whole** district.

| Captured extent | Positive-area matches | Whole districts | Covered area in km² |
| --- | ---: | ---: | ---: |
| [Amsterdam centre](evidence/amsterdam/district-windows-20261216.json) | 29 | 7 | 12.000 |
| Amsterdam eastern edge | 6 | 0 | 42.969 of 100 |
| Amsterdam enclosing window | 111 | 111 | 243.652 |
| [Helsinki centre](evidence/helsinki/district-windows-20261216.json) | 5 | 0 | 12.000 |
| Helsinki western edge | 7 | 0 | 26.072 of 100 |
| Helsinki enclosing window | 34 | 34 | 715.035 |

Both exterior examples have zero matches and one square kilometre outside
all supplied polygons. A correctly labelled rectangle can fall outside
the city. Check axis order and units before interpreting an empty page.

The [implementation](../../urban_mcp_vegetation/districts.py) intersects
each polygon with the rectangle. Edge-only contact contributes no area.
`share_of_district` divides the intersection area by the entire district
area. The union of clipped shapes gives `covered_m2`, including water,
without double-counting any overlap. Reported decimal places support
replay, not cadastral precision. Each side must span 1 to 100,000 m.
Page limits range from 1 to 25, with a default of 10.

## Source requests and completeness

The [recipe](recipe.json), [acquisition code](../../urban_mcp_vegetation/data.py)
and [snapshot locks](snapshot.lock.json) identify the assets acquired on
10 November 2026. The two linked receipts preserve exact URLs, archive
and response digests, query bounds, page offsets and ordered result hashes.

- **Amsterdam.** [CBS via PDOK](https://www.pdok.nl/ogc-webservices/-/article/cbs-wijken-en-buurten)
  supplies Wijken en Buurten 2025. WFS 2.0.0 `GetFeature` requests
  `wijkenbuurten:wijken`, municipality GM0363, JSON and EPSG:28992.
  The response declares that CRS and matches 111 unique districts.
  The request cap is 1,000. The reader rejects a count at the cap,
  a continuation link, inconsistent totals, wrong year or wrong municipality.
  Neither city required multiple provider pages. Only the local MCP
  pagination was exercised across multiple pages.
- **Helsinki.** [City of Helsinki Service Map](https://servicemap.hel.fi)
  returns a single district page with 34 unique IDs, WGS84 boundaries
  and no next or previous page. The preparation transforms them to
  EPSG:3067 and joins district IDs to the separate PxWeb population table.
- **Binding.** Require the locked manifest, recorded request, response
  digest, complete source ID set and verified metric layer. The shared
  preparation normalizes both sources to a WGS84 GeoJSON and creates
  a metric GeoPackage. This query reads the district geometry directly.
  It does not count land-cover pixels or assign residents to subareas.

[Source rights](LICENSE.md) apply separately. CBS Wijken en Buurten
2025 via PDOK is CC0-1.0. Helsinki Service Map and the City of Helsinki,
Urban Research and Statistics / Statistics Finland counts are CC BY 4.0.
Changes include projection, clipping, area calculations and sorting.
Amsterdam's 1 January 2025 population counts are rounded to multiples of
five. Helsinki's counts refer to 31 December 2025. Missing population,
including Groot water, stays null. A new municipality needs a licensed
versioned district layer, stable codes, CRS and axis convention, verified
pagination and a dated population join. Estimating people in a partial
district requires finer observations and a separate reviewed method.

## Comparing service options for [#30](https://github.com/polisplexity/urban-mcp/issues/30)

| Interface | Relevant operation | Decision for this replay |
| --- | --- | --- |
| [GeoServer](https://docs.geoserver.org/stable/en/user/services/wfs/reference/) | WFS `GetFeature`, feature type, count and CRS | Reuse the captured provider request. The protocol alone cannot identify its backend. |
| [MapServer](https://mapserver.github.io/MapServer-documentation/ogc/wfs_server.html) | WFS layer with count and start index | A separate deployment would require layer configuration, stable IDs and a test spanning provider pages. |
| [pygeoapi](https://docs.pygeoapi.io/en/0.21.0/data-publishing/ogcapi-features.html) | Publish a feature collection via OGC API – Features | Would require collection, provider, CRS and continuation bindings separate from WFS. |
| [CKAN](https://docs.ckan.org/en/latest/api/) | Search dataset packages and resources | Resolve each resource to specific bytes before testing coverage. |
| [GeoNetwork](https://docs.geonetwork-opensource.org/4.4/api/) | Search catalogue records | Follow a service link and verify the layer, capture date and response. |
| [GeoNode](https://docs.geonode.org/en/5.1.x/development/api/) | Locate portal resources and datasets | Confirm access and distribution rights for the chosen resource. |

These six comparisons use documentation only. No server code was copied,
deployed or certified. The [repository registry](../../registry/tools.json)
records MIT for pygeoapi and GPL-2.0 for GeoNetwork. Its licence detection
for the other four is inconclusive. Check the exact software revision and
data rights before reuse.

## Reproduced comparisons and one recovered failure

The [stdio suite](../../urban_mcp_vegetation/checks.py) verifies ordered
IDs, areas, fractions, complete versus partial coverage, population and
the uncovered remainder for every page. A native reference starts from
the original features, follows the recorded CRS transformations and
subtracts the area outside the rectangle. The existing MIT-licensed
[GDAL MCP](https://github.com/JordanGunn/gdal-mcp/tree/418f401c7987e388eaaee6ad13289798a1ff69b6)
`vector_clip` supplies a separate comparison for the centre window.

The first Amsterdam comparison failed at 0.01 m² tolerance. The earlier
reprojection test had exported the prepared metric layer back to WGS84
and projected it again. This extra round trip changed one clipped area
by 0.605 m². All 29 IDs agreed. Comparing each clip against its own
input, then clipping the prepared layer directly, passed at the original
tolerance. Both paths remain in the suite. The fixture records the maximum
change and the count above tolerance. No agent runs, field calibration
or independent reproduction took place for this query.
