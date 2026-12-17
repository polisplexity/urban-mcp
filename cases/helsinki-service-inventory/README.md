# Helsinki: municipal service inventory by district

This executable case follows public harvesting → preparation → original geospatial tools → MCP → independent agent hosts. The municipal question is how registered public-library and health-station locations are distributed against 2025 district population. A zero in the selected registry supports an inventory review; it does not by itself justify building a facility. Start with the [master test record](../../MASTER_TEST_RECORD.md).

**Choose the category before counting.** An omitted, null or empty filter selects
all 12,423 geolocated records in this snapshot. The [operation guide](../../docs/rfcs/0001-inventory-operation.md)
shows how to preview a call for one category from the workspace status.
The [operation record](operations/inventory_by_district.json) separates
the two optional arguments from the required source and prepared data.

**Check the assignments.** Call [`audit_district_assignments`](district-audit.md)
with the same service IDs after preparation. For all services it explains
why the district counts sum to 12,397. All 26 remaining points fall outside
the supplied polygons. The audit leaves the inventory unchanged.

**Check what can be mapped.** After snapshot preparation,
[`discover_service_data`](discovery.md) compares the catalogue count,
direct registrations, usable points and district assignments. Search
by name or ID before interpreting a zero or choosing a category.

**Find services near a point.** Call [`nearby_services`](nearby.md) with
longitude, latitude and one to ten service IDs. The result includes the
total within the radius and the nearest registered points. Distances are
straight lines in metres. Walking routes require a separate network.

## Reproduce from main in Docker

The [acquisition review](../../docs/data/acquisition-review.md) explains how
to verify the archive, receipt, attribution and 2025 population selection.
After updating the source reader, prepare the inputs in a fresh workspace.

Requirements: Git, Docker Engine with Compose, and HTTPS access during image construction and snapshot restoration. Native analysis and protocol checks run offline after restoration, with no data key or LLM account. Linux amd64 through WSL2 was tested; other platforms need their own evidence. Use a new workspace for each independent reproduction.

```sh
git clone --branch main https://github.com/polisplexity/urban-mcp.git
cd urban-mcp
# Record the exact source revision alongside your evidence.
git rev-parse HEAD
export URBAN_MCP_UID="$(id -u)"
export URBAN_MCP_GID="$(id -g)"
export URBAN_MCP_WORKDIR="$PWD/.urban-mcp/inventory-main-reproduction"
mkdir -p "$URBAN_MCP_WORKDIR"

docker compose --profile municipal build inventory
docker compose --profile municipal run --rm harvest harvest --mode snapshot
docker compose --profile municipal run --rm inventory prepare
docker compose --profile municipal run --rm inventory inventory --service-id 813 --run-id native-library
docker compose --profile municipal run --rm inventory inventory --service-id 703 --run-id native-health
docker compose --profile municipal run --rm inventory test
# Match CI's original-server regression environment.
docker compose --profile municipal run --rm --entrypoint env inventory -u GDAL_MCP_WORKSPACES python -m pytest /opt/gdal-mcp/test -q -o cache_dir=/tmp/pytest-cache
```

Run this shell block inside WSL on Windows with Docker integration. For an existing clean checkout, use `git switch main` and `git pull --ff-only` instead of cloning. Results are in `$URBAN_MCP_WORKDIR/results/`: summary JSON, CSV, district/point GeoJSON and an offline `report.html` map/table. MCP paths beginning `/data/` refer to this mounted directory. Keep outputs outside Git.

The `inventory` service has no network, a read-only root filesystem, dropped capabilities and CPU/memory/process limits. `harvest` and `municipal-mcp` have network access for acquisition. Give concurrent clients separate `URBAN_MCP_WORKDIR` values; concurrent writers to one workspace are not admitted. Inventory writes reuse the selected run directory, so choose a fresh workspace or new run ID to preserve earlier evidence.

## Acquire a new observation

```sh
export URBAN_MCP_WORKDIR="$PWD/.urban-mcp/inventory-new-observation"
mkdir -p "$URBAN_MCP_WORKDIR"
docker compose --profile municipal run --rm harvest harvest --mode live
docker compose --profile municipal run --rm inventory prepare
```

A live harvest creates a new source version and changes the active pointer only after complete acquisition. Preparation must be repeated. Snapshot mode restores the version in [snapshot.lock.json](snapshot.lock.json); updating data and reproducing a historical result are distinct operations. Review each new observation independently.

