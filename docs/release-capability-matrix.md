# Release Capability Matrix — Urban MCP #121

Municipal teams connecting their own AI agents to Urban MCP can use this matrix to plan adoption of 1.0.0rc1, an engineering release candidate pending the release decision in #123. Begin with `stdio-starter` for general tool access and `stdio-geo` for workflows that read user-supplied GIS data. Provisioned Docker deployments are distinct from locally installed packages and are treated separately throughout this document.

See also [release-matrix.json](release-matrix.json),
[unified-mcp-coverage.json](unified-mcp-coverage.json),
[unified-mcp.md](unified-mcp.md),
[product-qualification.md](product-qualification.md), and the launcher guide at
[../launcher/README.md](../launcher/README.md).

## Artifacts under audit

| Artifact | SHA-256 |
|---|---|
| `urban_mcp-1.0.0rc1-py3-none-any.whl` (#120) | `128e3ac476048cb8fedcc66684d1165b30e73d57ad9880528b3b8d8c3af752d1` |
| `tools/unified_mcp.py` gateway source | `b4bcfef1fd177544200838fb536dbeea5480f7bc238e85a91a34d9b1e75b8d63` |

The wheel and gateway source byte hashes are fixed reference points for this
audit.  Verify all hashes against the pinned candidate before proceeding.

## Installed-profile coverage

Validation ran the same wheel on Windows AMD64 with Python 3.11.9 and on an isolated offline Linux x86_64 machine with Python 3.12.14. Both systems recorded equal tool, resource, and prompt counts, though individual response content is not guaranteed to be identical across platforms. Each system logged 162 successful tool calls, four resource reads, and five prompt requests. Recoveries are tracked only within a single session. Zero recoveries were recorded for `stdio-projects`.

| Profile | Advertised | Successful ops | Rejected | Recovered | Notes |
|---|---|---|---|---|---|
| `stdio-starter` | 2 | 8 | 3 | 3 | catalog and starter load |
| `stdio-projects` | 8 | 17 | 2 | 0 | project lifecycle, bounded download |
| `stdio-geo` | 20 | 107 | 15 | 7 | GIS |
| `http-starter` | 2 | 2 | 2 | 1 | loopback starter |
| `http-scratch` | 12 | 37 | 27 | 5 | temporary projects, jobs, artifacts |
| **Totals** | **44 tool/profile pairs** | **162 tool calls + resources/prompts** | **49** | **16** | 27 distinct names per OS |

HTTP transport is loopback only.  Profiles are not added to the gateway count.

## Gateway coverage

The Docker stdio gateway ran on a fully provisioned Windows host with a local
catalog, snapshots, and images.  Six workspaces were active.

| Group      | Distinct tool names | Successful calls |
|------------|---------------------|------------------|
| examples   | 56                  | 57               |
| municipal  | 22                  | 26               |
| sumo       | 14                  | 17               |
| swmm       | 28                  | 32               |
| vegetation | 26                  | 31               |
| walking    | 19                  | 20               |
| **Total**  | **165**             | **183**          |

The 165 distinct gateway names are unchanged.
13 `vegetation_` aliases pair with bare municipal names across different
workspaces and are counted within the 165.  Five family workspaces exercised 15
listings, 11 prompts, 7 fixed resources, and 44 resource templates with
concrete URIs.  Ten deliberate rejections were recorded (two before valid probes
in each group).  Missing snapshots blocked provisioning until restored.

## Format and requirements

A GIS user working with `stdio-geo` can call `set_study_area` to define the geographic extent before any analysis, then bring in vector data with `import_dataset` or raster data with `import_raster`.

| Item | Detail |
|---|---|
| GIS inputs | synthetic CSV points with declared axes and CRS, RFC 7946 GeoJSON, GeoPackage vector, GeoTIFF raster |
| GIS outputs | CSV, GeoJSON, GeoPackage, `cover.tif` where applicable |
| Geo extras | required for raster operations |
| Minimal Linux slim GeoTIFF | fails until `libexpat1` is available |
| HTTP transport | loopback only — no remote deployment audited |
| Docker gateway | requires prepared local catalog, snapshots, and images per [unified-mcp.md](unified-mcp.md) |

## Supporting client tests

Outside the JSON record, scripted MCP clients running under Python 3.11.9 and Node 24.13.0 each completed 13 starter exchanges, 4 restart exchanges, and 22 GDAL exchanges independently. Optional Windows local Docker synthetic project probes produced the following results.

| Probe type        | Exchanges | Outcome            |
|-------------------|-----------|--------------------|
| Walking GraphML   | 74 pages  | Full catalog and recipe required, two projects isolated, altered graph rejected |
| SUMO replay       | —         | Agreed with native comparison, stress case had teleport exclusions and censored pairs |
| SWMM match        | 24 periods| Matched EPA CLI output across all periods |

No calibration runs, forecasts, or claims about new cities are included.

## Known failures and limits

- Real host behavior is not audited (see issue #113).
- Remote deployment is not audited.
- Independent third-city qualification is tracked in #122.
- Release decision is tracked in #123.
- Minimal Linux slim GeoTIFF fails without `libexpat1`.
- Missing gateway snapshots block provisioning — restore snapshots first.
- `--expect` comparison uses canonical JSON for the same reviewed evidence only.
  New runs may change IDs and hashes. Omit `--expect` for fresh runs.
- `check_release_matrix.py` rejects missing workspace, duplicate family,
  incomplete matrix, inflated count, or agent claim when `--expect` is used.
- Keep raw evidence outside Git.

## Reproducing the audit

Build the environment following [candidate.md](candidate.md). From the repository root, set `WHEEL` to the path of the pinned wheel, `DIR` to the directory holding local binary wheels for geo extras, `FILE` to a fresh private receipt path for the current run, `WINDOWS_JSON` and `LINUX_JSON` to the per-system receipt paths already on disk, and `OUTPUT` to a fresh private directory for client output. `T1` through `T6` are six workspace basenames printed as `Passed` by `tools/check_unified.py`. `F1` through `F5` are five workspace basenames printed as `OK` by `tools/check_gateway_families.py` under `.urban-mcp/gateway-checks`. Neither set appears in the public JSON. All commands below use POSIX line continuation. Keep all raw receipts and output directories private.

Per-OS launcher check with geo extras

    python tools/check_launcher.py WHEEL \
        --geo-wheels DIR \
        --receipts FILE

Fully provisioned local gateway checks

    python tools/check_unified.py
    python tools/check_gateway_families.py

Release matrix cross-platform check, with optional exact-replay flag

    python tools/check_release_matrix.py WHEEL WINDOWS_JSON LINUX_JSON \
        --tools T1 T2 T3 T4 T5 T6 \
        --families F1 F2 F3 F4 F5

Add `--expect docs/release-matrix.json` only when replaying against the published record exactly.

Scripted MCP client probes

    python tools/check_mcp_clients.py WHEEL OUTPUT --gdal

Project-specific help

    python tools/check_project_walking.py --help
    python tools/check_project_sumo.py --help
    python tools/check_project_swmm.py --help

Full validation and test suite

    python tools/validate.py
    python -m unittest discover -s tests
    node --test tests/inventory_client.test.mjs
