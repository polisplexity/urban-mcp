# When are two REDMET stations warmer or cooler than each other?

A municipal analyst can check which stations reported, compare air temperatures during the same hours and see how the difference varies through the day. This offline case covers the 2024 Mexico City metropolitan REDMET archive. It does not interpolate neighbourhood temperatures or forecast heat.

## A matched comparison

In May 2024, Merced (MER) averaged **25.48 °C** and Pedregal (PED) **22.29 °C** on the **416 of 744** calendar slots with both readings. MER was warmer in 413 pairs. Its mean excess was **3.19 °C**. The nearest-rank 10th and 90th percentiles of the differences were 2.4 and 4.0 °C. The [station inventory](https://www.aire.cdmx.gob.mx/descargas/publicaciones/informe-anual-calidad-del-aire-2023.pdf#page=185) identifies the codes. Names are for orientation only.

Only 21 days contributed pairs. MER reported 533 times and PED 616. In 200 slots only PED reported, in 117 only MER reported and in 11 neither did. Separate monthly averages would compare different sets of hours. Even a paired mean may be biased by missingness. For example, label 6 had a mean difference of 3.63 °C on 15 days and label 14 had 2.88 °C on 17 days. The days can differ.

## Run locally

1. Obtain [24REDMET.zip](https://www.aire.cdmx.gob.mx/descargas/Opendata/Bases_publicas/REDMET/24REDMET.zip) from [SEDEMA / SIMAT, REDMET hourly archives](https://www.aire.cdmx.gob.mx/redmet.php). Select 2024. Save the unopened ZIP outside version control and confirm the use terms for your application.
2. From the repository root, build the image and run the case. Replace the example absolute path with the local file. The server checks both SHA-256 values before parsing. A changed publication requires a new review.
3. For an MCP host, use the final command as the stdio process. Use absolute paths for both Compose and the archive if the host starts elsewhere. No API keys are required.

```sh
docker compose -f cases/urban-temperature/compose.yaml build stations
docker compose -f cases/urban-temperature/compose.yaml run --rm --no-deps -T stations test-synthetic
docker compose -f cases/urban-temperature/compose.yaml run --rm --no-deps -T -v "/absolute/path/24REDMET.zip:/data/24REDMET.zip:ro" stations test
docker compose -f cases/urban-temperature/compose.yaml run --rm --no-deps -T -v "/absolute/path/24REDMET.zip:/data/24REDMET.zip:ro" stations serve
```

On Windows, use a quoted volume argument such as `"D:\observations\24REDMET.zip:/data/24REDMET.zip:ro"`. The non-root service needs read access to the mounted file. It runs without network access. The image uses the repository's [pinned MCP runtime](../../adapters/land_use/runtime.lock.txt) and xlrd 2.0.2. The production command fails if the specified archive is missing or unrecognised. It never substitutes synthetic observations.

## Function matrix

| Read-only MCP tool | Example arguments | Result |
| --- | --- | --- |
| `temperature_stations` | `{"month":5}` | Expected slots, absent rows and counts for all 28 codes including zero coverage |
| `compare_station_temperatures` | `{"month":5,"left":"MER","right":"PED","hour":6}` | Paired means, signed difference, spread, counts by direction and missingness. Omit hour for the month |
| `temperature_hourly_profile` | `{"month":5,"left":"MER","right":"PED"}` | The same comparison for all 24 hour labels, including empty groups |

Month is an integer from 1 to 12. Choose distinct published codes. The optional hour is a source label from 1 to 24. With zero pairs, counts remain available and estimates are null. No paths, URLs or spreadsheet expressions are accepted as tool inputs.

## Source and preparation

SEDEMA / SIMAT, Red de Meteorología y Radiación Solar, 2024, obtained 17 December 2026. The [publisher's guide](https://www.aire.cdmx.gob.mx/descargas/datos/excel/REDMETxls.pdf) defines TMP in degrees Celsius, hourly labels and the missing code. The [daily city dataset](https://datos.cdmx.gob.mx/dataset/redmet) is marked CC BY 4.0 and lacks station-hour pairs. Its linked directory returned HTTP 403 during preparation. The hourly form provided the individual annual ZIP. No separate grant to redistribute that ZIP was established here. The repository contains code, an invented fixture and aggregate checks only. Keep publisher attribution and verify redistribution rights before sharing input files.

| Asset | Bytes | SHA-256 |
| --- | ---: | --- |
| 24REDMET.zip | 1,681,298 | `6a8047004fdc9a9d52f5556e463dd821135b80ebdde3a4a15901109ca9e23031` |
| 2024TMP.xls | 2,217,984 | `e74aa1fa50a0a0ea8c44cf0e402cf8473ab00f7c1df9fe0fcc3c34750d990f69` |

- Read only the `tmp` sheet. Check the 1900 date system, columns and record count. Keep the FECHA and HORA pair as printed, including 24 on the source date. No timezone, start/end convention or UTC conversion is assumed. There is no spatial join or CRS.
- Of 8,784 calendar slots, eight rows are absent. They are January 17 at 19, April 6 at 24 and April 7 at 2 through 7. Keep these separate from -99 cells. Only 23 of 28 columns have any usable values. A reported zero is a valid temperature.
- Convert observed values to integer tenths. Reject duplicates, invalid dates, unexpected precision and nonnumeric cells. For each matched slot compute left minus right, then give every pair equal weight. Each percentile takes the sorted observation at rank `ceil(n × p / 100)`. Spread describes observations. Serial correlation, sensor uncertainty and data gaps preclude interpreting this range as a confidence interval.

## Why this binding?

| Candidate | Useful operation | Decision for this case |
| --- | --- | --- |
| [aire.zmvm](https://rdrr.io/cran/aire.zmvm/man/download_meteorological.html) | Retrieve meteorological archives by year in R | Useful acquisition alternative. Here the operator supplies a frozen local file and replay requires no download |
| [Excel MCP](https://github.com/haris-musa/excel-mcp-server) | General workbook access and authoring | A cell range alone does not enforce matched timestamps, source integrity or missingness rules |
| [xlrd](https://xlrd.readthedocs.io/en/latest/) | Read legacy XLS from bytes | Reuse the parser and expose three restricted operations through the Python MCP SDK |
| [Urban Weather Generator](https://github.com/ladybug-tools/uwg) | Model urban weather using a reference weather file and urban parameters | A simulation would require additional forcing and urban morphology inputs |
| [SOLWEIG](https://github.com/UMEP-dev/solweig) | Model radiation and thermal exposure | A different quantity requiring surface geometry and forcing. Two air thermometers cannot supply it |

These alternatives were reviewed for scope. Only the selected binding was exercised. For another municipality, obtain redistribution terms, stable identifiers, observation height and siting history, timestamps and time convention, units, missing flags, completeness and QA records. Build a separate source contract and rerun paired checks. For urban heat island attribution, also justify reference sites, elevation, land cover and weather controls. The comparison alone does not establish a cause, a health threshold or conditions between stations.

## Evidence

The [real stdio check](evidence/stdio.json) compares the native reader and calculations with a separate server process. It covers every month in the catalog, MER against the other 27 columns in May, every hour of MER versus PED, missing data, invalid requests and recovery. The [synthetic check](evidence/synthetic.json) uses three invented codes, cases of missing cells and sparse rows. CI replays this fixture with the same protocol and checks [contracts](../../tests/test_urban_temperature.py) without the municipal file. Separate model-host trials, sensor calibration and [independent qualification](../../docs/product-qualification.md) remain open.
