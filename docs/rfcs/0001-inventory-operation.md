# RFC 0001 review · Helsinki district inventory

**16 December 2026 · [Issue #2](https://github.com/polisplexity/urban-mcp/issues/2)**

A library inventory needs a service category even though the MCP schema
makes the filter optional. A call without that filter returned **12,423
registry points**. The public library selection returned **46**. Both
calls succeeded, so a successful response alone cannot tell a municipal
analyst whether the query answered the intended question.

The [operation record](../../cases/helsinki-service-inventory/operations/inventory_by_district.json)
and [replay](../../cases/helsinki-service-inventory/evidence/operation-20261216.json)
document one decision under [RFC 0001](0001-data-ready-urban-capabilities.md).
The RFC remains open. This example imposes no language, server framework,
job system or client on another capability.

## Decisions about fields

| Question | Decision for this operation |
| --- | --- |
| What does the case admit? | Bind the tool ID, case ID, operation, territorial identifier and unit together. The Helsinki case covers descriptive counts and rates for the two reviewed selections. Other operations of the same tool need their own evidence. |
| Which inputs are required? | Identify the exact source role, admitted asset and prepared fields. The [generic vector profile](../../registry/data-profiles.json) describes a research category. It cannot identify the service or population data a particular question needs. |
| Which inputs are embedded? | Record the supplying file, field, observation period and transformation. An embedded value still needs a source. Omit it from the call arguments. |
| When is an argument optional? | Record its wire type, required flag and default separately from the condition under which it is necessary for a question. Include the native equivalent and limits. |
| What makes the operation available? | Distinguish the data state of this workspace from the historical case evidence. Name the environment that can perform each step. |
| What did a test establish? | Link the source receipt, preparation, native results, protocol observations, host work and claim review separately. Record the tested parameters and exclusions. Keep independent qualification in the [review register](../../registry/product-qualification.json). |

## From the source to the denominator

The [Helsinki case](../../cases/helsinki-service-inventory/case.json)
uses the [locked archive](../../cases/helsinki-service-inventory/snapshot.lock.json)
from 10 November 2026. The [source receipt](../../cases/helsinki-service-inventory/evidence/harvest.json)
identifies the actual pages, query and digests. The [recipe](../../cases/helsinki-service-inventory/recipe.json)
records terms, coverage, filters and known limitations. The CC BY 4.0
attribution is to the City of Helsinki Service Map and City of Helsinki
Urban Research and Statistics / Statistics Finland. Urban MCP contributors
selected the fields, prepared the district assignments and calculated
counts and rates. No endorsement is implied.

| Required observation | Binding in preparation | Use by the inventory |
| --- | --- | --- |
| Service Map units and district boundaries | Keep valid WGS84 points. Assign a district with the strict polygon `within` predicate. Preserve unmatched and ambiguous results. | `units.geojson` carries unit IDs, exact service memberships and embedded district IDs. Count each matching unit once. |
| Service Map taxonomy | Retain IDs and multilingual names in `services.json`. | Verify each selected ID. An exact match to any selected category is sufficient. The operation never expands child categories implicitly. |
| District polygons and PxWeb population | Join the 34 district keys to all ages at 31 December 2025. Preserve the municipal total separately. | `districts.geojson` contains the embedded `population_2025` denominator. Divide each district count by its population and multiply by 10,000. A zero population leaves the rate blank. A missing population blocks preparation. |

The active raw snapshot, preparation code, source reader, receipt,
recipe and all seven prepared assets must pass the
[preparation checks](../../urban_mcp_case/analysis.py). The two metric
GeoPackages, categorical raster and rejection ledger are required for
integrity. The count calculation reads the three files in the table.
A raster pixel encodes a district ID. The difference of 13,682 between
the municipal population and the district sum is statistical. No resident
coordinates were acquired.

## Wire arguments and observed results

The [server](../../urban_mcp_case/server.py) exposes
`inventory_by_district`. Native execution calls `analysis.inventory`.
The [published schema](../../cases/helsinki-service-inventory/evidence/mcp-tools.json)
has two optional properties. The [live check](../../urban_mcp_case/mcp_check.py)
compares their names, types, required flags and defaults with the contract.

| MCP field | Native CLI | Rule |
| --- | --- | --- |
| `service_ids` | Repeat `--service-id` for each ID | Integer array or null. Omitting the field, null and an empty array all select every valid registry point. For a named service, confirm the category in `service_catalog` and supply a nonempty selection. |
| `run_id` | `--run-id` | The MCP default is `agent` and the native default is `native`. Use 1–48 ASCII letters, digits, hyphens or underscores starting with a letter or digit. A repeat can overwrite earlier artifacts. Choose a fresh name and a separate data mount for each host. |

| Actual filter | Selected | Assigned | Unmatched | Purpose |
| --- | ---: | ---: | ---: | --- |
| `[813]` | 46 | 46 | 0 | Public libraries |
| `[703]` | 23 | 23 | 0 | Health stations |
| Omitted, `null`, `[]` | 12,423 | 12,397 | 26 | Three identical control CSVs |
| `[813, 703, 813]` | 69 | 69 | 0 | Union and duplicate handling |

The count limit applies to **distinct** service IDs. A call containing
100 known IDs and one duplicate passed. A call containing 101 different
known IDs failed. The controls exercise selection rules and carry no new
service interpretation. The two reviewed CSVs matched native execution
and the published tables. Each inventory writes five files under
`results/<run_id>`. Only the summary and CSV can be read inline.

## Preview an operation in a specific workspace

Use the [Docker guide](../../cases/helsinki-service-inventory/README.md#reproduce-from-main-in-docker)
to build the image and select a workspace. Run the following from the
repository root with Python 3.11 or later. Repeat after restoring or
preparing the data. For the second category choose `--selection health`
and a different run ID.

```sh
docker compose --profile municipal run --rm -T inventory status > .urban-mcp/inventory-status.json
python tools/plan_inventory.py --status .urban-mcp/inventory-status.json --selection library --run-id review-813
```

The [preview](../../tools/plan_inventory.py) also accepts the JSON payload
returned by `municipal_status`. It reads a saved response and executes
nothing. It cannot authenticate a saved response, verify current ZIP bytes
or check whether a run ID is unused. Refresh status immediately before
use. The server checks the actual inputs again when called.

| Reported state | Next step |
| --- | --- |
| Missing | Restore the locked snapshot. Use the network-enabled harvest service if the verified ZIP is absent. |
| Invalid | Preserve the failed observation and inspect the raw files and receipt. |
| Verified, different snapshot | Review the new observation separately. The historical preview stops. |
| Verified, locked snapshot, unprepared | Inspect the blocker and run preparation with the offline inventory service. |
| Verified, locked snapshot, prepared | Confirm the source category and run name. The preview supplies the proposed MCP arguments for one selection. |

A malformed status, conflicting flags or another municipality produces
an error. A valid plan with no proposed call identifies a prerequisite.
The `municipal-mcp` service permits acquisition. The `inventory` service
runs offline with previously restored data or a cached ZIP.

## Evidence and acceptance

The [contract tests](../../tests/test_inventory_operation.py) check the
registry, asset identity, source queries, fields, archived schema, receipts
and preview decisions. The Compose service command `inventory test` checks the
live interface and district rows. The December replay passed 100 checks
across 19 tools, resources and prompts and 69 original-server tests.
The empty, restored and prepared status reports came from a fresh Docker
workspace. Invalid or conflicting reports were also tested synthetically.

The [Windows client](../../cases/helsinki-service-inventory/client-reproduction.md)
verified both complete tables. Historical Codex and Hermes artifacts matched.
The [answer review](../../cases/helsinki-service-inventory/review-20261216.md)
retains an incorrect library ranking. No new model session was run.
Community review remains open. The case cannot establish walking access,
capacity or calibrated demand. Inventory still needs a second initial city
and the [independent third-city review](../product-qualification.md).
