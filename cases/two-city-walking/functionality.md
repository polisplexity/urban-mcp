# Function coverage and ownership

The [offline package check](local-case.md) runs on a separate `serve-local` stdio server. Its read-only `walking_local_preflight` tool checks one mounted package and reports blockers, connector counts and limitations. It has no acquisition, routing or registration operations. Its synthetic tests are separate from the historical evidence below.

The [offline study interface](local-study.md) starts only with `serve-study`. It exposes `walking_local_preflight`, `walking_local_accessibility`, `walking_local_compare` and `walking_local_read_artifact`. Only the accessibility tool writes a new run. The [transfer tests](../../urban_mcp_walking/test_transfer.py) check all four tools, complete pages, output hashes and recovery in an isolated workspace. There are no local acquisition tools, resources or prompts. No agent-host evidence is claimed for this interface.

## Additional field planning tools

The historical walking server now exposes 19 operations. The original 15
retain their admission scope. The [pedestrian counts](pedestrian-counts.md)
and [block measurements](blocks.md) additions have stdio tests without a new agent evaluation.

| MCP tool | Input and operation | Evidence |
|---|---|---|
| `block_shape_metrics` | One WGS84 polygon, optional explicit repair, projected area and perimeter | Synthetic courtyard and self-intersection |
| `walking_block_shapes` | Polygonize selected street segments within each buffered graph and retain complete faces in the core | Both snapshots and a synthetic edge case |
| `walking_count_sites` | OSMnx and NetworkX open-network paths, then greedy coverage of distinct school-object routes | Helsinki and Amsterdam native CSV and directed edge membership |
| `walking_passage_summary` | Supplied counts for one line and direction on a regular UTC grid | Synthetic downtime, recorded zeros, partial and complete windows |

## Historical interface

The admitted interface has **15 tools**, one static resource, two resource templates and one prompt. All tools run over a real stdio MCP subprocess and are compared with native artifacts/calculations. Current diagnostic checks are in `evidence/issue-39/<city>/mcp.json`; `evidence/<city>/mcp.json` preserves version 1. Host traces are separate evidence: an LLM need not exercise every parameter to establish the deterministic contract.

| MCP tool | Original engine/API reused | Project-specific behavior | Acceptance evidence |
| --- | --- | --- | --- |
| `walking_status` | Input manifest/recipe | Both cities, readiness and limits | Verified input state, explicit missing-data state in fresh agent workspaces |
| `harvest_walking_data` | OSMnx polygon/bbox acquisition and GraphML | Source receipts, snapshot locks, integrity checks and city isolation | Live CLI receipts; snapshot restoration through MCP in independent empty host workspaces. Live mode is not claimed tested through MCP. |
| `walking_graph_info` | NetworkX components, OSMnx GraphML | Dataset identity and unsimplified semantics | Exact native/MCP equality |
| `walking_feature_catalog` | GeoPandas, projected Shapely representative points | OSM IDs, core membership, access tags | Exact native/MCP equality and nonempty denominator |
| `walking_snap` | OSMnx nearest nodes | Geographic bounds and 150 m rule | Brute-force great-circle distance comparison, invalid remote coordinate rejection |
| `walking_accessibility` | NetworkX reverse Dijkstra | Destination connectors, all origins, keyed routes, assumed speed and a report with per-school changes against the open network | Per-origin forward Dijkstra and library enumeration, native/MCP CSV and report equality, report rows checked against CSV and access tags |
| `walking_compare` | Existing baseline/closure solver outputs | Compatible runs, summary identity and row reconciliation, all schools' states, threshold crossings, lost reachability and closed keyed-edge membership | Complete CSV/route joins, rejection of contradictory summaries, historical CSV equality, monotonicity and native/MCP diagnostics. Two-host JSON claims apply to the historical diagnostic revision. |
| `walking_route` | NetworkX shortest path, OSMnx k-shortest paths | Feature endpoints, actual parallel keys/connectors; optional closed-link membership and pairwise keyed/physical overlap | Ordered alternatives and totals vs CSV; both regression paths explicitly blocked in each city; reverse/parallel/avoiding synthetic cases; native/MCP equality and two-host JSON claims |
| `walking_isochrone` | NetworkX cutoff Dijkstra | Origin connector deducted, bounded sample | Exact reachable-node count/sample vs native cutoff; explicitly not a population/polygon estimate |
| `walking_network_stats` | NetworkX components, OSMnx bearings/entropy | Honest unsimplified/directed-length semantics | Native equality, positive finite entropy |
| `walking_node` | NetworkX node lookup | Explicit city, bounded adjacent-node inspection | Exact attributes, invalid ID rejection |
| `walking_edge` | NetworkX keyed-edge lookup | Explicit edge key and city | Exact original length/tags, invalid ID rejection |
| `walking_export_graph` | OSMnx GraphML | Unique mounted output with hash/size receipt | After stdio shutdown the verifier checks the file against the receipt and reloads it to compare node IDs, directed edge keys and lengths. The tool itself returns a receipt. |
| `walking_render_map` | GeoPandas/PyProj, Matplotlib | Projected routes and core, school status by shape and colour, counts, library access limits and attribution | PNG receipts, rejection of contradictory totals before drawing, visual review of baseline and closure in both historical cities |
| `walking_read_artifact` | Standard file I/O/hash | Allowlisted names, bounded pages, no arbitrary paths | Exact CSV hashes, route pagination and path/size rejection |

Resources: `walking://case`, `walking://{city}/manifest`, `walking://{city}/graph`. The suite reads each family. Prompt: `municipal_walking_review(city)`; discovery and content are checked. Some hosts expose prompt/resource helpers and others expose only tools; host-specific gaps must be reported, not disguised as protocol failure.

Missing input, unknown city/feature/node/edge, remote coordinates, invalid budgets/speeds, nonexistent closure links, duplicate run IDs, arbitrary artifact paths, incompatible comparisons and excessive output limits are rejection cases. Each check asserts the reason, not only an error flag.

Agent review exposed a specific interpretation hazard: k-shortest paths can overlap. `walking_route` alternatives do not establish availability after a link closure; inspect the new per-rank flags and overlap, then use the separately solved closure analysis for modeled rerouting. The [version-1 narrative review](evidence/narrative-review.md) preserves the original Amsterdam/Helsinki errors. The [current dossier](evidence/issue-39/README.md) records all four hosts' matching diagnostic results and passing targeted JSON claims while retaining broader Hermes prose qualifications.

The [library access checker](../../tools/check_walking_access.py) runs
outside the MCP server. It checks the [two historical tables](review-20261216.md)
against source tags, OSM timestamps, route CSVs and per-school diagnostics.
It leaves the routing rules and all 15 server tools unchanged.

Not admitted: all of OSMnx, all original MCP tools, every driver/parameter, motor-speed imputation, DEM/elevation/grade, metric intersection consolidation, calibrated pedestrian simulation, barriers/turn restrictions, continuous-edge isochrone polygons, wheelchair routing, population coverage, authoritative school/library completeness, or whole-city/global reachability. Add a new operation only with its data contract, municipal need and native comparison.
