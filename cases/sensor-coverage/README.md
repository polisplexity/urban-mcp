# Can a complete bicycle count still give a different peak hour?

At Hamburg station **0006910**, the archive has all 672 quarter hours from 7 through 13 December 2026 (CET). It records 3,793 bicycle detections, including 145 intervals with zero detections. Only 155 intervals have a result timestamp within 15 minutes after the interval ended. The remaining 517 have later timestamps.

| Filter applied to each quarter hour | Eligible intervals | Detections included | Complete rolling hours out of 669 | Largest hour on 7 December, CET |
| --- | ---: | ---: | ---: | --- |
| All recorded counts | 672 | 3,793 | 669 | 122 from 07:45 to 08:45 |
| Result delay at most 15 minutes | 155 | 528 | 147 | 62 from 18:00 to 19:00 |

For retrospective count analysis, keep the full observations. Before using these data for a time-sensitive alert, request an arrival log. The second row is a sensitivity test on the stored result timestamps. It cannot reconstruct what an operator actually saw live. The budget is a user choice. The data do not establish an outage, calibration, the number of distinct people or conditions elsewhere in Hamburg.

## Run the four tools

From this directory, build once. The runtime reads a [fixed extract](observations.csv) without network access.

```sh
docker compose build sensor
docker compose run --rm --no-deps -T sensor native
docker compose run --rm --no-deps -T sensor test
docker compose run --rm --no-deps -T sensor serve
```

The first run prints a weekly summary. The last starts MCP over stdio. For another working directory use `docker compose -f` followed by the absolute path to [compose.yaml](compose.yaml) before the run arguments.

| Tool | Arguments | Result |
| --- | --- | --- |
| `bike_sensor_week` | `{"delay_minutes":15}` | All counts and counts meeting the budget by local day |
| `bike_sensor_day` | `{"date_cet":"2026-12-07","delay_minutes":60}` | 96 intervals with UTC starts, observation IDs, results, timestamps, delay and status |
| `bike_peak_window` | `{"window_minutes":60}` or `{"window_minutes":60,"delay_minutes":15}` | Complete windows, maximum and all ties for 15, 30, 60 or 120 minutes |
| `audit_sensor_counts` | See synthetic input below | Audit of a caller's own count series for 1–96 slots |

```json
{
  "sensor": "A",
  "start_utc": "2026-12-08T00:00:00Z",
  "slots": 3,
  "delay_minutes": 15,
  "readings": [
    {"sensor":"A","unit":"count","start_utc":"2026-12-08T00:00:00Z","count":0,"result_utc":"2026-12-08T00:30:00Z"},
    {"sensor":"A","unit":"count","start_utc":"2026-12-08T00:30:00Z","count":7,"result_utc":null}
  ]
}
```

Here the first zero is observed at the exact budget boundary, the middle slot is absent and the final seven have no result time. The observed sum is seven and the within-budget sum is zero. If no counts qualify, the corresponding sum is null. Timestamps must use UTC with Z, with at most millisecond precision. Omit missing rows. Use a null count for a present row without a value. Counts must be nonnegative integers up to one billion. Use one anonymous sensor alias, no personal data, no rates or cumulative counters. The caller is responsible for the mapping to this format.

The status order is absent slot, null count, missing result time, timestamp before interval end, then within budget or late. Status totals omit zero-frequency categories. All observed counts contribute to the full sum, even with suspect timing. A budget of 0–10080 minutes applies to each interval separately. Rolling windows start every 15 minutes, may cross midnight and are neither padded nor wrapped. One excluded interval disqualifies the whole window.

## Native binding and evidence

The [source record](ATTRIBUTION.md) links the two native [SensorThings 1.1](https://docs.ogc.org/is/18-088/18-088.html) requests, rights and digests. The initial layer lookup also returned obsolete streams. We limited selection to the municipal infrared service and the non-obsolete station-level 15-minute layer.

- Datastream 26417 binds Thing 12144, Sensor 5669 and ObservedProperty 5671. Preserve the Thing asset ID **0006910** as text. The shorter Datastream asset code 0006 is a different field. Sensor 5669 describes the detector type, not a verified device serial number. The stream combines two detection fields. Do not add them to the station count.
- The unit name is Anzahl, with empty symbol and definition. The count observation type and bicycle property specify the measure. The source duration label `P15M` is ambiguous for this purpose. The municipal layer description and every pair of timestamps establish the quarter-hour period. Use the start of `phenomenonTime` through the final second, e.g. 23:00:00 to 23:14:59 UTC. Normalize the exclusive end to 23:15:00. The local week begins at 23:00 UTC on 6 December and ends at 23:00 UTC on 13 December. UTC+1 is specific to this week.
- Compute signed milliseconds from the exclusive end to `resultTime`. Keep observation times when results arrive out of order. The selected page had no per-row quality field despite the explicit request. Hamburg notes possible revisions and incomplete quality assurance. Column completeness does not guarantee accuracy.

From the repository root, `python -m urban_mcp_sensor.prepare STREAM.json PAGE.json NEW.csv` verifies both downloaded bodies and rebuilds the table from the original bytes. The [preparation](../../urban_mcp_sensor/prepare.py) rejects changed versions. The [reader](../../urban_mcp_sensor/counts.py) checks the fixture hash, interval bounds, IDs and alignment. The [protocol check](evidence/stdio.json) and [regressions](../../tests/test_sensor_coverage.py) cover ties, absent slots, measured zeros, nulls, invalid timestamps, mixed streams, expected errors and recovery.

## Why this interface?

| Candidate | Relevant operation | Decision |
| --- | --- | --- |
| [FROST-Server](https://github.com/FraunhoferIOSB/FROST-Server) | [Follow associations](https://fraunhoferiosb.github.io/FROST-Server/sensorthingsapi/requestingData/STA-Basic-Requests.html) and query Observations. The [development MCP extension](https://fraunhoferiosb.github.io/FROST-Server/extensions/MCP-Server.html) documents `frost_get` and `frost_query` on a configured instance. | Use Hamburg's published SensorThings API directly. Its implementation version and MCP availability are unverified. The upstream repository lists LGPL-3.0 and additional license information. No server code or image is redistributed. |
| [FIWARE Orion-LD](https://github.com/FIWARE/context.Orion-LD), AGPL-3.0 | Manage NGSI-LD or NGSI-v2 context entities, potentially through a [FIWARE MCP interface](https://github.com/dncampo/FIWARE-MCP-Server) | A broker would need a reviewed vocabulary, entity IDs, unit mapping, both timestamps, historical storage and a tenant access policy. A current entity value cannot recover the observation history. |

The local [MCP tools](../../urban_mcp_sensor/server.py) supply the time comparisons and missing-data policy on an immutable subset. They do not implement a general broker. No upstream MCP, host-agent trial, live subscription, calibration or independent qualification is claimed.
