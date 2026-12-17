# Which departures account for the change in corridor travel time?

In the Bologna model, all **59 pairs without two completed trips** fall in
the last five minutes of the evaluation window. Of the 208 vehicles
scheduled then, 149 qualify for the time comparison. Those 149 took an
average of **213.89 seconds longer** under the works setting. Applying
that mean to all 208 would hide the missing outcomes.

[Issue #23](https://github.com/polisplexity/urban-mcp/issues/23) asks how
a transport operation connects to real inputs and an existing interface.
This case uses the original model routes, a passenger-lane speed cap of
30 km/h, and the same random seed (37) in both runs. It changes no signal
timings or departure requests.

## Compare a completed pair

Follow [Docker reproduction](README.md#docker-reproduction-without-any-model-account)
and use the historical SUMO server. With a verified snapshot, run
`prepare_sumo_case`, inspect `sumo_network_info`, and run
`run_sumo_scenario` for `baseline` and `works30` under different new IDs.
Call `compare_sumo_runs` with both IDs. Then call the read-only
`sumo_departure_profile` with those same IDs. For example, if the runs
are named `open1` and `works1`, use

```json
{"city":"bologna","baseline_id":"open1","scenario_id":"works1","interval_minutes":5}
```

The interval defaults to five minutes and accepts integers from 1 to 30.
Use `ingolstadt` with that city's runs for the second study. The tool
does not launch SUMO or write files. A mismatched pair, altered comparison
CSV, invalid interval or changed schedule fails the check. If a pair is
missing, inspect the run receipts and complete the comparison first.

For a local example without Docker, the [tests](../../tests/test_sumo_departures.py)
read the two archived cohorts and comparisons and reconstruct the tables
below. From the repository root, run

```sh
python -m unittest discover -s tests -p test_sumo_departures.py
```

## Read the intervals

Times are seconds on each model's own clock. Every interval includes its
start and excludes its end. Assignment uses the **requested departure**,
even if insertion occurs later. A shorter final interval stays visible.
Each mean is works minus baseline, in seconds, for eligible pairs only.

| Bologna Acosta, edge `204a[0]` | Scheduled | Incomplete | Completed with teleport | Eligible | Increase >30 s | Mean change |
|---|---:|---:|---:|---:|---:|---:|
| 900–1200 | 221 | 0 | 0 | 221 | 109 | +52.33 |
| 1200–1500 | 233 | 0 | 0 | 233 | 158 | +83.61 |
| 1500–1800 | 211 | 0 | 0 | 211 | 171 | +131.01 |
| 1800–2100 | 231 | 0 | 0 | 231 | 192 | +130.20 |
| 2100–2400 | 244 | 0 | 0 | 244 | 221 | +176.48 |
| 2400–2700 | 208 | 59 | 0 | 149 | 140 | +213.89 |
| **Full window** | **1,348** | **59** | **0** | **1,289** | **991** | **+126.99** |

The [Bologna profile](evidence/bologna/departures-20261216.json) starts
with 8,772 scheduled vehicles, 4,400 in the evaluation window and 1,348
whose published routes include the selected corridor. The [original
comparison](evidence/bologna/comparison.json) records 18 unfinished in
the baseline and 59 in works. The exclusion counts the union of affected
IDs. The final interval's +213.89 s consists of +31.08 s before entry and
+182.81 s in the network.

| Ingolstadt, edge `54858973#0` | Scheduled | Incomplete | Completed with teleport | Eligible | Increase >30 s | Mean change |
|---|---:|---:|---:|---:|---:|---:|
| 25200–25500 | 162 | 0 | 1 | 161 | 29 | +9.03 |
| 25500–25800 | 158 | 2 | 0 | 156 | 45 | +21.72 |
| **Full window** | **320** | **2** | **1** | **317** | **74** | **+15.27** |

The [Ingolstadt profile](evidence/ingolstadt/departures-20261216.json)
starts with 6,492 scheduled vehicles and 3,198 in the evaluation window.
The [comparison](evidence/ingolstadt/comparison.json) retains **577 signal
program warnings, 20 native teleports and two simulated collisions in each
run**. One otherwise completed corridor pair has a teleport warning.
Network-wide event counts and excluded corridor vehicle IDs use different
denominators. Review the native problems before interpreting differences.

## How the records are connected

1. The [recipe](recipe.json) selects an edge at least 100 m long with an
   eligible passenger lane above 30 km/h. It ranks candidates by distinct
   published vehicle routes in the window and breaks ties by edge ID.
   Planned membership does not prove that a vehicle reached the edge.
2. The [engine](../../urban_mcp_sumo/engine.py) preserves demand, vehicle
   attributes, stops, additional files and mandatory signal programs in
   publisher order. It writes every scheduled vehicle, including missing
   records. Original [TripInfo](https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html)
   supplies actual departure, insertion delay, duration and arrival.
   The [teleport diagnostics](https://sumo.dlr.de/docs/Simulation/Why_Vehicles_are_teleporting.html)
   require a separate check against the warning log.
3. The [profile](../../urban_mcp_sumo/departures.py) checks the prepared
   schedule, source and implementation digests, run identity, seed, horizon,
   selected lanes and paired comparison digest. It joins by vehicle ID
   and checks the scheduled time and both completion states.
4. Exclude pairs missing either arrival first. Of the remaining pairs,
   exclude any ID with a teleport warning in either run. Keep the state
   counts for each side, including unfinished, undeparted, removed and
   unrecorded trips when present. A window with no eligible trips has
   null means.
5. For equal scheduled departures, the change in elapsed time equals the
   arrival difference. It includes the change in insertion delay plus the
   change in time in the network. The strict thresholds exclude exactly
   +30 and −30 seconds. Full-window means use individual eligible pairs.
   Averaging interval means equally would change the weighting.

## Interface and data choices

| Option | Operation and evidence | Decision |
|---|---|---|
| [Eclipse SUMO](https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html) and the [existing MCP adapter](upstream-audit.md) | Native vehicle simulation and TraCI inspection. The municipal adapter binds the original inputs and runs the paired batches. | Reuse the trip records and native warnings. The new operation only reads the results. |
| [OSRM Table](https://github.com/Project-OSRM/osrm-backend) | A routing service can return durations between supplied coordinates. BSD-2-Clause. | Useful for a network travel-time matrix. It cannot recover delayed insertion or unfinished SUMO trips from that matrix. |
| [AequilibraE TrafficAssignment](https://aequilibrae.com/docs/python/V.1.1.4/traffic_assignment/assignment_procedures.html) | A traffic class binds a network graph to a demand matrix. Its [license](https://github.com/AequilibraE/aequilibrae/blob/develop/LICENSE.TXT) includes an additional clause. | An alternative for assigned link volumes given suitable demand and costs. It would require a different input and comparison contract. |
| [MobilityData GTFS Validator](https://github.com/MobilityData/gtfs-validator) | Checks static transit feed files, Apache-2.0. | Suitable for reviewing a timetable feed. It does not simulate the road works scenario. |

The alternatives were reviewed through their public interfaces. No
additional engine was installed. The [original MCP audit](upstream-audit.md)
documents the tested upstream operations and the gaps in other bindings.

The [locked data](snapshot.lock.json) and [license record](LICENSE.md)
identify the exact source revisions and terms. Bologna uses the DLR-TS
Acosta model under EPL-2.0, with historical inputs informed by November
2008 observations. The network uses local Cartesian metres. Ingolstadt
uses TUM-VT's Apache-2.0 simulation data for 16 September 2020, including
the WAUT signal programs. Keep publisher notices with derived results.
The SUMO runtime uses EPL-2.0 and the upstream MCP project uses MIT.

A current intervention study would need dated turn counts by vehicle
class, signal plans and offsets, verified work-zone geometry and times,
queue and travel-time observations, and checks on departures blocked by
the network. Reserve separate observation periods for validation. A
single paired replay cannot establish demand uncertainty, actual route
choice, a causal effect or current calibration. Comparing the two city
means as a performance ranking is unsupported.
