# Historical shaking at Mexico City Metro stops

Which line stops fall at or above a selected modelled intensity for the **19 September 2017** earthquake? This offline case combines a USGS ShakeMap Atlas grid with line-stop points from Mexico City's public transport inventory. It also accepts batches of coordinates within the Valley of Mexico crop.

**Use the result to inspect a historical overlay.** It cannot identify damaged structures, measure shaking inside a station, estimate casualties, rate safety or predict a future earthquake. Modified Mercalli intensity (MMI) varies by location. The earthquake magnitude of 7.1 is an event property on a different scale.

## Example at MMI 7

All 195 line-stop records have a grid match. **18 of 195 (9.23%)** meet or exceed MMI 7 at the nearest node, including **11 of 20** on line 12. Transfers count once for each line-specific identifier. The inventory lists Pantitlán four times. Neither distinct station complexes nor riders are counted.

The choice of node matters. At 21 of the 195 locations, the enclosing nodes fall on both sides of the cutoff. Eight of those locations are among the 18 matches. This is a spatial sensitivity check, not a confidence interval. Lowering the descriptive cutoff to 6.5 gives 137 matches. No cutoff carries an engineering or operational recommendation.

## Run from the repository root

```sh
docker compose -f cases/shaking-exposure/compose.yaml build exposure
docker compose -f cases/shaking-exposure/compose.yaml run --rm --no-deps -T exposure test
docker compose -f cases/shaking-exposure/compose.yaml run --rm --no-deps -T exposure serve
```

For an MCP client, use the last command as its stdio process with an absolute path to the Compose file. The image includes the two small extracts and their [credits and license notice](ATTRIBUTION.md). It uses the [pinned SDK dependencies](../../adapters/land_use/runtime.lock.txt), no operator mounts, no API keys and no runtime network. Source checks run before serving. Build the image again after changes.

| Read-only tool | Arguments | Returned information |
| --- | --- | --- |
| `metro_shaking_summary` | `{"threshold":7}` | All 12 lines and system totals, covered, unknown, at or above, below, share and sensitivity counts |
| `metro_shaking_stations` | `{"line":"12","threshold":7}` | Every line stop, including those below the cutoff, with code, name, coordinates, chosen grid node, MMI and local range |
| `shaking_at_points` | `{"coordinates":[[-99.0142,19.2860],[-100,19]],"threshold":7}` | Ordered samples for one to 50 WGS84 longitude/latitude pairs. The second example point is outside the crop and has null MMI |

Supply the cutoff explicitly as a number from 1 to 10. Use exact line codes, including leading zeros. Point indices start at zero. Repeated points count separately. Provide only locations you are authorised to process. Host logging and data retention are outside the server's control.

## Data and binding

