# Comparing land use across English districts

Which district has more developed land, and which devotes a larger share of its area to it? In **April 2022**, Birmingham had 5,184.73 more developed hectares than Manchester. Manchester's share was 9.66 percentage points higher. Different denominators explain the reversal.

| District in the 2021 geography | Table area (ha) | Developed (ha) | Developed share | Residential garden share |
|---|---:|---:|---:|---:|
| Manchester · E08000003 | 11,564.84 | 5,908.23 | 51.09% | 20.84% |
| Birmingham · E08000025 | 26,779.11 | 11,092.95 | 41.42% | 28.88% |

Use this [recorded result](evidence/stdio.json) to check comparisons before planning a more detailed study. The figures describe historical uses at district scale. They cannot locate a parcel or establish ownership, building capacity, planning permission or current conditions.

## Run the read-only server

From the repository root, build the pinned [Python image](../../adapters/land_use/Dockerfile) and run the offline check. The server needs no API key, model, writable data mount or separate download. Docker needs network access during the initial build.

```sh
docker compose -f cases/england-land-use/compose.yaml build stock
docker compose -f cases/england-land-use/compose.yaml run --rm --no-deps -T stock test
```

For a stdio MCP client use command `docker` and these arguments, with the repository root as working directory. Clients launched elsewhere should use the absolute path to the Compose file.

```json
["compose", "-f", "cases/england-land-use/compose.yaml", "run", "--rm", "--no-deps", "--pull", "never", "-T", "stock", "serve"]
```

| [MCP operation](../../urban_mcp_land_use/server.py) | Example arguments | [Native operation](../../urban_mcp_land_use/stock.py) and evidence |
|---|---|---|
| `find_land_use_areas` | `{"query":"Manchester"}` | `find` searches historical names and ONS codes. Use an empty search to browse. Follow `next_offset` for all 309 districts. |
| `compare_land_use` | `{"left_code":"E08000003","right_code":"E08000025"}` | `compare` returns 13 groups, two separate subtotals and left minus right differences. All districts exercised over stdio. |
| `land_use_scenario` | `{"code":"E08000003","from_group":"vacant","to_group":"residential","hectares":10}` | `transfer` tests an explicit fixed-area assumption. Only the two selected groups change. A second comparison confirms the source is unchanged. |

Each percentage is 100 times group hectares divided by that district's P400b grand total, including water. Differences use unrounded percentages before display rounding. The developed and non-developed subtotals overlap their groups. Add the separate vacant group to the two subtotals to account for the whole table area. A source dash stays null, including any affected differences. Never infer an available site from a vacant area total.

The hypothetical transfer moves 10 ha from Manchester's reported 52.12 vacant hectares. The residential share moves from 9.0784% to 9.1649%, a gain of 0.0865 percentage points. No physical site, cost or development probability enters the calculation. Transfers require positive hectares within the source amount and two distinct groups with numerical values.

## Release, geography and rights

The Department for Levelling Up, Housing and Communities (DLUHC) published [Land use in England, 2022](https://www.gov.uk/government/statistics/land-use-in-england-2022) on 27 October 2022. The [statistical release and Table A1](https://www.gov.uk/government/statistics/land-use-in-england-2022/land-use-statistics-england-2022) describe the Ordnance Survey source products, classes and distinction between developed use and built-up areas. The [live tables workbook](https://assets.publishing.service.gov.uk/media/63590544d3bf7f0bda9c614b/Live_Tables_-_Land_Use_Stock_2022.ods) supplies the aggregate values.

**Crown copyright 2022. Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).** The [CSV](stock.csv) is an adapted extract of the published DLUHC statistics. Keep this attribution with reuse. Underlying Ordnance Survey records, logos and third-party material are outside this extract. The repository code license applies to the adapter.

P400b uses 2021 local authority district boundaries at mean high tide. Its grand total is the denominator for these statistics. Use the official area measurement series for definitive district areas. No geometry or CRS conversion is involved. Do not interpret differences between districts as changes over time. Earlier editions used a different boundary treatment.

