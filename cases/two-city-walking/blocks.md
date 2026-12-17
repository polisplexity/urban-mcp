# Measure a block or explore possible street blocks

A municipal analyst can measure a boundary they already have, or inspect where mapped streets form closed outlines. These are separate read-only operations on the walking server. Only the second needs a city snapshot.

## Measure one boundary

Build the walking image as described in the [case guide](README.md). Use the following command as a stdio MCP server in a client with the repository as working directory. It runs offline.

```sh
docker compose --profile walking run --rm -T walking serve
```

Call `block_shape_metrics` with the coordinates of a GeoJSON Polygon. This example is a **synthetic** rectangle near the central meridian of UTM zone 14N.

```json
{
  "rings": [[[-99,20.8],[-98.999,20.8],[-98.999,20.801],[-99,20.801],[-99,20.8]]],
  "repair": false
}
```

The example returns 11,517.03 m², 429.47 m and 0.78466 compactness in EPSG:32614. It works without mounted city inputs.

Use WGS84 longitude then latitude, with the exterior first and a separate ring for each hole. Repeat the first position at the end of each ring. Use at most 16 rings and 256 positions in total. Only 2D coordinates between 80° S and 84° N are supported. The operator must confirm source CRS, date, rights, intended perimeter and any exclusions. Supply only data the client may process. There is no address lookup.

The server chooses a six-degree UTM zone and hemisphere from the bounding box midpoint. It returns the EPSG code. A projected bounding diagonal over 5 km or an antimeridian crossing fails. Segments are straight in the projected CRS. Use the applicable local survey CRS and standards for legal measurements.

- **Area** in m² deducts holes. **Perimeter** in metres adds every hole boundary.
- **Compactness** equals `4πA / P²`. The denominator uses the square of the entire boundary length. A circle scores 1 and a square scores π/4. A 100 m square with a central 20 m square removed has 9,600 m², 480 m of boundary and a score of π/6. A low score can reflect holes or an elongated outline.
- **Invalid geometry** fails by default. Review the boundary first. With `repair=true`, [GEOS linework repair through Shapely](https://shapely.readthedocs.io/en/stable/reference/shapely.make_valid.html) may change its meaning. Check the problem, method, parts and holes. The crossed 100 m square in the [protocol tests](../../urban_mcp_walking/checks.py) produces two triangular parts with 5,000 m² combined. One score uses their combined area and total perimeter. Empty, collapsed and mixed-dimensional results fail.

## Explore the two street networks

Restore one [locked snapshot](snapshot.lock.json) with the [case instructions](README.md). Call `walking_block_shapes` with `{"city":"helsinki","limit":5}` or substitute `amsterdam`. The response has summary statistics over all retained faces, plus the largest 1 to 15 in descending area order with a point inside each. Ranks belong to this snapshot only.

| Central study area | Unique segments in buffered graph after filtering | Closed faces | Complete faces within 2 km | Median area (m²) | Median compactness |
|---|---:|---:|---:|---:|---:|
| [Helsinki · EPSG:3067](evidence/helsinki/block-shapes-20261216.json) | 19,957 | 594 | 281 | 2,460.13 | 0.59058 |
| [Amsterdam · EPSG:28992](evidence/amsterdam/block-shapes-20261216.json) | 36,259 | 2,549 | 665 | 5,236.04 | 0.62588 |

The [binding](../../urban_mcp_walking/blocks.py) loads the verified unsimplified OSMnx walking graph from the 2 km study disk plus a 2 km buffer. It selects living streets, pedestrian streets, primary, residential, secondary, tertiary and unclassified streets. It excludes tagged bridges, tunnels and nonzero layers where those attributes survive acquisition. Missing grade information remains unknown. Opposite directions sharing node pairs count once. The implementation projects nodes with the [city recipe](recipe.json), splits lines at planar intersections and [polygonizes](https://shapely.readthedocs.io/en/stable/reference/shapely.polygonize.html) the linework. A face must fit entirely inside the study disk. Cutting faces at the circle would create artificial boundaries.

Each retained face has equal weight. Small slivers and traffic islands remain in the distribution. Large faces near the edge are more likely to be excluded. Canals, missing streets, grade separation and divided roads can materially change the result. The table describes these network extracts only. Before using it for planning, compare against dated municipal block polygons, street widths and crossing levels. The operation establishes neither cadastral boundaries nor development density, land use or access.

## Choice of operation and evidence

- The [audited OSMnx MCP](upstream-audit.md) provides graph operations. Its reviewed revision lacks redistribution permission. The existing MIT adapter calls the [OSMnx Python API](https://osmnx.readthedocs.io/en/latest/user-reference.html) and Shapely directly. No third-party MCP source was copied.
- [PySAL ESDA](https://pysal.org/esda/stable/api.html) defines the same isoperimetric quotient. The installed geometry stack already supplies projected area and length. [Momepy square compactness](https://docs.momepy.org/stable/api/momepy.square_compactness.html) uses `16A / P²`, with a different normalization. Its [tessellation approach](https://docs.momepy.org/dev/user_guide/elements/blocks.html) would need additional building inputs for a different block definition. Both libraries have BSD-3-Clause detections in the [research register](../../registry/tools.json). Neither was installed or qualified here.
- Run `docker compose --profile walking run --rm walking test --city helsinki` and repeat for Amsterdam after restoring each snapshot. The test compares stdio and native results and checks area and perimeter independently by coordinate sums on the same faces. See the [synthetic edge cases](../../urban_mcp_walking/test_contracts.py). The local `evidence/<city>/block-map.json` contains rings relative to the projected study centre, rounded to centimetres for display. The smaller `block-shapes.json` is compared in CI.
- Street inputs and derived city data retain [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright) under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Keep attribution and applicable database obligations on reuse. Synthetic geometry is separate. Computational checks do not establish municipal accuracy, calibration, host acceptance or [independent third-city qualification](../../docs/product-qualification.md).