The [recipe](recipe.json) records URLs, filters, CRS, period, rights and limitations. Receipts preserve original responses and the PxWeb query, pages, public URLs, sizes, SHA-256 hashes, counts, retries and pagination completion. Duplicate IDs, changing pagination totals and incomplete responses are rejected. Preparation verifies hashes, schemas, geometries, keys and year; prepared assets receive hashes too.

## Reconcile the district rows

Check `municipal_status` before using a previous preparation. Missing or
invalid raw sources require restoring the locked archive or reviewing a
new acquisition. When `inputs` is `verified` and `prepared` is false, read
`blocker` and prepare again in a fresh workspace. Earlier preparations
lack the receipt, recipe and source-reader hashes used by this revision.
Status, catalog and inventory check the same seven prepared files.

Prepare the locked snapshot in a fresh workspace after a preparation code change. The [population reader](../../urban_mcp_case/sources.py) requires a distinct position and a nonnegative integer for each of the 34 districts and the municipal total. A published zero is valid and leaves the rate per 10,000 blank. An unknown count or a Boolean stops preparation before any geospatial files are written. See the [synthetic input tests](../../tests/test_harvesting.py).

Sum the CSV's `registered_units` column and compare it with `assigned_point_units`. Add `unmatched_point_units` from the same selection to recover `selected_point_units`. Counts inside `quality` describe the entire registry. All 46 library and 23 health-station points in the locked snapshot have a unique district. With an empty category selection, 12,397 of 12,423 valid points have a unique district. Keep the 26 unmatched points separate from the 32 excluded records and the 13,682-person statistical difference.

