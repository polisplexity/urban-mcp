# Helsinki inventory from another MCP client · 16 December 2026

[Issue #36](https://github.com/polisplexity/urban-mcp/issues/36) asks whether
another client can reproduce the district inventory. A Node.js client on
Windows received all 34 rows for each service over stdio. Both tables
matched the Linux container's native results byte for byte. They contain
46 library records and 23 health-station records. Each CSV is **1,143 bytes**,
so checking size alone would miss a swap.

[Windows receipt](evidence/node-client-20261216.json) ·
[Library table](evidence/districts-library-20261216.csv) ·
[Health-station table](evidence/districts-health-20261216.csv) ·
[Client source](../../tools/check_inventory_client.mjs)

This is a deterministic test by the project team. Community reproduction
and review remain open. The client tests six municipal tools. The Python
suite covered 19 tools at the time of this receipt and now includes the
[district audit](district-audit.md) as a twentieth tool. Both approaches
leave evaluation of an agent's final answer to a separate review.

## Repeat the client test

Use a clean checkout and the [Docker instructions](README.md#reproduce-from-main-in-docker)
through both native inventories. Keep the same user and group settings.
The reference directory must contain the locked `snapshot.zip` and
`results/native-library` and `results/native-health`. Use Node.js 24 to
match the Windows test, with Docker Compose and the local image already built. The client
uses built-in modules only. Run from the repository root.

```sh
node --test tests/inventory_client.test.mjs
node tools/check_inventory_client.mjs "$URBAN_MCP_WORKDIR" .urban-mcp/helsinki-node
```

With Docker Desktop and Node.js on Windows, the equivalent client command
in PowerShell uses a Windows path to the reference workspace. If the
reference was prepared in WSL, keep it on a drive shared with Docker.
Use a separate output directory for each attempt.

```powershell
node tools/check_inventory_client.mjs .urban-mcp/inventory-main-reproduction .urban-mcp/helsinki-node-win
```

The client creates the destination itself and refuses reuse. It verifies
the archive length and SHA-256, copies only that archive, then starts
`inventory serve` with networking disabled in Compose. The server initially
reports missing inputs because the cached ZIP has not yet been restored.
The client requests snapshot restoration and preparation, then checks the
active observation, recipe, harvest receipt and source code fingerprints.

The next two calls deliberately request an unknown category and its
missing CSV. Both must fail with the expected reasons. In the same
session, the client discovers the exact service IDs from complete catalog
responses, creates the two inventories and reads their CSVs.

- It checks the selected IDs, snapshot and mount paths, then compares the
  returned summary with the saved JSON and its native counterpart. The
  cross-workspace comparison ignores only the output directory and the
  two GeoPackage hashes, since generation timestamps may differ.
- It compares the complete UTF-8 content with the digest returned by MCP, the
  client's mounted result, the separate native run and the published
  CSV. Text and structured results must agree when both are present.

A successful exit writes `client.json`. Local `requests.jsonl` and
`responses.jsonl` preserve the exchange for review. Keep the workspace
outside version control. On failure preserve the partial files, check
the first failed request, rebuild the image if the checkout changed and
retry with new directories. The [client tests](../../tests/inventory_client.test.mjs)
cover truncated results, service swaps, ambiguous or incomplete catalogs,
stale preparation code and summary comparison.

## Scope of the observation

On Windows x64, Node.js 24.13.0 launched Docker Desktop with Compose
5.8.1. The Linux amd64 container used Python 3.12.14, FastMCP 2.12.3
and MCP SDK 1.14.0. The case and Python package from
[`e3bd574`](https://github.com/polisplexity/urban-mcp/commit/e3bd5741f105e6e1a06c184599dd693fe2d7bf63)
were mounted read-only over the local dependency image. The recorded
client hash identifies the new checker. The [Ubuntu workflow](../../.github/workflows/municipal.yml)
builds the image from the checkout. The Windows observation covers the
external client and Docker transport. The geospatial engine ran on Linux.

The session negotiated protocol `2025-06-18`. Its 14 requests include
initialization, discovery and 12 tool calls, with the two expected
rejections. A separate run passed 86 native and MCP checks, including
recovery from missing prepared data, and 69 original-server regressions.
The local client also refused a changed archive, a short archive and a
previously used destination. No live acquisition or new model session
was required.

## What the two historical hosts establish

The [original task](agent-task.md) asks for a blind municipal analysis,
including vector and raster work and a Spanish answer. The Node.js test
covers the district tables only. The [November observations](evidence/agents.json)
report separate, initially empty workspaces. The [trace checks](../../tests/test_inventory_clients.py)
link each service to its run ID and CSV digest.

| Observation | Recorded activity | Limits of the archived evidence |
| --- | --- | --- |
| [Codex CLI](evidence/codex-answer.md) 0.167.0-alpha.3.2, GPT-6.1-sol | 25 calls to 13 tools. Three deliberate errors and a rejected reprojection. The same reprojection succeeded after recording the justification. | 16 excerpts reach 800 characters. Both CSV excerpts end within district 402. |
| [Hermes](evidence/hermes-answer.md) 0.18.2, Claude Sonnet 4.6 | 18 calls to 12 tools and six resource or prompt actions. The quality resource failed before preparation and returned data afterward. All three deliberate errors are visible. | 18 excerpts reach 800 characters. Both CSV excerpts end at district 202. Per-call status is absent and the host end time is null. |

All four CSV excerpts include the correct digest and some rows. The
excerpts cannot establish full delivery or prove that the clients saw
only the submitted task. The two 500 m buffers used different resolutions
(32 and 16). Matching tables do not establish identical buffer geometries.
The [original findings](findings.md) retain the schema problems and early
misinterpretation of the population difference. The [later review](review-20261216.md)
documents the incorrect library ranking in the archived Hermes answer.
Keep the answers as observed.

## What a community reviewer can add

Record the operator, tested commit, image, OS, architecture, Docker and
client versions, exact commands, changes needed, failures and recovery.
Compare both tables and report the first difference if a hash changes.
For a new model host, also record the task and submitted prompt hashes,
the actual empty mount, full permitted responses, the observed answer and
a separate claim review. Use a versioned task for another host prefix.
The [host runner](../../tools/run_agent_check.py) rejects a city other than
Helsinki for this case and checks the expected data directory before
launch. Confirm the actual mount in an external Hermes profile separately.
Share only reviewed public material without credentials or private logs.

This Helsinki replay cannot establish service adequacy, walking access or
calibrated demand. Inventory still needs a second initial city and a
[third city operated and reviewed independently](../../docs/product-qualification.md)
before final-product qualification.

The [locked snapshot](snapshot.lock.json) and derived tables retain
CC BY 4.0 attribution to the City of Helsinki Service Map and City of
Helsinki Urban Research and Statistics / Statistics Finland. Urban MCP
contributors prepared the district assignments, counts and rates.
See [sources and limitations](recipe.json). No endorsement is implied.
