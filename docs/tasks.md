# Public contribution tasks

## Current qualification priority

[Issue #41: independent third-city walking reproduction](https://github.com/polisplexity/urban-mcp/issues/41) is required before final-product promotion. Use the [walking reproduction guide](tasks/walking-third-city.md) to check the software and identify the work needed for a new municipality. A person outside the original implementation/initial test team must harvest another city's inputs, run the complete native/MCP case and both hosts, and submit public evidence for review. The [policy](product-qualification.md), [qualification register](../registry/product-qualification.json) and [master](../MASTER_TEST_RECORD.md) keep that stage pending. Initial developer-operated cases and another model run by the same team do not satisfy it.

For [issue #44](https://github.com/polisplexity/urban-mcp/issues/44), the
[SUMO reproduction guide](tasks/sumo-third-city.md) includes an offline check
of the publisher's original configuration against a proposed municipality's
files and experiment window. Independent execution and review remain pending.

SWMM [issue #46](https://github.com/polisplexity/urban-mcp/issues/46) and its
[checklist](tasks/swmm-third-city.md) request an independent person's third-city
reproduction of the [Odense/Utrecht case](../cases/two-city-swmm/README.md),
integrated into `main` in PR #45. Native/MCP reproduction, source rights,
two-host artifacts, task coverage and prose require separate evidence. The
original Hermes omissions and failed prose remain visible; numerical matches
do not admit them. This task does not replace walking #41 or SUMO #44.

## Review order for the 36 open issues on 16 December 2026

Start with the first item that has an actionable step. Check its live issue and linked work first. If it needs an outside contributor, missing data or a prerequisite, record the exact gap and continue with the next available item. Order indicates where to look next. It does not certify completion. The [live issue list](https://github.com/polisplexity/urban-mcp/issues?q=is%3Aissue%20is%3Aopen) determines whether an item is still open.

The first three tasks require an independent person for acceptance. The next three already have implementation evidence to review. [SUMO Hello](../cases/sumo-reference-hello/README.md) is a separate synthetic example. For the 23 research topics, each suggested operation is a starting point. Compare alternatives and existing bindings, identify permitted inputs and missing operator data, and document preparation, a reproducible example and limits. Retain the full scope of each linked issue.

| Order | Issue | Group | Next evidence to review |
| ---: | --- | --- | --- |
| 1 | [#41 · Walking in a third city](https://github.com/polisplexity/urban-mcp/issues/41) | Reproduction | Check the public handoff against the full historical interface. An independent operator must supply a new city and both host runs. |
| 2 | [#44 · Historical traffic in a third city](https://github.com/polisplexity/urban-mcp/issues/44) | Reproduction | Review the SUMO checklist for demand, signal programs and exclusions. Reserve the external run and verdict for the contributor. |
| 3 | [#46 · Drainage in a third city](https://github.com/polisplexity/urban-mcp/issues/46) | Reproduction | Review model rights, [check gauge assignments and hourly rain](tasks/swmm-third-city.md), then compare native and MCP diagnostics. A separate operator must run the third model. |
| 4 | [#33 · Helsinki inventory](https://github.com/polisplexity/urban-mcp/issues/33) | Case review | [Review of PR #37 and district evidence](../cases/helsinki-service-inventory/review-20261216.md). Maintainers can assess the outstanding checklist item and the recorded host ranking error. |
| 5 | [#34 · Walking in two cities](https://github.com/polisplexity/urban-mcp/issues/34) | Case review | [PRs #38 and #40, source dates and library access](../cases/two-city-walking/review-20261216.md). Admission, entrances and pedestrian restrictions still need local evidence. |
| 6 | [#36 · First municipal reproduction](https://github.com/polisplexity/urban-mcp/issues/36) | Case review | [Windows client replay and historical host review](../cases/helsinki-service-inventory/client-reproduction.md). Community reproduction and review remain open. |
| 7 | [#2 · Operation contracts](https://github.com/polisplexity/urban-mcp/issues/2) | Foundations | [Helsinki operation fields, selection controls and workspace decisions](rfcs/0001-inventory-operation.md). The RFC remains open for other operations. |
| 8 | [#9 · Data acquisition](https://github.com/polisplexity/urban-mcp/issues/9) | Foundations | [Archive checks, Helsinki population request and soil and weather alternatives](data/acquisition-review.md). Verify rights and availability for each new input. |
| 9 | [#3 · Reference assets](https://github.com/polisplexity/urban-mcp/issues/3) | SUMO Hello | [Six verified inputs and EPL-2.0 scope](../cases/sumo-reference-hello/README.md). Reuse the prebuilt network. Runtime and municipal claims are outside this check. |
| 10 | [#4 · Native input binding](https://github.com/polisplexity/urban-mcp/issues/4) | SUMO Hello | [Inspect the route, parsed settings and upstream call plan](../cases/sumo-reference-hello/binding.md). Simulation and comparison remain separate steps. |
| 11 | [#5 · Native baseline](https://github.com/polisplexity/urban-mcp/issues/5) | SUMO Hello | [Replay the 49 s synthetic trip](../cases/sumo-reference-hello/README.md#run-the-native-trip) with resource, missing configuration, cleanup and repeat checks. |
| 12 | [#6 · MCP comparison](https://github.com/polisplexity/urban-mcp/issues/6) | SUMO Hello | [Run the trip through the original server](../cases/sumo-reference-hello/trip.md) and verify the native match, missing configuration, cancellation and shutdown. |
| 13 | [#7 · Independent agent exercise](https://github.com/polisplexity/urban-mcp/issues/7) | SUMO Hello | [Four isolated exercises](../cases/sumo-reference-hello/handoff.md) pass at protocol level. A separate agent must return the trip artifacts or a precise blocker. Review the trace and claims. |
| 14 | [#29 · GIS and geoprocessing](https://github.com/polisplexity/urban-mcp/issues/29) | Existing cases | [Audit district assignments](../cases/helsinki-service-inventory/district-audit.md) with an independent point-in-polygon test. Helsinki has 26 outside points and no boundary contacts. Synthetic fixtures exercise ties. |
| 15 | [#25 · Pedestrians and crowds](https://github.com/polisplexity/urban-mcp/issues/25) | Existing cases | [Select candidate count sites and summarize supplied passages](../cases/two-city-walking/pedestrian-counts.md). Measured flow at these sites remains unknown. |
| 16 | [#23 · Mobility and transport](https://github.com/polisplexity/urban-mcp/issues/23) | Existing cases | [Review corridor delays by scheduled departure](../cases/two-city-sumo/departures.md) with unchanged demand, completion states and teleport exclusions. Current field evidence remains unavailable. |
| 17 | [#10 · Drainage and flooding](https://github.com/polisplexity/urban-mcp/issues/10) | Existing cases | [Screen paired overflow volumes, peak rates and durations](../cases/two-city-swmm/overflow.md). Surface extent still requires a verified terrain model, time-resolved exchange and separate observations. |
| 18 | [#17 · Urban ecology](https://github.com/polisplexity/urban-mcp/issues/17) | Existing cases | [Compare vegetation patches](../cases/two-city-vegetation/patches.md) across 145 zones while retaining land, water, missing values and dates. Species movement and field validation remain open. |
| 19 | [#20 · Existing urban MCP servers](https://github.com/polisplexity/urban-mcp/issues/20) | Spatial data | [Nearby services](../cases/helsinki-service-inventory/nearby.md) compares a native distance calculation, a tested GDAL MCP extent query and three documented interfaces, with reuse terms and six Helsinki queries. |
| 20 | [#12 · Discovery catalogues](https://github.com/polisplexity/urban-mcp/issues/12) | Spatial data | [Helsinki service discovery](../cases/helsinki-service-inventory/discovery.md) follows a public record to a licensed ZIP, rejects an incomplete binding and compares all 1,113 categories with registry units. |
| 21 | [#30 · Geospatial services](https://github.com/polisplexity/urban-mcp/issues/30) | Spatial data | [District windows](../cases/two-city-vegetation/district-windows.md) verify CBS/PDOK WFS and Helsinki Service Map captures, CRS, complete source IDs, paged clipping and replay in two cities. |
| 22 | [#24 · Earth observation](https://github.com/polisplexity/urban-mcp/issues/24) | Spatial data | [Circular land-cover extraction](../cases/two-city-vegetation/radius.md) checks WorldCover class 10 using native and original MCP raster windows, two boundary rules and separate water and NoData counts. |
| 23 | [#22 · Urban morphology](https://github.com/polisplexity/urban-mcp/issues/22) | Spatial data | [Measure a supplied block or explore street enclosures](../cases/two-city-walking/blocks.md) with two MCP operations. Check local boundaries and street grades before municipal interpretation. |
| 24 | [#15 · Land use and development](https://github.com/polisplexity/urban-mcp/issues/15) | Spatial data | [Compare England's 2022 land-use figures](../cases/england-land-use/README.md) by district, trace 28 categories to 13 groups and test a hypothetical area transfer. Parcel feasibility and change modelling need separate inputs. |
| 25 | [#32 · Mapping and 3D visualisation](https://github.com/polisplexity/urban-mcp/issues/32) | Spatial data | [Explore zone shares and export SVG and KML](../cases/two-city-vegetation/atlas.md) with a common legend and symbolic heights. Check support in the target viewer before distribution. |
| 26 | [#13 · Urban climate](https://github.com/polisplexity/urban-mcp/issues/13) | Further studies | [Compare 2024 REDMET air temperatures](../cases/urban-temperature/README.md) at matched station hours with coverage, gaps and observed spread. Heat attribution requires additional controls. |
| 27 | [#27 · Risk and resilience](https://github.com/polisplexity/urban-mcp/issues/27) | Further studies | [Overlay 2017 historical shaking](../cases/shaking-exposure/README.md) with Metro line stops or supplied points. Track coverage, threshold sensitivity and unknowns. Damage and loss require further inputs. |
| 28 | [#18 · Buildings and energy](https://github.com/polisplexity/urban-mcp/issues/18) | Further studies | [Compare four office lighting schedules](../cases/building-energy/README.md) with fixed Chicago weather and geometry. Check annual electricity, gas and peak days. Property inputs and calibration remain open. |
| 29 | [#26 · Electric networks](https://github.com/polisplexity/urban-mcp/issues/26) | Further studies | [Compare coincident grid imports](../cases/electric-load/README.md) through pandapower and OpenDSSDirect.py. Inspect four sites or supply aligned profiles. Network studies require operator data. |
| 30 | [#28 · Environmental noise](https://github.com/polisplexity/urban-mcp/issues/28) | Further studies | [Compare monthly Madrid sound levels](../cases/environmental-noise/README.md) with station matching and explicit exclusions. Combine supplied intervals separately. Propagation needs a source and scene. |
| 31 | [#14 · Urban context and IoT](https://github.com/polisplexity/urban-mcp/issues/14) | Further studies | [Audit a Hamburg SensorThings station](../cases/sensor-coverage/README.md) for quarter-hour coverage, result timing and rolling peaks. Check supplied counts separately. |
| 32 | [#31 · Social simulation](https://github.com/polisplexity/urban-mcp/issues/31) | Further studies | [Compare three queue rules in Mesa](../cases/queue-choice/README.md) with a Hamburg count profile or supplied arrivals. Waiting and behavior are simulated. |
| 33 | [#16 · Participatory design](https://github.com/polisplexity/urban-mcp/issues/16) | Further studies | [Check survey channel coverage](../cases/participation/README.md) for Madrid or supplied totals. Separate invitation rates, missing channels and consent limits. |
| 34 | [#19 · LiDAR and point clouds](https://github.com/polisplexity/urban-mcp/issues/19) | Further studies | [Check building points against nearby ground](../cases/lidar-heights/README.md) in Zürich or a supplied sample. Preserve class, datum and support limits. |
| 35 | [#21 · 3D city models](https://github.com/polisplexity/urban-mcp/issues/21) | Further studies | [Compare CityJSON and OBJ in Delft](../cases/city-models/README.md) by level, source polygon group and volume. Withhold failed meshes. |
| 36 | [#11 · BIM and CAD](https://github.com/polisplexity/urban-mcp/issues/11) | Further studies | [Trace IFC slabs into DXF plans](../cases/bim-footprints/README.md), compare projected storeys and retain units, identity, opening counts and map limitations. |

## Historical planning backlog

Current implementation is on `main`: [Helsinki inventory](../cases/helsinki-service-inventory/README.md), [two-city walking diagnostics](../cases/two-city-walking/issue-39.md), [Helsinki/Amsterdam historical vegetation](../cases/two-city-vegetation/README.md), [Bologna/Ingolstadt historical SUMO](../cases/two-city-sumo/README.md) and [Odense/Utrecht historical SWMM](../cases/two-city-swmm/README.md). Vegetation [issue #35](https://github.com/polisplexity/urban-mcp/issues/35) was closed by merged [PR #42](https://github.com/polisplexity/urban-mcp/pull/42). The original planning text below is historical; use the [master](../MASTER_TEST_RECORD.md) and exact case evidence for current readiness. Independent-person qualification remains pending.

El primer caso ejecutable es [Helsinki: bibliotecas y salud](../cases/helsinki-service-inventory/README.md), con cosecha, original/MCP y dos agentes. Las prioridades siguientes son accesibilidad y cobertura vegetal. Cada capacidad se admite con cosecha, resultado municipal y reproducción independiente; SUMO Hello es una referencia técnica auxiliar. Ver [criterios](cases/municipal-first.md) y [plantilla](cases/municipal-case-template.md). Las tareas de familia seleccionan operaciones/casos y datos, no ordenan implementar todo el inventario.

| Tarea | Hito |
|---|---|
| [Revisar RFC 0001 y definir campos por operacion](https://github.com/polisplexity/urban-mcp/issues/2) | M0 - RFC y contratos |
| [Definir primer municipio, pregunta y fuentes reproducibles](https://github.com/polisplexity/urban-mcp/issues/8) | M1 - Datos y binding del caso |
| [Caso municipal 1: inventario de equipamientos y poblacion](https://github.com/polisplexity/urban-mcp/issues/33) | M1 - Datos y binding del caso |
| [Caso municipal 2: accesibilidad peatonal a servicios](https://github.com/polisplexity/urban-mcp/issues/34) | M6 - Investigacion por familias |
| [Caso municipal 3: cobertura vegetal y poblacion](https://github.com/polisplexity/urban-mcp/issues/35) | M6 - Investigacion por familias |
| [Reproducir y admitir el primer caso municipal publico](https://github.com/polisplexity/urban-mcp/issues/36) | M5 - Aceptacion municipal reproducible |
| [Admitir los assets de referencia SUMO Hello](https://github.com/polisplexity/urban-mcp/issues/3) | M1 - Datos y binding del caso |
| [Mapear entradas SUMO al contrato nativo y a una operacion MCP](https://github.com/polisplexity/urban-mcp/issues/4) | M1 - Datos y binding del caso |
| [Construir sandbox Docker de SUMO y baseline nativo](https://github.com/polisplexity/urban-mcp/issues/5) | M2 - Sandbox nativo |
| [Comparar MCP SUMO existente contra el baseline](https://github.com/polisplexity/urban-mcp/issues/6) | M3 - MCP verificado |
| [Ensayar skill y operacion por un agente independiente](https://github.com/polisplexity/urban-mcp/issues/7) | M4 - Agente dia cero |
| [Revisar fuentes, credenciales y adquisicion reproducible](https://github.com/polisplexity/urban-mcp/issues/9) | M1 - Datos y binding del caso |
| [Investigar capacidad y datos: Agua drenaje e inundaciones](https://github.com/polisplexity/urban-mcp/issues/10) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: BIM CAD y diseño computacional](https://github.com/polisplexity/urban-mcp/issues/11) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Catálogos de descubrimiento](https://github.com/polisplexity/urban-mcp/issues/12) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Clima urbano y atmósfera](https://github.com/polisplexity/urban-mcp/issues/13) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Contexto urbano IoT e interoperabilidad](https://github.com/polisplexity/urban-mcp/issues/14) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Desarrollo urbano y uso del suelo](https://github.com/polisplexity/urban-mcp/issues/15) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Diseño urbano participativo](https://github.com/polisplexity/urban-mcp/issues/16) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Ecología paisaje y naturaleza urbana](https://github.com/polisplexity/urban-mcp/issues/17) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Energía urbana y edificios](https://github.com/polisplexity/urban-mcp/issues/18) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: LiDAR y nubes de puntos](https://github.com/polisplexity/urban-mcp/issues/19) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: MCP geoespacial y urbano existente](https://github.com/polisplexity/urban-mcp/issues/20) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Modelos urbanos 3D y reconstrucción](https://github.com/polisplexity/urban-mcp/issues/21) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Morfología y estadística espacial](https://github.com/polisplexity/urban-mcp/issues/22) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Movilidad y transporte](https://github.com/polisplexity/urban-mcp/issues/23) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Observación terrestre y GeoAI](https://github.com/polisplexity/urban-mcp/issues/24) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Peatones y multitudes](https://github.com/polisplexity/urban-mcp/issues/25) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Redes eléctricas y optimización energética](https://github.com/polisplexity/urban-mcp/issues/26) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Riesgo y resiliencia](https://github.com/polisplexity/urban-mcp/issues/27) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Ruido ambiental](https://github.com/polisplexity/urban-mcp/issues/28) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: SIG y geoprocesamiento](https://github.com/polisplexity/urban-mcp/issues/29) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Servicios geoespaciales y catálogos](https://github.com/polisplexity/urban-mcp/issues/30) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Simulación social y agentes](https://github.com/polisplexity/urban-mcp/issues/31) | M6 - Investigacion por familias |
| [Investigar capacidad y datos: Visualización cartográfica y 3D](https://github.com/polisplexity/urban-mcp/issues/32) | M6 - Investigacion por familias |
## SUMO development and next reproduction

[PR #43](https://github.com/polisplexity/urban-mcp/pull/43) merged the
[Bologna/Ingolstadt historical works case](../cases/two-city-sumo/README.md)
into `main`. The native/model-quality and host prose limits remain explicit.
[Issue #44](https://github.com/polisplexity/urban-mcp/issues/44) and its
[reproduction checklist](tasks/sumo-third-city.md) invite an independent person.
Contributors can review native model warnings, preserve/repair source signal
compatibility with independent field validation, or propose a distinct third
city with exact rights-reviewed demand and signal inputs. An independent
person's native/MCP/two-host evidence and accepted review are required for
final-product qualification. [Issue #41](https://github.com/polisplexity/urban-mcp/issues/41)
remains the separate walking reproduction task. Historical task titles below
retain their original wording.
