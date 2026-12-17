# Which service locations are missing from the district totals?

Helsinki's registry includes 12,455 units. In the [November snapshot](snapshot.lock.json),
32 have no usable point. Of the 12,423 points, **12,397 fall inside exactly one
district and 26 fall outside all 34 polygons**. None lie on an exact boundary
or inside more than one district. A municipality can inspect those 26 unit IDs
before interpreting a discrepancy in its service inventory.

## Check a service

Follow the [Docker setup](README.md#reproduce-from-main-in-docker) through
preparation. With the rebuilt Helsinki server, call `municipal_status` and
check that the inputs are verified and preparation has succeeded. Use
`service_catalog` for IDs. Call `audit_district_assignments` with the same
selection as `inventory_by_district`. No inventory run or output directory
is required. For libraries, the MCP arguments are

```json
{"service_ids":[813]}
```

Omitting the argument, passing null or sending an empty list selects all
points. Up to 100 distinct integer IDs are accepted. A unit matching any
requested ID counts once. Unknown IDs and incomplete preparations fail
before analysis. The tool reads verified inputs and writes no files.

| MCP selection | Selected | Assigned | Outside | Districts with zero units |
|---|---:|---:|---:|---:|
| Public libraries, 813 | 46 | 46 | 0 | 4 |
| Health stations, 703 | 23 | 23 | 0 | 13 |
| 813, 703, 813 | 69 | 69 | 0 | 4 |
| All three forms of the full inventory | 12,423 | 12,397 | 26 | 0 |

Compare `prepared_count` and `audited_count` in each district. Check
`mismatch_count` even when totals agree. Two swapped records can cancel
out in a table. The first 40 flagged units in ascending ID order include
the stored district, strict interiors and boundary IDs. Check `flagged`
and `examples_truncated` for larger selections. All 26 exceptions fit in
one response here.

## Spatial decision and alternatives

The [preparation code](../../urban_mcp_case/analysis.py) validates the 34
district geometries and IDs. It joins points to strict interiors in EPSG:4326,
using longitude then latitude in degrees. It clears multiple matches before
writing one record per unit. Metric layers and the 100 m categorical raster
come later. An earlier [acquisition note](../../docs/data/acquisition-review.md)
mistakenly described the join as projected. The preparation code is unchanged.

| Option | What the operation can establish | Decision for [issue #29](https://github.com/polisplexity/urban-mcp/issues/29) |
|---|---|---|
| [GeoPandas spatial join](https://geopandas.org/en/stable/docs/reference/api/geopandas.sjoin.html) and [Shapely within](https://shapely.readthedocs.io/en/stable/reference/shapely.within.html) | Efficient planar join with an index. A point on the boundary fails strict membership. | Retain the production join. A second GEOS call alone shares its geometry engine. |
| [GDAL-MCP at 418f401](https://github.com/JordanGunn/gdal-mcp/tree/418f401c7987e388eaaee6ad13289798a1ff69b6) and [OGR](https://gdal.org/en/stable/api/ogrgeometry_cpp.html) | The [tested vector query](functionality.md) selects a rectangular extent. A box can include points in holes or outside a concave district. OGR also offers geometry predicates backed by GEOS. | Keep the existing server, vector I/O and projection tools. Add the audit to the same endpoint. |
| [PostGIS ST_Covers](https://postgis.net/docs/ST_Covers.html) | A database can use indexes to find covered points. A shared edge can match two polygons. The function uses GEOS. | A possible SQL review for operators with a spatial database. No database was installed or tested. |
| [Independent ray crossing](../../urban_mcp_case/district_audit.py) | Detect edges explicitly and compare unit IDs using the original vertices. | Use a read-only diagnostic for this bounded case. The predicate uses Python's standard library. It shares the snapshot, preparation checks and exclusion list with the inventory. |

The original MCP server uses the MIT license. The installed GeoPandas and
Shapely packages declare BSD 3-Clause. Their underlying libraries retain
their own terms. The [registry](../../registry/tools.json) records GPL-2.0
for PostGIS and leaves a separate GDAL review open. This comparison adds
no upstream code, package or server image.

For each polygon part, the [audit](../../urban_mcp_case/district_audit.py)
filters by its bounding box, then tests the exterior and holes. The
[ray crossing principle](https://wrfranklin.org/Research/Short_Notes/pnpoly.html)
uses a half-open height interval so a vertex does not cause a double crossing.
The diagnostic tests contact before toggling parity and uses exact rational
orientation for the parsed coordinates when needed. There is no distance
buffer, snapping or implied knowledge of survey accuracy.

One strict interior receives the point. Zero interiors with contact count as
`boundary_only`. More than one interior counts as `multiple_interiors`.
A point with neither an interior nor a contact counts as `outside`.
These three groups and the assigned total reconcile to the selection.
`touches_boundary` counts any contact, even when another district contains
the point. Adding per-district boundary hits can count a unit twice.

## Inputs, rights and limits

The [recipe](recipe.json) fixes the municipal scope (Helsinki, FI 091),
queries and attribution. The [receipt](evidence/harvest.json) records
the acquisition on 10 November 2026. The [archive lock](snapshot.lock.json)
pins 762,389 bytes by SHA-256, including a separate digest of the receipt.

* [City of Helsinki Service Map](https://www.hel.fi/palvelukarttaws/restpages/index_en.html),
  CC BY 4.0. Use the 125 unit pages for stable IDs, municipality, service
  membership and point location, the district page for `origin_id` and
  polygon boundaries, and 12 catalog pages for 1,113 service IDs and names.
  Preserve the exclusion list and check for missing or duplicate identities.
* City of Helsinki, Urban Research and Statistics, and
  [Statistics Finland](https://stat.fi/en/about-us/get-to-know-statistics-finland/legislation/terms-of-use),
  CC BY 4.0. The existing preparation requires the 31 December 2025 PxWeb
  counts. Population enters the inventory rates only. The spatial audit
  never assigns residents to polygons. Urban MCP contributors selected the
  fields, packaged the snapshot and calculated the derived counts.

An operator needs the authoritative boundary version, location accuracy,
site identifiers and an agreed tie rule before correcting disputed entries.
An outside point could reflect the source coverage or the reported location.
The audit cannot determine which. Capacity, opening hours, travel barriers
and observed demand are missing. The data cannot establish service quality,
accessibility or the need to build a facility.

## Reproduce the checks

From the repository root, after Docker setup and snapshot restoration, run

```sh
python -m unittest discover -s tests -p test_district_audit.py
docker compose --profile municipal run --rm inventory test
diff -u cases/helsinki-service-inventory/evidence/district-audit-20261216.json "$URBAN_MCP_WORKDIR/evidence/district-audit.json"
```

The [stdio test](../../urban_mcp_case/mcp_check.py) computes all 422,382
point–district pairs from the raw coordinates with GEOS. Subtracting strict
interiors from [covered points](https://shapely.readthedocs.io/en/stable/reference/shapely.covered_by.html)
isolates contacts. Reprojecting both sets of vertices to EPSG:3067 changed
zero strict memberships in this snapshot. Other boundaries and near-edge
points need their own check.

The [six results](evidence/district-audit-20261216.json) include the district
order, counts, inventory CSV digests and two unit-level digests per selection.
Each SHA-256 covers compact JSON rows of `[unit_id, stored_id, interior_ids, boundary_ids]`
in ascending unit order, UTF-8 with a final LF on each row. Missing stored
IDs use an empty string. District lists use sorted string IDs. Every digest
pair matched. The unfiltered native and stdio responses also matched in full.

The [synthetic tests](../../tests/test_district_audit.py) cover shared edges,
vertices, neighboring floating-point values, overlaps, holes, multiple parts,
swapped units and truncated examples. The real sample supplied no exact
boundary cases. This is computational agreement on one city's snapshot.
An independent operator, a new agent evaluation and product qualification
remain separate questions.
