# Which Helsinki service categories have usable locations?

A search for Finnish-language pre-primary education returns service ID
861. The catalogue reports 465 units for Helsinki. The captured municipal
registry contains **260 distinct units** explicitly tagged with 861. All
260 have points and a unique district. All 34 districts have at least one.

Use 260 to reproduce the exact-ID inventory. The cause of the difference
is unresolved. The data do not establish that 205 sites are missing.
Ask the publisher for the counting rules, the category hierarchy and the
effective dates before reconciling the totals.

## Follow a category into the inventory

After [snapshot restoration and preparation](README.md#reproduce-from-main-in-docker),
call the following tools in order. The checks run offline.

| Tool | Arguments | Result for this capture |
| --- | --- | --- |
| `service_catalog` | `{"search":"pre-primary education in Finnish"}` | Find the source category and its names. |
| [`discover_service_data`](../../urban_mcp_case/discovery.py) | `{"search":"861"}` | Check published and observed counts, usable points, district coverage, archive and credits. |
| `inventory_by_district` | `{"service_ids":[861],"run_id":"education-861"}` | Inspect the district CSV, map and totals for the direct matches. |

Discovery accepts a case-insensitive substring of any English, Finnish
or Swedish name, or an exact numeric ID as text. Omit the search for
all categories. The first page defaults to 20 rows. Use `limit` from 1
to 100 and pass `next_offset` as `offset` with the same query until it
returns null. Order is ascending by service ID. A search with no matches
returns an empty list. A missing municipal count remains null.

## What the archive supports

Of 1,113 categories, 794 have direct Helsinki registrations, 780 have
at least one usable point and 779 have at least one point assigned to
a district. For 319 categories the published Helsinki count is absent
and no direct match appears. Sixteen published totals differ from the
direct counts. One unit can offer several services, so adding counts
across categories would double-count some locations.

| Service | Published | Direct units | Points | Assigned units | Districts |
| --- | ---: | ---: | ---: | ---: | ---: |
| 813 · Public libraries | 46 | 46 | 46 | 46 | 30 |
| 703 · Health stations | 23 | 23 | 23 | 23 | 21 |
| 861 · Pre-primary education in Finnish | 465 | 260 | 260 | 260 | 34 |
| 878 · Libraries at educational institutions | Unknown | 0 | 0 | 0 | 0 |
| 962 · Shared transport, rideshare | 1 | 1 | 0 | 0 | 0 |
| 494 · Cold storage space rental | 2 | 2 | 1 | 0 | 0 |

The last three rows illustrate different limitations. A category can lack
a direct local match, a registered unit can lack a point, and a usable
point can lack a unique district. These conditions cannot establish
absence of service, demand, opening hours, accessibility or capacity.

## From a discovery record to specific bytes

1. Finland's [open data catalogue](https://avoindata.suomi.fi/data/en_GB/dataset/paakaupunkiseudun-palvelukartan-rest-rajapinta)
   identifies the metropolitan Service Map and several interfaces. The
   catalogue covers a wider area than the Helsinki selection. Its WFS
   layers could support a separate point query, but would require a
   reviewed mapping for category IDs, counts and district geometries.
   The [2017 regional catalogue](https://www.hel.fi/static/hel2/ksv/julkaisut/los_2017-3.pdf#page=24)
   also points to an older REST interface. Neither record pins this sample.
2. The [recipe](recipe.json) selects the [backend API](https://api.hel.fi/servicemap/v2/).
   It binds 12 service pages (IDs, translated names and the returned
   municipal count where supplied), 125 Helsinki unit pages (12,455 IDs,
   service lists and locations) and one district page (34 polygons).
   The capture includes `unit_count` even though the service query requests
   ID and name. A future source may omit it. A missing value is never
   imputed from unit rows. No hierarchy is expanded.
3. The [lock](snapshot.lock.json) identifies the [762,389-byte ZIP](https://github.com/polisplexity/urban-mcp/releases/download/data-helsinki-20261110/helsinki-inventory-20261110.zip)
   acquired 10 November 2026, snapshot `20261110T112344Z-500b5c`. The
   [reader](../../urban_mcp_case/sources.py) verifies receipt and page
   hashes, pagination, IDs and attribution. The new operation also checks
   the active receipt against the archive lock, byte length, ZIP digest,
   timestamps, licence and initial queries. It never fetches a supplied URL.
4. [Preparation](../../urban_mcp_case/analysis.py) assigns valid WGS84
   points by polygon containment and preserves rejections. Discovery
   groups by exact ID, counts each unit once per category and keeps points
   without a unique assignment. Its district count uses distinct assigned
   district IDs. No population is allocated or used as a denominator.

Credit [City of Helsinki Service Map](https://servicemap.hel.fi) for
the filtered, joined and aggregated data under [CC BY 4.0](https://www.hel.fi/palvelukarttaws/restpages/index_en.html).
The parent archive includes 2025 population statistics from City of
Helsinki, Urban Research and Statistics and Statistics Finland under
[CC BY 4.0](https://stat.fi/en/about-us/get-to-know-statistics-finland/legislation/terms-of-use).
Keep both credits when redistributing the archive.

## What other catalogues contribute

For [#12](https://github.com/polisplexity/urban-mcp/issues/12), four
discovery lists were reviewed on 16 December 2026. None served as an
executable interface or evidence of Helsinki coverage.

| Catalogue | Use in a search | Reuse boundary |
| --- | --- | --- |
| [APA Technology Division](https://github.com/APA-Technology-Division/urban-and-regional-planning-resources) | Find public planning data portals and vendors. | CC0-1.0 list. Check each provider's rights. |
| [durbanitas](https://github.com/durbanitas/awesome-urban-planning) | Find open data platforms and mapping tools. | CC0-1.0 list. A viewer alone cannot supply the locked unit rows. |
| [Ireliya](https://github.com/Ireliya/Awesome-Urban-Planning-Agents) | Find planning-agent literature and tasks. | List reuse rights unconfirmed. No material copied. |
| [sacridini](https://github.com/sacridini/Awesome-Geospatial) | Locate geospatial bindings including GeoPandas, used in the native check. | CC0-1.0 list. The linked software has separate licences. |

The existing MCP catalogue returns labels. The GDAL MCP tools can inspect
a prepared layer but cannot recover categories absent from that layer.
The new operation joins the complete source taxonomy to all units before
counting the usable subset. No additional provider or package is required.

## Reproduction and refusal

The [stdio test](../../urban_mcp_case/mcp_check.py) checks all 12 result
pages against a separate direct scan of the source and the metric
GeoPackage. It verifies three languages, the exact ID and empty searches,
invalid arguments and recovery after withholding the ZIP. It also follows
861 through the existing catalogue and district inventory. The [compact
fixture](evidence/service-discovery-20261216.json) includes the source
chain, six examples, discrepancy IDs and a digest of the ordered rows.
The complete rows stay in the workspace under `evidence/service-coverage.json`.

A catalogue URL without a licensed lock fails the [asset checks](../../tests/test_service_discovery.py).
If the ZIP is absent or differs, restore the verified snapshot in a new
workspace and prepare again. A live acquisition cannot silently reuse
the pinned archive's provenance. For a new city, obtain local category
definitions, district geometry, the CRS, exact source queries, dates,
licence, redistribution rights and a separate reviewed lock. The checks
establish computational agreement on one snapshot. Agent evaluation and
independent validation remain open.
