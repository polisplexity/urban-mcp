# Would one shared line change the wait at two service counters?

This is a **synthetic behavior experiment**. A municipality can use it to decide which arrival and choice data to collect before testing a change in queuing. It can also use its own counts. The reference scenario borrows the shape of one Hamburg bicycle count series. No service counters, visitors, queues or waits were observed there.

## What changes the result?

The Monday profile has 264 detections in 12 quarter hours. Suppose each represents one visit, each counter takes exactly 60 seconds per visit and arrivals are evenly spread within each quarter hour. Under those assumptions, the [recorded experiment](evidence/stdio.json) gives the following waits, in seconds from arrival until service starts.

| Rule | Mean over seeds 1–20 or deterministic run | Seed 1 mean | Seed 1 95th percentile | Seed 1 people waiting at least one second |
| --- | ---: | ---: | ---: | ---: |
| Pick a line at random | 202.554 | 289.833 | 989 | 188 |
| Pick the shorter line | 88.369 | 85.508 | 233 | 176 |
| One shared line | 85.205 | 85.205 | 230 | 178 |

The difference between the last two mean waits is about three seconds across the paired runs. **Timing within each quarter matters.** Put every arrival at the start of its quarter instead and the shared line incurs 115,980 seconds of total wait instead of 22,494. Both scenarios use the same counts. The counts alone cannot establish the benefit of a real queue design.

## Run locally

From this directory:

```sh
docker compose build queues
docker compose run --rm --no-deps -T queues native
docker compose run --rm --no-deps -T queues test
docker compose run --rm --no-deps -T queues serve
```

The native command prints the Monday scenario. The last starts a read-only MCP server on stdio. From elsewhere insert `-f` and the absolute path to [compose.yaml](compose.yaml) after `docker compose`. The [image](../../adapters/queue_choice/Dockerfile) installs the [simulation dependencies](../../adapters/queue_choice/runtime.lock.txt) and [shared MCP packages](../../adapters/land_use/runtime.lock.txt). Runtime networking is disabled.

| Tool | Example input | Output |
| --- | --- | --- |
| `bike_queue_scenario` | `{"date_cet":"2026-12-07","service_seconds":60,"pattern":"spread","seed":1}` | Three rules, totals, waits by arrival quarter and time to finish beyond the horizon |
| `queue_from_counts` | `{"arrivals":[12,20,0,18],"service_seconds":45,"pattern":"batch","seed":7}` | Same comparison using only supplied scenario counts |
| `queue_seed_sweep` | `{"date_cet":"2026-12-07"}` or `{"arrivals":[12,20,0,18],"service_seconds":45}` | Paired totals over 20 seeds for separate lines and one deterministic shared-line result |

Choose exactly one input source. Use 1–16 consecutive quarter-hour counts of 0–200 each, at most 800 total. A zero is a known empty period. Missing values cannot be used. Supply only authorized aggregate numbers. The service duration is 5–180 whole seconds per visit, default 60. The default pattern is `spread`. Single runs accept seeds 1–10000, default 1. A profile containing only zeros gives zero total wait and undefined per-person waits.

## Source and transformation

Freie und Hansestadt Hamburg, Behörde für Verkehr und Mobilitätswende. [Verkehrsdaten Rad (Infrarotdetektoren) Hamburg](https://suche.transparenz.hamburg.de/dataset/verkehrsdaten-rad-infrarotdetektoren-hamburg20), [dl-de/by-2-0](https://www.govdata.de/dl-de/by-2-0). The municipal data retain their own terms. See the [acquisition record, native API requests and hashes](../sensor-coverage/ATTRIBUTION.md) and [quarter-hour fixture](../sensor-coverage/observations.csv). No new municipal download is required.

The [profile reader](../../urban_mcp_queue/profiles.py) reuses the verified SensorThings reader for station 0006910, stream 26417, from 7 to 13 December 2026. Select 07:00 inclusive to 10:00 exclusive CET (UTC+1), indices 28 through 39 in each local day. Use all observations regardless of their result timestamps. These are passage counts, not unique people. The transformation creates a hypothetical arrival per detection. No map, coordinates, individual attributes or movement histories are used.

## Rules and stopping condition

1. Start with two identical idle counters. For a quarter with `n` visits, `spread` places visit `j` at `floor((j + 0.5) × 900 / n)` seconds after its start, counting from zero. The `batch` alternative places all visits at the quarter start. Zero visits create no agents.
2. The [Mesa model](../../urban_mcp_queue/model.py) creates one agent per visit in chronological order. A single ordered activation pass assigns all service slots. A finish at the instant of arrival frees a counter first. Simultaneous arrivals make sequential decisions in creation order. Each sees prior decisions.
3. For separate lines, the model draws one bit per arrival with Mesa's seeded Python generator. Random choice always uses that bit. Shorter-line choice counts people in service and waiting, using the same bit only for a tie. A shared first-come, first-served line assigns the next available counter, breaking equal availability by counter index. Counter-specific volumes therefore depend on the tie convention.
4. There is no switching, abandonment, closing cutoff, service interruption or limit on queue length. Every visit is served, including work beyond the final quarter. The output reports those extra seconds. All arrivals, including people with zero wait, contribute to mean and nearest-rank 95th percentile. Quarter summaries use arrival cohorts. The seed sweep divides total waiting time by visits across runs. These are sensitivity runs, without confidence intervals.

## Alternatives and checks

| Approach | Supported interface | Fit |
| --- | --- | --- |
| [Mesa 3.3.1](https://pypi.org/project/Mesa/3.3.1/), Apache-2.0 | [Model and AgentSet activation](https://mesa.readthedocs.io/stable/overview.html) | Direct Python API with ordered, seeded decisions. The [MCP interface](../../urban_mcp_queue/server.py) exposes only this bounded experiment. |
| [NetLogo](https://github.com/NetLogo/NetLogo), repository marked GPL-2.0 | [BehaviorSpace](https://docs.netlogo.org/behaviorspace.html) runs model experiments. The third-party [NetLogo MCP](https://github.com/Razee4315/NetLogo-MCP) repository is MIT-licensed. | A separate model would have to specify actor order, service completion and random draws. Matching a seed number across engines would not guarantee identical choices. Neither the bridge nor a NetLogo model was run or bundled. |

The [offline tests](../../tests/test_queue_choice.py) cover the morning profiles, timing, bounds and summary conventions. The [Docker suite](../../urban_mcp_queue/checks.py) compares the native Mesa model with complete MCP responses. A separate calculation reconstructs the number of unfinished visits from remaining service seconds and checks wait totals, maxima and completion. Synthetic controls include an empty profile, gaps between arrival groups and service beyond the horizon.

Before any operational inference, observe actual arrivals within quarters, the fraction seeking service, existing backlog, choice and switching behavior, abandonment, service time distributions, interruptions and waits on separate days. Obtain appropriate collection permissions and keep personal records out of this case. Calibration, held-out validation, host-agent trials and independent municipal qualification remain open.
