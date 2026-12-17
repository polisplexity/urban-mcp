# Where did reported nighttime sound levels change in Madrid?

At Paseo de Recoletos (RF-01), Madrid reported **62.6 dB in October 2024 and 71.3 dB in October 2025** for the monthly night indicator, Ln. The difference of +8.7 dB was the largest increase among 30 matched station labels. Check the monitoring log and events at that site before investigating a possible source. The measurements alone cannot tell us what caused the change.

## Read the exclusions first

The [municipal extract](observations.csv) has 31 station codes over 24 months. The rows represent monthly summaries. This is neither hourly audio nor a population exposure map.

- RF-18 changes label from General Ricardos ubicación antigua to Farolillo in February 2025. For comparisons across that boundary both values remain visible and the difference is null. Even an unchanged name and code cannot establish continuity of equipment or location.
- RF-03 has three empty cells and a missing LAeq marker in January 2024. That month has 30 observed stations. Comparing it with February 2025 leaves **29 pairs**. No interpolation or substitution of zero.
- The four fields follow [Madrid's definitions and data terms](ATTRIBUTION.md). Ld covers 07–19, Le 19–23 and Ln 23–07 on the local clock. LAeq is the published monthly equivalent level. None is a peak or a count of individual noisy nights. Sampling coverage, clock transitions within a month, calibration logs and uncertainty are unavailable in this table.

## Run the case

From this directory, build the pinned Linux image. The runtime has no network access.

```sh
docker compose build noise
docker compose run --rm --no-deps -T noise native
docker compose run --rm --no-deps -T noise test
docker compose run --rm --no-deps -T noise serve
```

The native command prints the October comparison. The last command starts a local stdio MCP process. Configure a compatible client to run it with an absolute path to [compose.yaml](compose.yaml) after `docker compose -f`. Use the stdio process only with data you are authorized to share with the client.

| Read-only tool | Example arguments | Returned information |
| --- | --- | --- |
| `noise_month` | `{"month":"2025-10","metric":"Ln"}` | Descending level, ID for ties, nulls last, observed count and denominator |
| `noise_station` | `{"station_id":"RF-01"}` | 24 rows with historical names, period levels and counts |
| `noise_change` | `{"before":"2024-10","after":"2025-10","metric":"Ln"}` | Signed differences for one metric with explicit exclusions |
| `combine_laeq` | `{"start_utc":"2025-02-01T00:00:00Z","laeq_db":[50,70],"seconds":[2700,900]}` | Time-weighted equivalent level for supplied consecutive intervals and exclusive end |

The last example is synthetic. Its result is **64.107772 dB** over one hour. For consecutive intervals at the same receiver use `10 log10(Σ(t × 10^(L/10)) / Σt)`, following the [energy definition of equivalent level](https://www.fhwa.dot.gov/Environment/noise/resources/sound_descr.cfm). Use A-weighted equivalent levels for the indicated durations, never peak readings, percentiles or simultaneous sources. The caller must confirm continuity and calibration. The operation accepts 1–288 intervals from −50 to 200 dB and positive integer seconds totaling at most one day. These bounds limit input, not regulatory acceptability. Madrid's monthly indicators are not inputs to this calculator.

## Which interface fits the question?

| Interface | Appropriate operation | Limits and missing inputs |
| --- | --- | --- |
| Madrid monthly CSV, CC BY 4.0 | Compare the same indicator at a named monitor over time | The public values already include the publisher's aggregation. A local CSV reader and exact labels suffice. |
| [Python Acoustics](https://github.com/python-acoustics/python-acoustics), BSD-3-Clause | [Equivalent level from sampled sound pressure](https://python-acoustics.github.io/python-acoustics/descriptors.html) | Requires measurements in pressure units and the correct reference. Supplying Madrid dB values as pressure would change their meaning. |
| [NoiseModelling](https://github.com/Universite-Gustave-Eiffel/NoiseModelling), GPL-3.0, Java and Groovy | Derive [road emission](https://noisemodelling.readthedocs.io/en/v6.0.0/Input_roads.html) and [propagate it to receivers](https://noisemodelling.readthedocs.io/en/v6.0.0/functions/NoiseModelling/Noise_level_from_source.html) | A receiver reading cannot supply the road source power or geometry. No acoustic scene was simulated here. |

The reviewed upstream interfaces do not document an MCP call for matching these monthly labels or combining unequal-duration LAeq observations. The small [server](../../urban_mcp_noise/server.py) wraps [offline table queries and arithmetic](../../urban_mcp_noise/levels.py). It neither copies upstream engines nor changes their [research status](../../docs/data/tool-data-matrix.md#data-universite-gustave-eiffel--noisemodelling).

A road study would need licensed, period-specific counts by vehicle class, speeds, surface and slope on projected road links. Match them to the native ROADS schema and inspect LW_ROADS before propagation. Supply a common metric CRS, terrain, building heights, barriers, ground properties, receiver IDs and heights, weather and an agreed propagation standard. Preserve frequencies and local time periods. Verify monitor locations and obtain quality records and held-out observations before calibration or validation. The monthly file supplies none of those model inputs.

## Evidence and source recovery

The [source receipt](ATTRIBUTION.md) identifies the changing municipal asset. From the repository root, run `python -m urban_mcp_noise.prepare ORIGINAL.csv NEW.csv` on those exact bytes. Compare the output with the committed UTF-8 fixture using LF endings. The [preparation](../../urban_mcp_noise/prepare.py) fails on a later revision. Normal tests require only the extract.

An initial daily CSV request returned HTTP 403. The municipal data API returned a sample, but the daily dictionary described LAeq as monthly. The separately documented monthly series fits this question. An early sort by station name put RF-18 out of order. Preflight caught it and the extract now sorts by code and date.

The [protocol receipt](evidence/stdio.json) covers 31 station series, 96 monthly rankings, 48 year-on-year comparisons, the synthetic example, ten expected errors and recovery. The [regressions](../../tests/test_environmental_noise.py) check exclusions, ties, hash changes, timing and arithmetic. A separate local JSON-RPC client checked 1,104 chronological month and metric combinations against the original CSV using decimal subtraction. These checks establish computational reproduction only. No agent workflow, independent review, calibration or compliance determination is included.
