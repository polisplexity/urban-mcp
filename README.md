# Urban MCP

Open infrastructure that lets any MCP-capable agent operate urban open-source tools with the data, installation recipes and evidence needed for useful municipal work.

**Start with the [master test record](MASTER_TEST_RECORD.md): what we tested, why, the evidence and the limits.** Catalog entries remain research until a scoped municipal case passes data, native engine, MCP and independent-host checks.

**Final-product qualification is pending.** Promotion requires a [person outside the original implementation/test team to harvest and reproduce a third city](docs/product-qualification.md), after the first two, with reviewed native/MCP and two-host evidence. Integration into `main` preserves development work; the [qualification register](registry/product-qualification.json) records final-product eligibility separately.

## Connect the local tools through one server

With the [project option](launcher/README.md#create-and-reopen-projects), an MCP client can create studies in an operator-selected directory, list them and reopen one by ID. The selected project is local to that connection. Install the optional geometry libraries to [set a study area](launcher/README.md#set-a-study-area) from a polygon or a local municipal boundary catalog.

For a first offline calculation, [install the development launcher](launcher/README.md) and ask your client to run `starter_load_summary`. The bundled school and library example uses synthetic data. You can also supply aligned electricity demand series. The starter requires Python 3.11+ and runs without the case images.

The [unified MCP guide](docs/unified-mcp.md) covers the operator setup, the module index, separate data workspaces and repeatable stdio checks. You can [start with one installed module](docs/unified-mcp.md#start-with-one-module) and its inputs. Only the registry and Shapely modules require a separate Toolkit checkout. Start with `urban_catalog` to find a tool by module.

## Review the 16 December 2026 local candidate

The [review guide](docs/local-candidate-review.md) identifies the changes over `31e553e`, the clean-workspace checks and the remaining evidence gaps. The base commit alone lacks the local changes. Start a new walking study with the [input checklist](cases/two-city-walking/local-case.md) and [offline example](cases/two-city-walking/local-study.md). The example uses invented data.

## Executable cases on main

- [Helsinki service inventory](cases/helsinki-service-inventory/README.md): registered public-library and health-station locations against 2025 district population; original GDAL MCP plus municipal preparation/inventory operations, with Codex/Hermes evidence.
  - [Audit district assignments](cases/helsinki-service-inventory/district-audit.md) checks the inventory point by point and identifies unassigned records, shared edges and disagreements. The new MCP tool has separate native and protocol evidence.
  - [Find nearby services](cases/helsinki-service-inventory/nearby.md) ranks registered locations by straight-line distance from a point. A 1,200 m search in central Helsinki finds two public libraries and one health station.
  - [Discover service data](cases/helsinki-service-inventory/discovery.md) checks which of 1,113 categories have usable points and traces the results to the licensed archive. Sixteen published counts differ from direct registrations.
- [Helsinki and Amsterdam walking access](cases/two-city-walking/README.md): mapped school-to-library routes, snap/disconnection accounting and a declared link-closure scenario. Includes an OSMnx MCP source audit, a separately implemented adapter, harvested ODbL snapshots and Docker/native/MCP checks in two cities.
  - [Plan a pedestrian count](cases/two-city-walking/pedestrian-counts.md) selects candidate links from modeled routes. A second MCP tool summarizes supplied crossings and reports missing observation time.
  - [Measure a block](cases/two-city-walking/blocks.md) from supplied coordinates, including courtyards, or explore closed street outlines in central Helsinki and Amsterdam. The first operation needs no city download.
- [Current walking diagnostics](cases/two-city-walking/issue-39.md): exact per-school threshold transitions and per-path closed-edge membership, with a versioned blind task and four reviewed Codex/Hermes observations. Numerical artifacts, answer JSON and broader prose have separate verdicts.
- [Helsinki and Amsterdam historical vegetation](cases/two-city-vegetation/README.md): WorldCover 2021 categorical zone shares with 2025 aggregate population, source harvesting/snapshots, audited original GDAL MCP, complete paged results and four reviewed host observations.
  - [Vegetation patches](cases/two-city-vegetation/patches.md) compare shared edges with diagonal contact across 145 statistical zones.
- [Bologna Acosta and Ingolstadt historical SUMO](cases/two-city-sumo/README.md): licensed published traffic models, fixed-seed 30 km/h works scenario, original MCP reuse, complete trip/censor/teleport accounting and separate Codex/Hermes numerical/prose verdicts.
  - [Corridor results by departure time](cases/two-city-sumo/departures.md) show when delays and incomplete trips concentrate, with separate entry and in-network times.
- [Odense/Bellinge and Utrecht/Tuindorp historical SWMM](cases/two-city-swmm/README.md): published hydraulic models, independently observed DMI/KNMI rainfall, original PySWMM MCP reuse and a declared diameter-loss experiment with complete per-node overflow accounting and separate host task/prose verdicts.

The ordered integration is [RFC #1](https://github.com/polisplexity/urban-mcp/pull/1) → [inventory #37](https://github.com/polisplexity/urban-mcp/pull/37) → [walking #38](https://github.com/polisplexity/urban-mcp/pull/38) → [diagnostics #40](https://github.com/polisplexity/urban-mcp/pull/40) → [vegetation #42](https://github.com/polisplexity/urban-mcp/pull/42) → [SUMO #43](https://github.com/polisplexity/urban-mcp/pull/43) → [SWMM #45](https://github.com/polisplexity/urban-mcp/pull/45). Use `main` for current reproduction. Historical branches and versioned failed observations remain available for audit.

## Export maps for print and 3D

The [vegetation atlas](cases/two-city-vegetation/atlas.md) exports a flat SVG map and a KML layer from the same district observations in Amsterdam and Helsinki. Look up a zone at a point or compare mapped vegetation and the tree class for 2021. Extrusion height represents a percentage of land pixels.

## Check consultation coverage

The [BIM and CAD tools](cases/bim-footprints/README.md) trace a slab from IFC to a local plan, compare two projected storeys and export DXF outlines with holes. Use the Estonian model (© Esplan, CC BY 4.0) or supply a polygon for drawing export.

The [3D city model tools](cases/city-models/README.md) compare roofs and building volumes across three levels of detail in Delft (© 3DBAG by tudelft3d and 3DGI). Export a screened OBJ mesh or check a small triangle mesh of your own.

The [LiDAR tools](cases/lidar-heights/README.md) estimate how high building points sit above nearby ground. Inspect a Zürich sample (© swisstopo) by grid cell or profile, vary the ground search radius, or check a small classified point sample of your own.

The [participation tools](cases/participation/README.md) compare online and in-person survey counts in Madrid, preserve a mobile exception and show how much of the archive has both channel counts. Use approved aggregate totals from another consultation to bound the effect of unknown channels and check an invitation response rate when the denominator is known.

## Compare queue choices at two counters

The [Mesa experiment](cases/queue-choice/README.md) compares random line choice, joining the shorter line and sharing a single line. Supply quarter-hour arrival counts or try a profile based on Hamburg bicycle detections. Change service time and arrival timing, inspect waits by quarter or compare 20 seeds. All queue behavior is hypothetical.

## Check sensor timing before using a peak count

The [sensor coverage server](cases/sensor-coverage/README.md) compares bicycle detections with result timestamps for a week in Hamburg. Inspect each quarter hour, find the busiest rolling window or audit a short count series from your own sensor. Missing observations remain distinct from recorded zeros.

## Compare measured sound levels

The [environmental noise server](cases/environmental-noise/README.md) compares monthly day, evening, night and overall levels across 31 Madrid station codes in 2024 and 2025. Inspect a station, rank a month or compare two months with missing readings and changed labels shown separately. A fourth tool combines consecutive sound levels supplied by the caller.

## Compare electricity demand across buildings

The [electric load server](cases/electric-load/README.md) uses pandapower and OpenDSSDirect.py to check hourly grid imports for four sites in Konstanz. Their joint peak was 282.870 kW over 640 common unflagged hours in September 2016. Inspect a day, change the coverage policy or compare your own aligned readings in W, kW or MW. The result is a profile summary without a network capacity assessment.

## Compare office lighting schedules

The [Chicago small office case](cases/building-energy/README.md) runs an annual reference simulation, compares electricity and gas under four weekday lighting schedules and returns hourly profiles for peak days. Moving from 90% to 60% of installed lighting during office hours lowers modelled annual electricity by 4,047 kWh while gas input rises by 1,202 kWh. These results retain the original equipment warnings and do not establish savings at a real property.

## Explore historical shaking at Mexico City Metro stops

The [ShakeMap overlay](cases/shaking-exposure/README.md) compares 195 Metro line stops with historical modelled shaking from 19 September 2017. Inspect a line, change the intensity cutoff or submit your own coordinates. The offline server includes both extracts and reports points outside the study area as unknown. The overlay does not assess damage or safety.

## Compare air temperatures in Mexico City

The [2024 REDMET case](cases/urban-temperature/README.md) lists station coverage, compares two stations at matching times and shows a 24-hour profile. In May, Merced averaged 3.19 °C warmer than Pedregal across 416 matched hours out of 744. The server reads a locally supplied public archive and reports the gaps alongside every comparison.

## Compare district land use

The [England land-use server](cases/england-land-use/README.md) searches 309 districts, compares hectares and shares across 13 groups, and tests hypothetical transfers at fixed area. It runs offline with April 2022 statistics. Manchester had a higher developed share than Birmingham despite having fewer developed hectares. The [stdio result](cases/england-land-use/evidence/stdio.json) records the difference and the limits of the comparison.

## Try a synthetic route over MCP

Start with [`check_sumo_hello_inputs`](cases/sumo-reference-hello/trip.md#check-the-inputs) to verify the synthetic files and their required units. Use [`inspect_sumo_hello_route`](cases/sumo-reference-hello/binding.md) to examine the network and [`run_sumo_hello_trip`](cases/sumo-reference-hello/trip.md) to compare the original server with [native SUMO](cases/sumo-reference-hello/README.md#run-the-native-trip). The car travelled 496 m in 49 simulated seconds. The [four host exercises](cases/sumo-reference-hello/handoff.md) cover a valid trip and three failures. This tutorial runs separately from the municipal traffic experiments.

## Reproduce and contribute

The [Odense/Utrecht SWMM drainage-capacity case](cases/two-city-swmm/README.md)
is available on `main` after [PR #45](https://github.com/polisplexity/urban-mcp/pull/45).
It joins published hydraulic models with observed DMI/KNMI rain and reuses the
original PySWMM MCP. The [overflow screen](cases/two-city-swmm/overflow.md)
shows which nodes cross a chosen threshold and where the reported peak rate
changes despite identical displayed volumes. Both cities exercise all 28 tools, eight resource families
and the prompt. The November suites passed 176/160 checks. The [December
replay](cases/two-city-swmm/evidence/local-replay-20261216.json) passed 181/165.
All four recorded November host runs reproduce numerical artifacts. Both
full Hermes tasks omit live runoff and their prose fails review. Separate
live-field probes retain those original verdicts.
Read the [findings](cases/two-city-swmm/findings.md) and master for exact scope.
The [integration receipt](docs/integration/2026-11-11-swmm-main.json) binds
reviewed source/evidence identities and verified `main` CI.
Field forecasts and final-product qualification remain unadmitted.
[Issue #46](https://github.com/polisplexity/urban-mcp/issues/46) requests an
independent person's third-city reproduction.

The [Bologna/Ingolstadt SUMO experiment](cases/two-city-sumo/README.md) is available on `main` after [PR #43](https://github.com/polisplexity/urban-mcp/pull/43). It harvests licensed historical city models, reuses original SUMO MCP functions, and compares a 30 km/h corridor works scenario with full trip/censor/teleport accounting through Docker, MCP, Codex and Hermes. See [source review](cases/two-city-sumo/upstream-audit.md), [findings](cases/two-city-sumo/findings.md) and the master for actual evidence and limits. The [integration receipt](docs/integration/2026-11-10-sumo-main.json) records source/evidence equality and CI. Native model problems and host prose verdicts remain explicit; no current forecast or final-product qualification is implied.

The [two-city historical vegetation case merged in PR #42](https://github.com/polisplexity/urban-mcp/pull/42) is available on `main`. Its [guide](cases/two-city-vegetation/README.md) reuses the audited original GDAL MCP and now adds eleven municipal operations. [Land cover around a point](cases/two-city-vegetation/radius.md) compares two circle boundary rules on the same 2021 raster. [District windows](cases/two-city-vegetation/district-windows.md) measure polygon overlap in both cities. The November suites passed 110/131 checks. The December [patch replay](cases/two-city-vegetation/evidence/patch-replay-20261216.json) passed 270/621 checks across 22 tools, 17 synthetic regressions and 69 original-server tests. All four recorded Codex/Hermes observations reproduce artifacts, full CSV pages and answer JSON. The Codex brief passed in Helsinki and exceeded the length limit in Amsterdam. Both broader Hermes briefs failed factual review. [Findings](cases/two-city-vegetation/findings.md), [verdicts](cases/two-city-vegetation/evidence/narrative-review.json), [integration receipt](docs/integration/2026-11-10-vegetation-main.json).

Vegetation is modeled **2021** data with aggregate **2025** population, not current canopy, park access or heat exposure. The [data prerelease](https://github.com/polisplexity/urban-mcp/releases/tag/data-vegetation-20261110) preserves rights/hashes. Independent-person third-city qualification is pending; issue #41 remains the separate walking task.

```sh
git clone --branch main https://github.com/polisplexity/urban-mcp.git
cd urban-mcp
git rev-parse HEAD
python -m pip install -r requirements-dev.txt
python tools/validate.py
python -m unittest discover -s tests
```

Then follow the selected case's Docker guide above. Metadata CI is a separate stage; each executable case has real native/MCP checks. Deterministic reproduction needs no LLM account. Host tests use an existing privately authenticated agent and an independent data mount. [Client configuration](tools/client_config.py), [blind host runner](tools/run_agent_check.py), [agent runbook](docs/agents/day-zero.md).

The November walking suites passed 84 checks in Helsinki and 83 in Amsterdam. The December candidate passed 100 and 99 across all 15 historical tools, resource families and prompt, plus 52 package, runtime and transfer tests. All four [archived Codex/Hermes observations](cases/two-city-walking/issue-39.md) reproduced native artifacts and passed the targeted threshold and path checks. The Codex briefs passed review. The broader Hermes commentary remains qualified. The results describe mapped objects in bounded study areas. They cannot establish pupil access, wheelchair access, verified entrances, public admission or observed travel times.

A contribution joins original software/API, a justified interface delta, exact sources and rights, preparation, a municipal question, reproducible startup, native/MCP comparison and reviewed host evidence. A portal link or successful container startup is insufficient. [Contribution guide](CONTRIBUTING.md), [roadmap](docs/roadmap.md), [public tasks](docs/tasks.md), [research registry](registry/tools.json), [data matrix](docs/data/tool-data-matrix.md).

New documentation, tasks, code comments and reports are in English. Historical research and observed evidence retain their original language and bytes. Original code is MIT licensed; upstream tools and datasets retain their terms. OSM-derived snapshots and databases are ODbL-1.0, © OpenStreetMap contributors. Keep credentials, private product code, operator data and bulk caches outside Git. Public recipes, provenance, reviewed evidence and useful failures let anyone repeat and improve the work.
