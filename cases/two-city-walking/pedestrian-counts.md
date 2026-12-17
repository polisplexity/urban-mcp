# Where would three pedestrian counts cover different school routes?

In the central Helsinki study, three candidate links intersect **22 of 45**
modeled school-to-library routes within 1,200 m. In Amsterdam three links
intersect **9 of 22**. A field team can use the links to plan a site visit.
The number of people crossing any of them remains unknown.

[Issue #25](https://github.com/polisplexity/urban-mcp/issues/25) covers two
different questions. The first tool needs a pedestrian graph and facilities.
The second needs observations at one counting line. Neither requires a
crowd simulator.

## Choose links to inspect

Follow the [Docker setup](README.md#reproduce-without-an-llm-account) through
restoring the two snapshots. Use the rebuilt historical walking server
(`serve`) and check `walking_status`. Call `walking_count_sites` with

```json
{"city":"helsinki","site_budget":3}
```

Use `amsterdam` for the second study. The budget defaults to three and accepts
integers from one to ten. Each call uses the open network and the [fixed
recipe](recipe.json). It reads no previous runs and saves no new inventory.

| Input or result | [Helsinki](evidence/helsinki/count-sites-20261216.json) | [Amsterdam](evidence/amsterdam/count-sites-20261216.json) |
|---|---:|---:|
| School objects in the 2 km core | 48 | 40 |
| Rejected connectors / unreachable | 0 / 2 | 0 / 2 |
| Routed beyond 1,200 m | 1 | 16 |
| Within 1,200 m, including connectors | 45 | 22 |
| Within the limit but without a graph edge | 0 | 0 |
| Distinct unordered node pairs on eligible routes | 1,612 | 622 |
| Additional routes touched by sites 1, 2 and 3 | 11, 6, 5 | 5, 2, 2 |
| Eligible routes still missing a site | 23 | 13 |

The [solver](../../urban_mcp_walking/engine.py) finds the nearest eligible
library for each mapped school object. Distances include straight connectors
at both ends. The [selection](../../urban_mcp_walking/counts.py) groups
directed edges by unordered endpoint pair, counting each origin once per
pair. Each step selects the pair covering the most additional origins.
Ties use the ascending numeric node pair. Selection stops when no further
route can be covered. This greedy procedure gives no global optimum guarantee.

For example, Helsinki's first pair is `501610897` and `5912225309`.
Use the returned longitude/latitude endpoints and pass each directed
`[u,v,key]` to `walking_edge` for inspection. A link can include parallel
paths. Check their actual separation, pedestrian access, sight lines and
permission to observe before choosing a measurement line. Moving a line or
covering only one parallel path changes what can be counted.

Each site lists at most ten sample origin IDs. Use `additional_routes` for
the incremental gain and `covered_routes` for the union. Summing raw
`route_count` values can double-count shared routes. A zero-edge route has
no candidate link. The budget may therefore exceed the number of sites.

## Summarize a separate count

Call `walking_passage_summary` with one station code for one line and
direction. The following **synthetic** example is independent of both cities.

```json
{
  "station": "demo-east",
  "source_kind": "synthetic",
  "start_utc": "2026-01-01T08:00Z",
  "interval_minutes": 15,
  "counts_by_interval": [12, 0, null, 6]
}
```

From 08:00 to 09:00 UTC the counter recorded **18 passages in 45 observed
minutes**. The rate is 18 × 60 / 45 = 24 passages per observed hour. The
08:15 interval was observed and empty. The 08:30 interval was missing, so
the total for the entire hour is unknown. The tool returns null for that
total. A fully missing window also returns null for the recorded sum and
rate. A complete series of zeros returns zero.

For authorized aggregate observations use `operator_supplied`. The label is
a declaration by the caller. Keep the station crosswalk, source revision,
rights, sensor method and quality checks with the field records. Supply a
station code of up to 64 characters without personal identifiers. Use equal
bins of 1, 5, 10, 15, 30 or 60 minutes over at most 24 hours. Each count
must be an integer from 0 to 1,000,000 or null. The limits bound the
interface. They do not certify plausible values.

Normalize timestamps to UTC before sorting. Reject duplicate station and
time keys, preserve explicit zeros and insert null for missing or unusable
intervals. Include every bin through the intended exclusive end. A compacted
list shifts later observations and hides downtime. Never combine overlapping
hour, day and week aggregates. A return crossing can count twice. Neither
school affiliation nor unique pedestrians can be inferred.

## Data, rights and missing observations

* **Street network and amenities.** The [locked archives](snapshot.lock.json)
  contain the unsimplified walk network, the study boundary, mapped schools
  and libraries and the original acquisition receipts. Data and derived
  link records are © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
  under [ODbL 1.0](evidence/LICENSE.md). Both archives were acquired on
  10 November 2026. The [access review](review-20261216.md) documents
  different observation times. Helsinki's facility response reports a
  24 July OSM base. Use EPSG:3067 for Helsinki and EPSG:28992 for Amsterdam
  when constructing metric study areas. The graph retains EPSG:4326.
  The 2 km network buffer, 150 m snap limit, representative points and
  access tags constrain the model. Multiple records may describe one school.
* **Possible count source.** Amsterdam's [Crowdmonitor API](https://api.data.amsterdam.nl/v1/docs/datasets/crowdmonitor.html)
  publishes aggregates by sensor and period. A [one-row schema probe](evidence/passanten-schema-20261216.json)
  returned HTTP 200 with `periode=uur`, `sensor`, `datumUur`,
  `aantalPassanten` and point geometry. The guide lists no specific reuse
  license. The probe records field types and a response digest only. No
  readings were redistributed or used in the tools. Confirm the rights,
  coverage, time convention, counted modes, direction and sensor history
  before binding any series. A sensor point alone cannot verify a count line.
* **Operator evidence.** Neither case supplies verified line geometry,
  pedestrian-only direction counts, monitored hours, outage records or
  manual accuracy checks for the selected links. Demand by origin and time,
  entrance locations, usable widths, barriers, speeds and observed route
  choice would also be needed to fit a crowd model. Keep separate periods
  or sites for validation and document selection bias. Sites chosen for
  school-route overlap cannot represent a citywide sample.

## Which interface fits the question?

| Original interface | Example operation | Decision |
|---|---|---|
| [OSMnx and NetworkX via the existing walking server](upstream-audit.md) | Build a walk graph and solve shortest paths including facility connectors. | Reuse the solver for candidates. The separate upstream MCP checkout lacked a redistribution license and stays outside the image. |
| [JuPedSim](https://jupedsim.org/stable/notebooks/getting_started.html), [LGPL-3.0-or-later](https://github.com/PedestrianDynamics/jupedsim/blob/master/LICENSE) | Configure walkable geometry, obstacles, exit stages and agents in Python. The tutorial uses PedPy to compare crossings at a measurement line. | A possible bottleneck experiment once surveyed geometry, arrivals and reference trajectories exist. |
| [Menge](https://github.com/MengeCrowdSim/Menge), Apache-2.0 | Run the original command-line engine with a project such as `4square.xml`. | Requires an explicit scene and behavior model. An OSM link cannot supply either. |
| [CrowdDynamics](https://github.com/crowddynamics/crowddynamics), MIT | Use Python and NumPy/Numba for continuous-time interacting agents. | Needs initial states and interaction assumptions beyond the routes. |
| [SocialForce](https://github.com/svenkreiss/socialforce), MIT | Test differentiable interaction models against trajectories. | Aggregate bins omit positions and velocities required to study individual interactions. |

The four simulation projects were reviewed through their original interfaces.
No additional engine, model weights or third-party MCP server was installed.
No calibration or independent municipal validation is claimed.

## Reproduce the evidence

After restoring both inputs, run the following from the repository root.

```sh
python -m unittest discover -s tests -p test_walking_counts.py
for city in helsinki amsterdam; do
  docker compose --profile walking run --rm walking test --city "$city"
  diff -u "cases/two-city-walking/evidence/$city/count-sites-20261216.json" \
          "$URBAN_MCP_WALKING_WORKDIR/evidence/$city/count-sites.json"
done
```

The [native and stdio checks](../../urban_mcp_walking/checks.py) independently
reconstruct membership from the accessibility CSV and exact directed edges
in the saved routes. They compare every selected pair, marginal gain, edge
key and endpoint. The [synthetic tests](../../tests/test_walking_counts.py)
cover overlapping routes, reversed links, ties, parallel keys, empty
selections, missing bins, invalid values and midnight rollover.