The [event feed](https://earthquake.usgs.gov/earthquakes/feed/v1.0/detail/us2000ar20.geojson) lists multiple solutions. We selected the **atlas** contributor for the historical event at 18:14:38 UTC, automatic version 1, processed 5 June 2020. The [USGS ShakeMap product guide](https://ghsc.code-pages.usgs.gov/esi/shakemap/docs2020/manual4_0/ug_products.html) describes the gridded product. The [Metro KMZ resource](https://datos.cdmx.gob.mx/dataset/lineas-y-estaciones-del-metro) was updated on 28 August 2026. Its publication date does not establish station locations, operations or occupancy on the event date. The inventory includes stops in the State of Mexico. No administrative boundary filter was applied.

| Publisher file, accessed 17 December 2026 | Bytes | SHA-256 |
| --- | ---: | --- |
| [USGS Atlas grid.xml](https://earthquake.usgs.gov/product/shakemap/us2000ar20/atlas/1594399976203/download/grid.xml) | 23,593,780 | `0f8071cb0e110390aab113a864e325e6b2fae54191e1e2a1b7a63b71249b2f03` |
| [SEMOVI station and line KMZ bundle](https://datos.cdmx.gob.mx/dataset/1b014317-ddb1-46c7-ac79-7330c652abe3/resource/b9b61c06-8325-4df1-85c6-10c3aa7af1ac/download/b9b61c06-8325-4df1-85c6-10c3aa7af1ac.zip) | 50,897 | `00df55afef5ab3c9738c6d1f4b751bfd2e6856f99f5c096cadcb0a67a85401ab` |

To reproduce the extracts, obtain both files, save the outer station ZIP as `metro-kmz.zip` and choose a fresh output directory. Run the following with Python 3.12. Verify the two output hashes against the [stdio receipt](evidence/stdio.json). Different source bytes require a new review.

```sh
python -m urban_mcp_shaking.prepare grid.xml metro-kmz.zip .urban-mcp/rebuilt-shaking
```

1. Verify sizes and hashes before reading either document. From 416,875 nodes retain 7,735 within longitude −99.50 to −98.80 and latitude 19.00 to 19.75 inclusive. Store MMI as integer tenths. Use the actual 85 longitudes and 91 latitudes because repeated addition of the rounded nominal 0.0083° step would shift the grid.
2. Read `STC_Metro_estaciones.kmz` and its `doc.kml` from the ZIP in memory. Keep CVE_EST, LINEA, EST, NOMBRE and point longitude/latitude. Check all 195 line-stop IDs. Treat the grid's decimal degrees and KML as WGS84 longitude then latitude. No reprojection, route geometry, averaging or name-based merging is used.
3. Select the nearest coordinate on each printed axis. Break an exact midpoint tie toward the smaller coordinate. Report the minimum and maximum of the enclosing four nodes, two on an axis or one for an exact node. Mark a crossing when the minimum is below the cutoff and the maximum is at or above it.
4. Unknown points stay in the total but out of the covered denominator. With no coverage the percentage is null. The complete crop contains no internal missing nodes. The server rejects changes to its extracts. No inference is made for areas without input points or outside this window.

## Choice of operation

| Alternative | Relevant capability and limit for this task |
| --- | --- |
| [CLIMADA Core](https://climada-python.readthedocs.io/en/stable/user-guide/climada_engine_Impact.html) and [Petals](https://github.com/CLIMADA-project/climada_petals) | Core assigns exposure to hazard centroids. Petals extends the hazard and application catalog. A loss analysis would require an applicable impact function, exposure values and compatible intensity units |
| [OpenQuake Engine](https://docs.openquake.org/oq-engine/3.22/manual/user-guide/workflows/scenario-hazard.html) | Scenario hazard uses rupture, site and shaking assumptions. Here a single published historical intensity surface is already available. No scenario ensemble or fragility calculation is justified |
| [GDAL MCP](https://github.com/JordanGunn/gdal-mcp) | General raster and vector operations could support exploration after conversion. This case needs the printed axes, local node ranges, a transfer rule and explicit unknown counts |

The [registry](../../registry/tools.json) records GPL-3.0 for the two CLIMADA packages, AGPL-3.0 for OpenQuake and MIT for GDAL MCP. These were scope comparisons only. No code from those candidates is included or qualified. The selected implementation reads the original XML and KML with Python's standard library, then exposes a bounded point lookup through the MCP SDK. It does not reimplement a shaking or loss model.

For different assets inside the crop, supply authorised WGS84 points, keep stable IDs alongside batch indices and state the inventory date. A new area or event needs a reviewed map and coverage contract. Loss or operational analysis also requires event-time inventories, asset typology, vulnerability and independent observations. No such inputs are inferred here.

## Evidence

[Native and stdio checks](evidence/stdio.json) exercise every line, point parity across 195 stops, mixed coverage, endpoints, invalid inputs and recovery. [Offline tests](../../tests/test_shaking.py) include an invented two-by-two grid and source rejection. CI rebuilds the image and compares the actual response with the receipt. This verifies the historical computation. Calibration, host-agent evaluation and [independent qualification](../../docs/product-qualification.md) remain open.