The [stdio suite](../../urban_mcp_case/mcp_check.py) checks all three selections, every district count and rate, and the zero-count district IDs. The [issue #33 review](review-20261216.md) records 86 checks across 19 tools, including refusal and recovery after withholding a prepared file. It also identifies a library ranking error in an archived host answer. The [original receipt](evidence/reproduction.json) records 72 checks on its own revision. For another municipality, document the registry taxonomy, boundary and population keys, observation dates, treatment of incomplete counts and ambiguous locations, metric CRS and redistribution rights before preparing a separate reference dataset.

## Check the tables from a second client

The [Node.js replay](client-reproduction.md) restores the cached ZIP in a
new workspace and reads both complete CSVs over stdio from outside Docker.
It compares their bytes with the native runs above and the published
tables. The guide includes the Windows client observation and the specific
evidence a community reviewer can add for [#36](https://github.com/polisplexity/urban-mcp/issues/36).

## Connect an MCP-capable host

```sh
docker compose --profile municipal run --rm -T municipal-mcp
```

This launches stdio MCP. Generate the configuration for the host and its data workspace:

```sh
python tools/client_config.py --capability inventory --format mcp-json --data-dir .urban-mcp/inventory-host
python tools/client_config.py --capability inventory --format codex --data-dir .urban-mcp/inventory-codex
python tools/client_config.py --capability inventory --format hermes --data-dir .urban-mcp/inventory-hermes
# Windows Python launching Docker through WSL:
python tools/client_config.py --capability inventory --format codex --data-dir .urban-mcp/inventory-codex --wsl-distro Ubuntu-22.04
```

Helpers need Python 3.11 or later; install `requirements-dev.txt` for YAML output. Generated configuration contains no provider credential. Add it to the existing host according to that host's policy. For Hermes, use a fresh profile without inherited skills or memories, configure your own provider privately, and add only this case's MCP block. Preserve production profiles and gateways. On Linux the Hermes generator uses GNU `env -C <repo>` to establish the working directory before Docker starts.

The workflow is `municipal_status` → `harvest_municipal_sources` → `prepare_municipal_data` → `service_catalog` → `inventory_by_district` → `read_case_artifact`. Returned datasets also feed the original GDAL tools. Category search uses substrings in source languages: `librar` matches library/libraries. Tested exact IDs are `813` for public libraries and `703` for health stations, without implicit category-hierarchy expansion.

## Repeat and review host tests

Use new labels and initially empty data mounts for each host. The inventory
runner accepts only Helsinki and refuses a nonempty expected data directory.
Verify that the isolated Hermes profile points to the matching
`.urban-mcp/hermes-<label>` directory before launch. The runner checks that
directory separately from the profile and leaves the profile unchanged.

```sh
python tools/run_agent_check.py codex --capability inventory --label inventory-main-review
# Add --wsl-distro Ubuntu-22.04 when launching from Windows.
python tools/run_agent_check.py hermes --capability inventory --label inventory-main-review --hermes-home /absolute/path/to/fresh-profile
```

Use `--hermes-executable` if the installed launcher is outside PATH. The [original blind task](agent-task.md) and observed answers are retained verbatim as historical evidence. To run a new English task, place a versioned public Markdown task under `cases/`, pass `--task`, and review its new outputs; that is a new experiment, not the original task-hash observation.

Record source commit, host/model/version, task hash, transport, calls, artifacts, errors/retries and a factual review of the final answer. Compare both service CSVs with native results. Process exit alone is insufficient. Export only this public case's calls and reviewed answer; never commit private configuration, credentials, whole sessions or reasoning. The [committed evidence](evidence/README.md) records the original independent Codex/Hermes observations; this guide does not claim a fresh LLM rerun during integration.

## Original software and interface delta

The runtime reuses [JordanGunn/gdal-mcp](https://github.com/JordanGunn/gdal-mcp) at `418f401c7987e388eaaee6ad13289798a1ff69b6`, with the archive verified by SHA-256. It retains FastMCP 2.12.3, MCP SDK 1.14.0 and the original geospatial libraries; dependency constraints come from its `uv.lock`. Python fits that upstream API and GeoPandas; it does not select a language for other capability families.

Our additions are recipe connectors, admitted/versioned data, GeoPandas preparation/spatial joins, category lookup, district/population aggregation, reports, sandbox, protocol suite and host checks. Native projection, geometry and format drivers are reused. The [function matrix](functionality.md) separates original and added operations.

Four verified compatibility corrections address URI templates; catalog arguments/serialization/subdirectories; COG overviews before writer closure; and a typed justification schema. [apply_compat.py](../../adapters/municipal_inventory/apply_compat.py) checks exact pinned source blocks and fails on drift. It does not silently upgrade the original server or replace geometry algorithms. Historical [findings](findings.md) remain available.

## Inputs and limits

- Snapshot acquired on 2026-11-10: 12,455 Service Map entries, 34 districts and 1,113 categories. Preparation retains 12,423 valid points; 32 entries lack a usable point and 26 points have no unique district.
- Population at 2025-12-31: 694,392 municipal total versus 680,710 across the selected 34 district rows. The remaining 13,682 are a statistical aggregate difference; no resident coordinates were acquired and their location outside district polygons is not established.
- Category `813` has 46 geolocated records; `703` has 23. These are records, not unique buildings, capacity, opening hours or quality. Districts `302`, `402`, `405`, `601` have no selected library record; this does not establish lack of access.
- GeoJSON coordinates use WGS84; metric operations use EPSG:3067. A 500 m buffer is Euclidean and omits the walking network, barriers and demand calibration.
- `district_ids.tif` is a categorical 100 m raster for cartographic-chain checks. Pixels encode district IDs; their averages are not physical indicators and must never be added as population. This is not vegetation analysis or a population model.

Sources and rights: [Service Map / CC BY 4.0](https://www.hel.fi/palvelukarttaws/restpages/index_en.html), [Helsinki PxWeb](https://stat.hel.fi/Resources/Images/PxWebAPI_Help_Helsinki_en.pdf), [Statistics Finland / CC BY 4.0](https://stat.fi/en/about-us/get-to-know-statistics-finland/legislation/terms-of-use). Attribution: City of Helsinki Service Map; City of Helsinki Urban Research and Statistics / Statistics Finland. Provenance and transformations are identified. Photos and contact fields are not harvested. The MIT code license does not relicense source data or imply institutional endorsement.

## Contribute

The stdio suite exercises 22 tools, resource and prompt families, and invalid inputs. The original admission covered 19 tools. The [district audit](district-audit.md), [nearby search](nearby.md) and [service discovery](discovery.md) have separate replay evidence. CI restores the pinned snapshot and checks IDs, geometries, pixels, statistics and municipal outputs against native calls. It does not run live city acquisition or model-host tests on every PR.

Useful contributions include independent reproduction, source/transformation review, an additional parameter/driver check, clearer errors, specialist indicator review or another municipal case. A new city needs its own recipe, source IDs, preparation and acceptance evidence. Update the [master record](../../MASTER_TEST_RECORD.md), preserve useful failures and follow [CONTRIBUTING.md](../../CONTRIBUTING.md).
