# León and Celaya mobility cases

Desk checks performed on 20 December 2026. The León case identifies a transfer to observe in the field. The Celaya case checks how one hypothetical street closure changes two modeled walks to the future railway station area. Both use real locations. These cases are research evidence and confer no municipal endorsement or Urban MCP qualification.

## León · RI-01 to L-01 at Terminal San Jerónimo

The [TÜI directory](https://www.leon.gob.mx/movilidad/articulo.php?a=102) and [RI-01 map](https://www.leon.gob.mx/modulos/img/adjuntos/adjuntos-1170.pdf) show the feeder between Real del Castillo and Terminal San Jerónimo. The municipal map labels Jardín Místico at the Real del Castillo end and distinguishes the return leg toward the terminal. The [trunk directory](https://leon.gob.mx/movilidad/articulo.php?a=93) and [L-01 map](https://leon.gob.mx/movilidad/iframe.php?i=114) show that the L-01 leaves this terminal toward Terminal Delta. The municipal [L-01 schematic](https://leon.gob.mx/modulos/img/adjuntos/adjuntos-248.pdf) provides named intermediate stops, including Los Gómez and Parque Hidalgo. Those documents establish the shared terminal at route level.

The municipality embeds a [map](https://www.google.com/maps/d/embed?mid=1VadLQOsoZR_wPoj8_03_yz79Uo488Ko) whose [KML download](https://www.google.com/maps/d/kml?mid=1VadLQOsoZR_wPoj8_03_yz79Uo488Ko&forcekml=1) was inspected as XML. It contained separately labeled outbound and return lines for L-01 with 70 and 69 vertices, plus two endpoint markers. The map establishes route geometry and approximate terminal locations. The KML markers provide no platform assignment. The RI-01 source publishes a drawn route in a PDF. A 2024 [federal/WRI publication](https://www.gob.mx/cms/uploads/attachment/file/927342/La_Digitalizacio_n_del_Transporte_Pu_blico_en_las_ciudades_Mexicanas.pdf#page=85) documents the earlier development of static GTFS and publication in Google Maps. This review did not locate a current downloadable, licensed feed with platform assignments for these services. The municipal maps and Google export are linked as documentary sources. Their files are excluded because reuse terms for the route geometry were not established.

For reusable terminal geometry, an [OSM API extract](https://api.openstreetmap.org/api/0.6/map?bbox=-101.67550,21.14820,-101.67240,21.15090) contained [station 1383316939 v1](https://www.openstreetmap.org/way/1383316939), [Andén A 1383316951 v1](https://www.openstreetmap.org/way/1383316951) and [Andén B 1383316950 v1](https://www.openstreetmap.org/way/1383316950), all timestamped 2025-05-03T19:18:48Z. The platforms have `layer=1`. The extract contains a bus relation for L-03 and no bus relations for RI-01 or L-01 within the returned objects. Neither platform record assigns the target services. The extract was checked for the station label, platform refs and bus relation refs. © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).

The [TÜI timetable](https://www.leon.gob.mx/modulos/img/adjuntos/adjuntos-1169.pdf) lists departures from Real del Castillo at **07:30, 10:10 and 13:50**. The [L-01 timetable](https://leon.gob.mx/modulos/img/adjuntos/adjuntos-1645.pdf) lists average weekday intervals toward Delta of **10 min between 07:00 and 08:00** and **12 min between 08:00 and 09:00**. These are published service figures. Observe the 07:30 feeder after confirming that it runs on the selected weekday and where it unloads. There is no defensible estimate of the transfer walk or actual waiting time from these sources.

In the field, start a timer at RI-01 alighting and stop it on joining the L-01 queue or reaching the boarding point toward Delta. Note the exact points, path, changes in level and any step-free detour. Record stopped time at crossings or conflicts and time waiting for the bus after reaching its queue as separate observations. Repeat across arrivals before comparing transfer times. This desk check has no field observations.

| León asset retrieved 2026-12-20 | SHA-256 |
| --- | --- |
| RI-01 map PDF | `1ee38a102c13660b501d4aee250ece011a9f058a4c1c7c0e51c9177a8cf8b361` |
| TÜI timetable PDF | `fa649e38e4b2e0a4e56677383ea3f439d72984ea08443b9af503a843513226d6` |
| L-01 timetable PDF | `603870416759cec15eac50de5bc9ffa3b76fc2a1f3d1458713ad0f66f33ffac5` |
| L-01 KML | `a2467a2d2b1b5dad1c739d9497e9f67ad09822efb0c983b6cedde68f3675f75d` |
| OSM XML API extract, including metadata | `58cedb2ee70944b2be27c7c58e6361e7da0392bf25d0329aa4f95f76b46f86a8` |

## Celaya · Walking from the bus terminal and historic center

The [Celaya municipality announcement of 26 June 2025](https://www.celaya.gob.mx/sin-categorizar/2025/confirmado-celaya-tendra-estacion-del-tren-de-pasajeros/) places the project at the former railway station and Ferromex site around Alameda and San Antonio. The [Nodo Guanajuato comparator](https://gto.rgmx.global/lab/celaya/) uses Héroe de Nacozari × Álvaro Obregón as a **provisional street-level destination**. The graph dataset identifies all three intersections by their intersecting street tags.

| Role | Modeled intersection | OSM node |
| --- | --- | --- |
| Central de Autobuses | Antonio Plaza × Eduardo Jordán | [2374444171](https://www.openstreetmap.org/node/2374444171) |
| Centro Histórico | Francisco I. Madero × Álvaro Obregón | [1974202530](https://www.openstreetmap.org/node/1974202530) |
| Railway station area | Héroe de Nacozari × Álvaro Obregón | [1973969810](https://www.openstreetmap.org/node/1973969810) |

The undirected graph uses allowed classes of mapped streets and paths, filtered by `foot` or `access`, `sidewalk=no`, `area=yes` and the street-name prefixes specified in the comparator. Each consecutive-node link is weighted by its projected length in WGS 84 / UTM zone 14N (`EPSG:32614`). The four shortest paths were rerun on the full archived graph of **10,929 nodes and 13,832 edges**. One **52.73 m** edge of Álvaro Obregón between Guanajuato and Sinaloa was removed, between [node 1973969800](https://www.openstreetmap.org/node/1973969800) and [node 1974203718](https://www.openstreetmap.org/node/1974203718). Both baselines use that edge. Both detours avoid it. Every path matched the published coordinates and length to the displayed centimeter. The public asset downloaded on 20 December was byte-identical to the preserved publication copy.

| Origin | Baseline | With closure | Added by closure |
| --- | ---: | ---: | ---: |
| Central de Autobuses | 2,395.73 m · 35.9 min | 2,591.40 m · 38.9 min | 195.67 m · 2.9 min |
| Madero × Obregón | 979.62 m · 14.7 min | 1,288.81 m · 19.3 min | 309.19 m · 4.6 min |

The assumed speed is 4 km/h. Delta times are calculated from the distance difference before rounding the minutes. The historic-center origin remains closer under both modeled conditions and incurs the larger detour. These estimates exclude crossing delays, grades, works, bus schedules and conditions of individual sidewalks. A field visit should locate the useful terminal exit and historic-center bus stop, verify pedestrian continuity and crossing delays, and confirm the planned station entrance with the project authority before reusing the modeled destination.

### Reproduce

From the Urban MCP root, with Python 3.11 and `pyproj==3.7.2` (PROJ 9.5.1 in the reference run), fetch and verify the public asset. Use `curl.exe` in Windows PowerShell.

```sh
curl -fL https://gto.rgmx.global/lab/celaya/data.js -o celaya-data.js
python cases/leon-celaya-mobility/check_celaya.py celaya-data.js
```

This checks the published asset SHA-256, remeasures its four polylines, verifies the shared destination and the presence or absence of the altered edge, and calculates time at 4 km/h. With `networkx==3.6.1` and the matching Overpass JSON or gzipped JSON, rerun shortest-path selection by adding `--network <path-to-snapshot>`. The original capture used Overpass API `0.7.62.11 87bfad18` and returned 5,802 ways. Its OSM base timestamp was `2026-12-18T02:04:46Z` and its gzip SHA-256 was `6976c11f6d21d252869f2a83900d42f50a33517770d65503b4b354e592cbe947`. The original graph extract is outside this repository. Historical requests to public Overpass servers during this check returned errors or an HTML response, so independent recovery of the exact full graph from those servers remains unverified. The public four-route geometry check remains reproducible from `data.js`.

Original Overpass selection, with the bounding box in south, west, north, east order:

```text
[out:json][timeout:90];
(way["highway"](20.496,-100.842,20.557,-100.788);
 way["railway"="rail"](20.496,-100.842,20.557,-100.788););
out geom;
```

Geographic inputs and derived graph and route geometry are © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The portal prints the map credit and publishes its derived map asset. The repository license applies to the checker code. The case includes no bulk source data.

## Validation on 20 December 2026

- `python tools/validate.py` passed. The full `python -m unittest discover -s tests` run passed all 743 tests after supplying the pinned geographic dependencies and using a Windows environment that allowed the filesystem link tests. The initial restricted run had missing-dependency and filesystem-permission failures.
- The Celaya checker passed with the public asset alone and with the archived full graph on Windows, Python 3.11.9. The León check reviewed the municipal route and timetable PDFs, counted the features in the linked KML and inspected the attributed OSM XML.
- Urban MCP `walking_status` returned Helsinki and Amsterdam as the supported reference cities. The case adds desk evidence and an independent checker, with no changes to the installed walking adapter, its supported coverage or any production deployment.
