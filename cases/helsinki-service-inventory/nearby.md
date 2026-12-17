# Which registered services lie within 1,200 metres?

From longitude 24.94, latitude 60.17 in Helsinki, a 1,200 m search finds
two public libraries. A square with the same reach along each axis
also picks up Jätkäsaari Library, 1,541 m away. A resident asking about
distance would get an extra, incorrect result from the square alone.

## Try the query

Follow the [inventory setup](README.md#reproduce-from-main-in-docker).
After preparation, use `service_catalog` to confirm the exact service IDs.
Call [`nearby_services`](../../urban_mcp_case/server.py) with these arguments.

```json
{"longitude":24.94,"latitude":60.17,"service_ids":[813],"radius_m":1200}
```

| Query | Snapshot result, nearest first | What it tests |
| --- | --- | --- |
| 813, public libraries | Helsinki Central Library Oodi 453.874 m, Rikhardinkatu Library 555.251 m | Two of 46 registered points |
| 703, health stations | Viiskulma Health Station 1,104.738 m | One of 23 points |
| 813, 703, 813 with limit 2 | Both libraries, three matches before the limit | Union by unit ID and explicit truncation |
| 813 within 1 m of the same origin | No matches | Empty list with zero total |
| 813 at Oodi's coordinates | Oodi at zero and a second library within 1,000 m | Default radius and default limit of ten |
| 459 and 494 at unit 80795 within 1 m | One point matching both IDs, no unique district | Keeps the point and counts one other unusable location separately |

[Six requests and responses](evidence/nearby-20261216.json) include the
origin, snapshot, manifest digest, unrounded input coordinates, district
IDs where available and counts before limiting. Display decimals serve
reproduction. They do not establish survey precision.

## Choosing a binding for the inventory

The existing inventory selects registered points by exact service ID and
counts them by district. Here the selection stays the same while the
question changes to distance from an origin. The comparison for
[#20](https://github.com/polisplexity/urban-mcp/issues/20) uses the same
46 library locations on both paths.

| Interface | Operation and evidence | Reuse decision |
| --- | --- | --- |
| [GeoPandas](https://geopandas.org/en/stable/docs/reference/api/geopandas.GeoSeries.distance.html) with Shapely | The native check projects the original registry coordinates, measures point distances, then compares all six ordered selections and counts with stdio. | Existing BSD 3-Clause packages. Keep this separate calculation as a check. |
| [GDAL MCP at 418f401](https://github.com/JordanGunn/gdal-mcp/tree/418f401c7987e388eaaee6ad13289798a1ff69b6) | Ran `vector_reproject` and `vector_query` on the library inventory. The metric square returns IDs 8154, 45317 and 51342. The circular query excludes 45317. | Retain the MIT server and its notices. Add exact filtering and ranking in the municipal adapter. Dependencies have separate terms. |
| [OpenStreetMap MCP](https://github.com/jagan-shanmugam/open-streetmap-mcp) | Documents `find_nearby_places` for points of interest. OSM categories and identities would need a crosswalk to Helsinki units. | MIT code. [OSM attribution and ODbL](https://www.openstreetmap.org/copyright) apply separately to its data. No OSM data used here. |
| [GIS MCP](https://github.com/mahdin75/gis-mcp) | Documents `sjoin_nearest_gpd` for nearest neighbours. Selecting every unit in the disk requires a radius filter and a separate total before limiting. | MIT code. No additional server needed for this fixture. |
| [QGIS MCP](https://github.com/jjsantos01/qgis_mcp) | Documents `execute_processing` with a QGIS desktop session. Reproduction would need an algorithm, version, layer bindings and session setup. | Reuse rights for this bridge unconfirmed. No code copied. |

Only the native and GDAL MCP paths ran here. The other three entries
describe published interfaces reviewed on 16 December 2026. They carry
no compatibility or qualification claim.

## Data, limits and repeatability

The [recipe](recipe.json) links the paged municipal unit, service and
district sources. The [locked archive](snapshot.lock.json) supplies snapshot
`20261110T112344Z-500b5c`. Credit [City of Helsinki Service Map](https://servicemap.hel.fi)
under [CC BY 4.0](https://www.hel.fi/palvelukarttaws/restpages/index_en.html).
The derived examples filter, project, measure and order those records.
The parent preparation includes population data from City of Helsinki,
Urban Research and Statistics and Statistics Finland. This search uses no
population weighting.

- Required fields are stable unit IDs, names, point coordinates, service
  memberships, the service ID/name catalogue and district geometry with
  declared CRS. The prepared inventory supplies the optional district
  assignment. The [implementation](../../urban_mcp_case/nearby.py) verifies
  source and preparation integrity before reading the metric layers.
- Supply one to ten positive service IDs. Duplicates collapse and any exact
  match qualifies. Missing geometry contributes to the exclusion count.
  An empty filter or unknown ID fails. The search never expands a hierarchy.
- Supply WGS84 longitude first. The projected district envelope screens
  the origin without asserting polygon membership. Euclidean distances use
  EPSG:3067. The inclusive radius accepts 1 to 10,000 integer metres.
  Sort on full distance and numeric unit ID before rounding, returning
  1 to 20 rows at most as requested. Co-located units keep separate IDs.
- A new municipality needs its own source rights, registry, catalogue,
  boundaries, local metric CRS and checked examples. To assess access,
  obtain entrances, network restrictions, schedules, eligibility and
  capacity from the relevant operators. This tool cannot establish travel
  time, current operation or service sufficiency.

Run `docker compose --profile municipal run --rm inventory test` after
the setup. The [stdio suite](../../urban_mcp_case/mcp_check.py) writes
`.urban-mcp/helsinki/evidence/nearby.json`. CI compares it byte for byte
with the [fixture](evidence/nearby-20261216.json). The calculations share
projection libraries and source data. This is computational reproduction
only. No calibration, agent evaluation or independent municipal validation
was performed for this tool.