## Class binding

The [extractor](../../urban_mcp_land_use/prepare.py) reads the group totals by header and column in P400b. The same columns in P400a provide published percentages for a separate arithmetic check. The codes below trace the 28 categories in Table A1. The extract retains only group and summary totals.

| Group key | A1 codes | Workbook column | Type |
|---|---|---|---|
| `community` | C, L | E | Developed |
| `defence` | D | F | Developed |
| `industry` | I, J, K, S | K | Developed |
| `minerals` | M, Y | N | Developed |
| `residential` | Q, R | Q | Developed |
| `transport` | H, T, U | U | Developed |
| `unknown_developed` | ~B, ~M, ~S, ~U | Z | Developed |
| `agriculture` | A, B | AF | Non-developed |
| `forest_open_water` | F, G, N, W | AK | Non-developed |
| `recreation` | O | AL | Non-developed |
| `gardens` | RG | AM | Non-developed |
| `undeveloped` | X | AN | Non-developed |
| `vacant` | V | AR | Separate |

Use columns AB and AP for the two source subtotals and AT for the grand total. Gardens have their own group. Communal accommodation counts toward residential use. Agricultural buildings remain in agriculture.

## Rebuild and verify

Save the linked workbook outside the repository or under the ignored `.urban-mcp` directory. From the repository root, run the following with Python 3.12.

```sh
python -m urban_mcp_land_use.prepare .urban-mcp/Live_Tables_-_Land_Use_Stock_2022.ods
python -m unittest discover -s tests -p test_land_use.py -v
```

The first command verifies the [workbook digest](evidence/preparation.json) before opening the ODS archive, selects district codes beginning E06 through E09 and excludes national and regional rows. It requires matching identities across both sheets. It checks 4,512 numerical percentages within 0.00000001 percentage points before rounding and preserves 123 paired dashes. Hectares are stored to six decimal places for reproducibility. This precision reflects arithmetic only. The default compares bytes with the committed extract. Use `--output` with a new path to write a separate copy.

The [native checks](../../tests/test_land_use.py) exercise denominators, missing cells, damaged tables and transfer constraints. The [protocol check](../../urban_mcp_land_use/checks.py) reads every page, compares every district with the native Python result and tests recovery. [CI](../../.github/workflows/land-use.yml) compares the full compact receipt offline. P400a and P400b come from the same publisher. Agreement tests arithmetic and binding, with no independent survey or agent evaluation.

## Why this operation

- [Excel MCP](https://github.com/haris-musa/excel-mcp-server) documents operations on Excel workbooks. This source is ODS. A fixed XML extraction with the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) limits the interface to the reviewed table and preserves the classification, denominator and dash rules.
- [UrbanSim's choice models](https://github.com/UDST/urbansim/blob/1a9a68e9bfe34dd31c68bf9480c4fc65334663e0/urbansim/models/dcm.py) need choosers, alternatives and observations. [Developer](https://github.com/UDST/developer/blob/749acb15442b2387dea2e0539c9ef9186f6a83c1/developer/sqftproforma.py) would require parcels, zoning limits and economic assumptions for feasibility. The [registry](../../registry/tools.json) records BSD-3-Clause for both.
- [Urban LU Model](https://github.com/johanlahti/urban-lu-model/tree/a8f7419b6f13bc4c273f1c0c6262a5daf4f87deb) uses raster classes and neighbourhood interactions. The registry records MIT. District totals cannot locate transitions or calibrate its suitability rules. These alternatives were reviewed in source or documentation only.

Another municipality needs a dated, licensed observation table, a compatible authority and boundary key, class definitions, time and area units, missing-value rules and an independent check on denominators. A spatial development model also needs local constraints and observations for calibration and out-of-sample testing. This server accepts only the pinned English table. [Independent product qualification](../../docs/product-qualification.md) remains open.
