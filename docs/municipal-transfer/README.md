# Transfer a school and library study

Can a municipality use its own AI client to count library registrations, compare straight-line and walking access, and summarize mapped cover? This walkthrough uses the installed launcher over MCP stdio. It runs two projects in a new directory. It needs no provider credentials or external data calls.

## Run the public example

Use a checkout of this revision, Python 3.11+ with the [launcher geo dependencies](../../launcher/README.md#set-a-study-area), and an installed launcher with the same extra. Prepare the [local walking runtime](../../launcher/README.md#run-a-project-walking-study) and Docker image first. Set `RUNTIME` to that runtime directory and `OUTPUT` to a new private directory. From the checkout root in a POSIX shell, run

```sh
python tools/check_municipal_transfer.py "$(command -v urban-mcp)" "$RUNTIME" "$OUTPUT"
```

For PowerShell use `python tools/check_municipal_transfer.py (Get-Command urban-mcp).Source $env:RUNTIME $env:OUTPUT`. The [runner](../../tools/check_municipal_transfer.py) acts as a client. No launcher upgrade or new tool name is required.

* [Synthetic island](island.json), fixture-02, uses two disconnected graph components. Three school records occupy two locations. One origin cannot reach the library. Closing a used link removes both remaining routes.
* [Synthetic grid](fixture.json), fixture-01, uses the [existing grid](../../cases/two-city-walking/fixtures/synthetic-grid/). All three origins have routes. The closure takes two beyond 1,200 m without disconnecting them.

Both examples use invented dates and distances, one library of unknown access and a tiny categorical grid. Neither supplies population. The synthetic inputs are MIT-licensed. The two study codes, boundaries, graphs and locks must differ. The final `portable/receipt.json` appears only after both runs succeed. Reopen each area's `inputs.json`, `report.json`, `service_inventory.csv` and `nearest_service.csv` from the portable directory. Verify their SHA-256 values against the receipt after transfer. Keep the projects directory for the local route artifacts. Check permissions before sharing even an export, which includes registration IDs.

## Repeat with León or another reviewed package

Set `PILOT` to the private December archive root and choose a fresh output directory. The [León manifest](leon.json) pins the prepared files. The checkout does not distribute the archive. Reacquiring changing directories will generally produce different hashes.

```sh
python tools/check_municipal_transfer.py "$(command -v urban-mcp)" "$RUNTIME" "$OUTPUT" \
  --first docs/municipal-transfer/leon.json "$PILOT"
```

To replace the second area, add `--second "$OTHER_MANIFEST" "$OTHER_ROOT"`. For another compatible Mexican municipal package, copy the manifest outside Git. Change the name, code, sources, dates, terms, boundary filename and SHA-256 values after review. Remove the entire `expected` block for a new exploratory run. Keep the original references unchanged. Review new counts and hashes before adopting them as a baseline. The adapter accepts these specific local inputs.

| Prepared input under the package root | Scope and checks |
| --- | --- |
| `inputs/leon.geojson` or declared basename | One INEGI municipality polygon or multipolygon with geographic CRS metadata, matching `cvegeo` and optional `pob_total`. Transform Mexico ITRF2008 (EPSG:6365) to WGS84 using longitude first, with ballpark operations disabled. |
| `inputs/denue.json` | Municipality-filtered array with string `CVE_MUN`, `ID`, `CODIGO_ACT`, `LONGITUD`, `LATITUD`. Review the state before filtering by municipal suffix. Select primary schools 611121 and 611122. |
| `inputs/libraries.geojson` | WGS84 points with `id` and optional `access`. Retain unknown access and shared coordinates. Use stable, distinct IDs within each category. |
| `inputs/landcover.tif` | Single north-up byte band, NoData 0, supported WorldCover classes 10, 20, 30, 40, 50, 60 and 80. Split into native windows up to 2,048 × 2,048 without resampling. Skip all-NoData windows. Missing counts refer only to processed windows. |
| `primary/` | The [five-file walking package](../../cases/two-city-walking/local-case.md) with a local metric UTM analysis CRS. Verify the city ID, case lock, feature coordinates and registrations. Require a usable link for the hypothetical closure. |

For other schemas or national sources, map the inputs explicitly in your client. Check rights, CRS, dates, geographical coverage and missing records before running. An identical hash checks bytes, not the accuracy or completeness of the underlying source.

## Ask a connected AI client

1. Create and select a separate project with `create_project` and `select_project`. Supply the reviewed municipal polygon to `set_study_area`. Keep the returned study hash for the walking binding.
2. Use `import_dataset` for the polygon, schools and libraries. Call `service_inventory` with the library ID and access fields. Use `nearest_service` with all registered libraries and the local UTM CRS. Read the full CSV exports. Straight-line distance does not account for street barriers.
3. Stage the locked walking package and [binding](../../launcher/README.md#run-a-project-walking-study). Call `project_walking_preflight`, run `project_walking_accessibility` before and after closing the suggested link, then call `project_walking_compare`. Report snap rejections, unreachable origins and threshold crossings separately.
4. Use `import_raster` and `land_cover` with categorical semantics, explicit classes and observation year. Sum the cell counts from disjoint windows, retaining water as its own class. Report the municipal and central results separately.

## December comparison for León, Guanajuato (11020)

The 17 December pilot used code `3a8a915`. The primary-school run is the reference. An earlier exploration with other education categories has a different denominator.

| Scope | December baseline and replay |
| --- | --- |
| Municipality | 403 primary registrations from 1,240 education rows. There are 333 exact locations, including 68 shared by multiple registrations. All 403 matched a nearest registration. Distance differences from the rounded pilot table were below 0.05 m. All 24 libraries have unknown access. |
| Central walking | 2 km core and 1.5 km additional buffer, 150 m snap limit. Of 52 origins, 50 have routes and 25 are within 1,200 m. All seven candidate libraries lack confirmed access. Two unreachable origins share a node on a 27-node component, separate from the 21,340-node main component in the archived diagnostic. Neither failed the snap limit. |
| Hypothetical closure | Ten origins changed, none lost a route and 25 remained within the threshold. Both complete accessibility CSV files match the pilot SHA-256 values in the manifest. |
| Municipal cover | Eight nonempty tiles reproduce all seven counts and 12,228,308 valid 10 m cells, including 910,271 tree and 60,017 permanent water cells. This is mapped cover for 2021. |

The replay adds separate project bindings, full tabular exports and a second-area check. It preserves the original observation dates. The census denominator is from 2020, the boundary from December 2025 and DENUE from November 2026. The SIC entries have 2022 update dates and were retrieved in December 2026. The walking graph is from December 2026. These layers cannot establish present-day access, legal land use, calibration or field validation. The second area here is synthetic. Independent third-city review remains open.

Sources and rights apply separately. [INEGI](https://www.inegi.org.mx/inegi/terminos.html) supplied the Marco Geoestadístico, census and DENUE. The [Secretaría de Cultura SIC directory](https://sic.cultura.gob.mx/opendata/d/11_rnbp_directorio.csv) requires review before redistribution. Streets and derived routes © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0. [ESA WorldCover 2021 v200](https://doi.org/10.5281/zenodo.7254221) © ESA WorldCover project 2021, CC BY 4.0. Contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium. The pilot clipped and reprojected the raster.
