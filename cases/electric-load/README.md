# When do several buildings draw the most power together?

Use aligned import profiles to compare the largest simultaneous demand with the sum of the individual peaks. The public case covers a warehouse, a craft business, a research institute and a school in Konstanz, Germany, in September 2016. A separate tool accepts short batches of operator data.

**The four sites form an analytical group.** There is no evidence that they share a feeder. A coincident peak cannot establish capacity, spare headroom, losses, energy savings or a safe operating limit. These are grid imports. Behind-the-meter production and storage can make consumption inside the building different.

## Result and coverage

The highest common hourly mean was **282.870 kW** at the 12 September 12:00 UTC bucket. The institute contributed 194.250 kW, the warehouse 87.180 kW, the school 1.440 kW and the craft business zero. The individual peaks occurred at different times.

| September 2016 UTC | Common hours | Energy over included hours | Joint peak | Sum of peaks | Coincidence factor |
| --- | ---: | ---: | ---: | ---: | ---: |
| Exclude flagged differences | 640 of 720 | 85,134.285 kWh | 282.870 kW | 306.264 kW | 0.923615 |
| Include all published values | 720 of 720 | 96,726.504 kWh | 282.870 kW | 310.514 kW | 0.910973 |

The 23.394 kW gap in the first row is a difference between two peak definitions. No load was reduced. The first row omits 80 hours, so its energy is a partial sum. Of the selected source columns, only the school has interpolation markers in the window. Removing it from the selection restores 720 common hours. With the school included, even an unflagged institute reading is excluded when the school is flagged.

## Run locally

From the repository root, with Docker Compose for Linux AMD64:

```sh
docker compose -f cases/electric-load/compose.yaml build loads
docker compose -f cases/electric-load/compose.yaml run --rm --no-deps -T loads native
docker compose -f cases/electric-load/compose.yaml run --rm --no-deps -T loads test
docker compose -f cases/electric-load/compose.yaml run --rm --no-deps -T loads serve
```

The final command is the MCP stdio process. Use an absolute Compose path if the host runs in another directory. The non-root, read-only service needs no credentials, operator mounts or runtime network. The image contains the attributed data extract. It installs unmodified dependencies from the [load](../../adapters/electric_load/runtime.lock.txt) and [SDK](../../adapters/land_use/runtime.lock.txt) locks.

## Function matrix

| Read-only tool | Example arguments | Output |
| --- | --- | --- |
| `grid_import_summary` | `{"sites":["school","institute"],"include_flagged":false}` | Coverage, energy, joint and separate maxima, coincidence and load factors and peak contributions |
| `grid_import_day` | `{"day":12}` | The daily summary and all 24 UTC labels, with the selected flagged sites and null values for excluded rows |
| `coincident_load` | `{"start_utc":"2020-01-01T00:00:00Z","interval_minutes":15,"unit":"kW","series":{"first":[1,3,2,0],"second":[4,3,1,0]}}` | A joint summary on complete caller-supplied profiles. This invented example returns 6 kW together, 7 kW summed peaks and 3.5 kWh |

Choose two to four distinct site codes from `warehouse`, `craft`, `institute` and `school`. Omit the list to use all four. The default `include_flagged` is false. Day is 1 to 30. All statistics use the same intervals within a request. Ties return the earliest included label. The coincidence factor divides the simultaneous maximum by the sum of separate maxima. The load factor divides the mean over included intervals by their simultaneous maximum. Undefined ratios are null. A measured zero remains zero.

### Operator inputs

Provide two to twelve anonymous, aligned, nonnegative import series with one unit for the entire batch. Values are interval **mean active power** in W, kW or MW, at whole-watt precision up to 1 GW per series. The bound limits inputs and carries no engineering meaning. Each list covers two intervals to seven days at 15 or 60 minutes. The UTC start must align with the interval and use the form `YYYY-MM-DDTHH:MM:00Z` within 1900 to 2100. The first value belongs to that starting interval. Series IDs start with a lowercase ASCII letter and contain at most 24 lowercase letters, digits or underscores.

Establish meter boundaries, polarity, interval length, time zone, daylight saving treatment, synchronisation, units, data rights and quality codes first. Convert cumulative counters into interval energy differences, then divide by interval duration in hours to obtain mean kW from kWh. Resolve resets, missing intervals and exports before calling. The tool has no operator quality flags or imputation. Do not pass customer identities or data outside the host's authorised scope. Server processing is in memory. Client logging policies are separate.

