# Where is mapped vegetation least prevalent?

Use the [vegetation server](README.md) to export a printable district map and a three-dimensional KML layer, or read a zone value at a longitude and latitude. Both formats use the same historical observation. The map encodes a **percentage of valid land pixels in the entire zone**. A tall shape represents a large share, regardless of the physical height of anything on the ground.

## Run an example

Build the vegetation image and restore the [locked city inputs](snapshot.lock.json) following the [case guide](README.md). On the same server, use `prepare_vegetation_data` with `{"city":"helsinki"}` before either operation. Use `amsterdam` for the second city.

| [MCP operation](../../urban_mcp_vegetation/server.py) | Example input | Result |
|---|---|---|
| `vegetation_map_at_point` | `{"city":"helsinki","longitude":24.9414,"latitude":60.1719,"metric":"vegetation"}` | Returns the name, identifier, counts, share, colour and display height for every covering zone. Shared edges can have multiple matches. Outside points have none. |
| `export_vegetation_atlas` | `{"city":"amsterdam","run_id":"district-atlas","metric":"tree"}` | Runs a new native analysis and writes two maps and a JSON legend. Use a fresh ID. A repeat is rejected to preserve evidence. |

Choose `vegetation` for codes 10, 20, 30, 40, 90, 95 and 100 including cropland, or `tree` for code 10 alone. Both tools default to vegetation. Longitude comes first in WGS84 degrees. A point selects districts. Reading the ground cover directly under the point requires a different operation.

The export receipt gives the container directory, file sizes and SHA-256 digests. Look inside `results/<city>/<run_id>/` on the mounted volume. Open `atlas.svg` in a browser or print it. Load `atlas.kml` in a KML reader that supports polygon extrusion, then tilt the view. Retain `atlas.json` with either file for attribution, legend counts, input hashes and class codes. The directory also contains the standard analysis outputs. Their 20% exploratory flag always refers to broad vegetation, even for a tree-class map.

## Interpretation and checks

| Valid land share | SVG fill | Helsinki zones · vegetation | Amsterdam zones · vegetation |
|---|---|---:|---:|
| 0% to below 20% | `#f5d49b` | 2 | 26 |
| 20% to below 40% | `#c2dbae` | 4 | 39 |
| 40% to below 60% | `#72ba99` | 12 | 28 |
| 60% to below 80% | `#27877e` | 13 | 13 |
| 80% through 100% | `#104e56` | 3 | 5 |
| No valid land | `#c8cbd2` | 0 | 0 |

For the [Helsinki example](evidence/helsinki/atlas-20261217.json), Vironniemi has 3,794 qualifying pixels among 20,425 valid land pixels (18.58%). At 4.8936° E, 52.3731° N in [Amsterdam](evidence/amsterdam/atlas-20261217.json), Burgwallen-Oude Zijde has 74 of 3,972 (1.86%). These percentages describe the mapped districts in an annual 2021 classification. The districts differ in size and water content. A small land denominator can magnify the effect of a few pixels.

The [implementation](../../urban_mcp_vegetation/atlas.py) verifies the city binding and prepared files. It uses the [native grid counts](../../urban_mcp_vegetation/engine.py) and excludes NoData 0 and permanent water 80. Pixel centres on the 10 m grid determine assignment. Exact counts determine the band before rounding. An empty land denominator gets a separate grey symbol and null values.

- **SVG** projects full polygon rings in EPSG:3067 or EPSG:28992 into a uniform drawing scale. Grid north is up. The even-odd fill rule preserves holes. Each zone carries an ID and both counts. Use the 5 km bar to read distances.
- **KML** uses GeoPandas and the GDAL KML driver for WGS84 rings. The adapter preserves multipart polygons, applies [KML winding, colour and altitude rules](https://developers.google.com/kml/documentation/kmlreference) and adds counts. A percentage point becomes 20 display metres relative to ground. At 100% the extrusion reaches 2,000 display metres. Terrain, perspective and occlusion can change apparent heights. Use the flat map or numeric fields to compare close values.

The [stdio checks](../../urban_mcp_vegetation/checks.py) compare native and remote bytes for both metrics, decode SVG paths back into projected coordinates within 1 mm of the source vertices, and compare exported geometry with the pinned original `vector_convert` KML result. They also verify every symbol against counts checked by separate polygon windows. These tolerances test serialization only. [Synthetic cases](../../urban_mcp_vegetation/test_contracts.py) cover equality at breakpoints, missing land, holes and multipart geometry. CI compares the city receipts. No particular 3D viewer, agent response or independent third-city reproduction is certified.

## Choosing an export path

The [original GDAL MCP](upstream-audit.md) already converts vector geometry to KML. Its plain conversion does not specify the municipal denominator, class colours or meaning of height. The existing `render_vegetation_map` PNG shows individual land-cover classes. The new files instead encode whole-zone shares, so identical colours across those products need not mean the same thing.

[CesiumJS KmlDataSource](https://cesium.com/learn/cesiumjs/ref-doc/KmlDataSource.html) can load KML but documents incomplete support. [deck.gl PolygonLayer](https://deck.gl/docs/api-reference/layers/polygon-layer) offers direct polygon extrusion. [MapLibre GL JS](https://maplibre.org/maplibre-gl-js/docs/examples/display-buildings-in-3d/) supports styled extrusion layers. The latter two require a web application and bindings for values, styles and credits. The [registry](../../registry/tools.json) records Apache-2.0 for CesiumJS, MIT for deck.gl and an unresolved license indication for the reviewed MapLibre entry. These are documentation comparisons. This export bundles none of their code, map tiles or services.

## Data and reuse

[Source rights](LICENSE.md) apply separately. © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium. WorldCover v200 is reprojected, aggregated and displayed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Preserve City of Helsinki Service Map attribution under CC BY 4.0 and CBS Wijken en Buurten 2025 via PDOK under CC0. The [recipe](recipe.json) specifies source endpoints, class definitions and projections. The map receipt identifies the boundary capture separately from the raster year.

For another municipality obtain dated, licensed boundaries with stable IDs, a verified land-cover grid, explicit class and missing-data rules and a suitable metric CRS. Review edge assignments and compare both exports with original geometry. The two current bindings do not accept arbitrary uploads. Newer boundaries, local field observations and independently reviewed evidence remain necessary for stronger claims about current conditions.