For a network study, the operator would also need topology, connectivity, phases, reactive demand, voltage bases, equipment ratings, impedances, switching state, generation, storage and a validated network model. Neither binding solves a power flow here.

## Source and exact preparation

Open Power System Data, [Household Data, version 2020-04-15](https://data.open-power-system-data.org/household_data/2020-04-15/), CoSSMic, contributor Adrian Minde, ISC Konstanz, accessed 17 December 2026. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [trial description](https://github.com/isc-konstanz/household_data/blob/2020-04-15/main.ipynb) identifies Konstanz. The [metadata](https://data.open-power-system-data.org/household_data/2020-04-15/datapackage.json) documents cumulative kWh, missing periods and interpolation. Keep this credit, the license and the changes below with the derived extract. No endorsement is implied.

| File | SHA-256 |
| --- | --- |
| [Hourly CSV, 15,654,559 bytes](https://data.open-power-system-data.org/household_data/2020-04-15/household_data_60min_singleindex.csv) | `15956440b27465686eae2abf5895cbc3dab80f934a891bcb2f4f944428e97d60` |
| datapackage.json | `93500241f4bb19f84f2668b100f53ec531e0c7dcbfa5d8759425c1375d588670` |
| [Derived UTC extract](import.csv) | `8ff270a9e7d269be9331112f2c7c2951c5550e823b17c3cff5737794625d7397` |

1. Verify the hourly archive. Read 721 chronological labels from 31 August 23:00 through 30 September 23:00 UTC. Retain only the `DE_KN_` columns ending in `_grid_import` for industrial1, industrial2, industrial3 and public1, respectively. The extract contains no residential series, personal identifiers, addresses or coordinates. No spatial join applies.
2. The [publisher's processing notebook](https://github.com/isc-konstanz/household_data/blob/2020-04-15/processing.ipynb) takes the last cumulative reading of each hourly bucket. Subtract successive readings in decimal kWh, assign the later bucket label and store integer Wh. A difference over one hour has the same numerical value in mean watts. The labels do not identify exact reading instants. Do not sum cumulative values.
3. Propagate each selected column's interpolation marker from either endpoint. The 68 marked school buckets affect 80 differences. Preserve both the values and the flags. No additional gap filling is used. Even unflagged values reflect publisher processing.

To reproduce the extract, download the hourly CSV and run `python -m urban_mcp_load.prepare household_data_60min_singleindex.csv .urban-mcp/import-check.csv` with a fresh output path. Compare the printed digest with the table.

## Two native bindings

- [pandapower DFData](https://pandapower.readthedocs.io/en/stable/timeseries/data_source.html) receives a time-indexed frame with integer column IDs and mean loads converted to MW, consistent with [load conventions](https://pandapower.readthedocs.io/en/stable/elements/load.html). Reading all time steps preserves alignment across sites.
- [OpenDSSDirect.py](https://dss-extensions.org/OpenDSSDirect.py/opendssdirect.html) receives one [LoadShape](https://dss-extensions.org/dss-format/LoadShape.html) per site. The internal circuit provides a namespace only. Set the point count and hour interval explicitly, use actual kW and read PMult back without normalisation. Never pass caller values as DSS commands.
- [PowerMCP](https://github.com/Power-Agent/PowerMCP) provides broader power system interfaces. This narrower server avoids arbitrary network files and commands. It enforces an explicit common denominator, marker policy and unit comparison on both native readers.

The public case checks 2,880 values in each binding before filtering. Operator calls take the same path. Both readings must agree with each original watt value to within 0.00001 W. The summary uses the recovered integers. The two readers share inputs, so agreement verifies transfer and units only. The [pandapower project](https://github.com/e2nIEE/pandapower) uses a BSD license. [OpenDSSDirect.py](https://pypi.org/project/OpenDSSDirect.py/0.9.4/) carries separate Alliance terms including notice, source availability and naming conditions for redistribution. Review those terms and backend licenses before sharing a built image. No dependency source or binary is distributed here.

## Checks

The [recorded run](evidence/stdio.json) covers native and stdio comparisons, both quality policies, 60 daily profiles, site filtering, synthetic unit conversions, nine invalid requests and recovery. The [offline tests](../../tests/test_electric_load.py) distinguish absent data and zero, cover resets, boundaries, units and malformed requests. CI rebuilds the server and compares the complete receipt. No live feeder validation, calibration, host-agent trial or [independent qualification](../../docs/product-qualification.md) is implied.
