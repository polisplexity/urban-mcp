# Urban MCP in Codex

The [local gateway](../tools/unified_mcp.py) exposes one stdio endpoint named `urban_mcp`. It retains each backend's tool schema and results. Ask for `urban_catalog` with no arguments for names, or pass a module such as `walking` to inspect the original instructions and resource paths. A listing describes the last complete discovery. The gateway checks live tool names, input and output schemas and annotations when each backend starts.

| Modules | Tools | Scope |
|---|---:|---|
| municipal | 22 | Helsinki service inventory and GDAL |
| walking, local | 23 | Helsinki and Amsterdam walking, offline synthetic grid |
| vegetation | 26 | Historical land cover and its own GDAL workspace |
| sumo, hello, trip | 17 | Bologna and Ingolstadt replay, separate synthetic route |
| swmm | 28 | Odense and Utrecht drainage replay |
| bim, land, city, lidar | 15 | Slab projections, land use, city models and heights |
| participation, queue, sensor, noise | 14 | Surveys, queue scenarios, bicycle counts and sound levels |
| load, office, shaking, temperature | 12 | Electrical load, office energy, shaking and weather stations |
| registry, shapely | 7 | Separate Toolkit discovery and local planar geometry |
| Gateway | 1 | Module index |

Start with the relevant status before any preparation. Keep research candidates separate from executable tools. Refer to [qualification](product-qualification.md) for the limits of historical and synthetic cases. SWMM sessions belong to the connection that opened them. Close sessions when done. The upstream two-worker limit remains in effect. Use distinct run IDs for new work. Do not write from multiple clients to the same workspace concurrently.

Unprefixed GDAL names use inventory files. Duplicate GDAL tools and prompts for vegetation have the prefix `vegetation_`. Duplicate resource schemes use `vegetation-`, for example `vegetation-catalog://workspace/summary/all`. The gateway strips these prefixes before dispatch. Other tool names are unchanged.

## Search the current connection

Ask your AI client to find tools before choosing an analysis. For example, “Which operations can measure a distance in metres? Show me the supported study areas, required inputs and possible writes before running anything.” The client can send these `tools/call` parameters.

```json
{"name":"urban_catalog","arguments":{"query":"radius_m"}}
```

Use `{"query":"raster_info"}` to compare the two GDAL workspaces, or `{"module":"vegetation","query":"raster_info"}` to narrow the results. Pass the public `name` to the gateway. For example, `vegetation_raster_info` calls `raster_info` inside vegetation. The bare name always belongs to municipal inventory. A vegetation-only installation still uses the prefix. Never substitute the backend name across workspaces.

* With no arguments, inspect all configured `modules`, their `module_info` and `unavailable_modules`. Supply just `module` for the original server instructions, resource names, templates and prompts.
* Supply `query` for up to six `operations` per page. All space-separated terms must occur as case-insensitive substrings across names, summaries, units, effects or scope. An empty string browses every operation. Keep the query and module unchanged and pass `next_offset` as `offset` until null. An unscoped search returns module details for the current page only. `match_count` counts listed matches. `tool_count` always counts all unique public names on the connection, including the gateway itself.
* Check `module_info` for coverage, prerequisites, limitations and an example starting call. Its `kind` distinguishes reference cases, examples, user inputs, discovery and research. The registry searches candidates. Its results confer no execution capability. A global text search can return `unavailable_matches` separately for known modules outside this profile. These have no callable examples. A listed module may still need a running engine or prepared inputs. Use `doctor`, the relevant status tool or `check_analysis_readiness`.
* Inspect the operation's `required`, `input_units`, `effect` and any additional prerequisites. Confirm the complete input schema and description in `tools/list`. Summaries stop at 350 characters. An empty units map means no explicit unit guidance for that operation. Never guess missing units. Treat `may_write` as a possible workspace or session change, `network_and_write` as potential acquisition and storage, and `may_delete` as possible removal. `read` describes the intended operation. These hints do not authorize any actions.

The `schema_sha256` digest covers the input schema, optional output schema and tool annotations. Object key order and top-level descriptions do not affect it. Array order and JSON types matter. When a backend starts, the gateway checks the live contracts against the saved discovery before forwarding. Duplicate names, changed schemas and changed annotations block dispatch. Review the change before refreshing the profile.

With the [development dependencies](../requirements-dev.txt), an existing complete catalog and the local BIM image, run `python -B tools/check_unified.py --discovery` to compare every page against `tools/list`, validate the example arguments, check the namespaces and execute the BIM example. This reads the complete saved listing and starts only the BIM backend. Run `python -B tools/check_unified_profile.py` for the isolated BIM-only check. Neither test establishes live readiness of other engines.

## Start with one module

Choose the modules your client should see. For example, with Python 3.11+, a local Docker engine with Compose and the [BIM image built locally](../cases/bim-footprints/README.md#run-the-read-only-case), run these commands in PowerShell from the checkout root. The BIM case uses an embedded IFC sample. It needs no Toolkit installation.

```powershell
$env:URBAN_MCP_MODULES = 'bim'
python -I -B -X utf8 tools/unified_mcp.py refresh
python -I -B -X utf8 tools/unified_mcp.py doctor --json
'{"name":"bim_slab_inventory","arguments":{}}' | python -I -B -X utf8 tools/unified_mcp.py call
```

For a persistent stdio client, use the [server configuration below](#connect-one-client) and add this line inside `[mcp_servers.urban_mcp]` for Codex. In other clients set the same variable in the server process environment. Restart the client. Ask it to list the slabs in the IFC sample using `bim_slab_inventory`. Expect four BIM tools plus `urban_catalog` and 15 slabs in the sample.

```toml
env = { URBAN_MCP_MODULES = "bim" }
```

Use comma-separated names from the table, for example `walking,vegetation`. Order and surrounding spaces are ignored. Empty, duplicated and unknown entries fail. Use the same selection for `doctor`, `refresh`, `serve` and `call`. To restore strict discovery of all 22 modules, remove the client setting and run `Remove-Item Env:URBAN_MCP_MODULES` in the PowerShell session.

Each subset has its own catalog under `.urban-mcp/unified/profiles/`. The full profile keeps `.urban-mcp/unified/catalog.json`. Discovery contacts only selected services and replaces that profile's catalog only after all selected services return valid, unambiguous listings. Missing or mismatched catalogs require a refresh. After a failed refresh restore the missing dependency and retry. Existing catalogs retain their last complete listing. Profiles share the same underlying case workspaces and permissions. Vegetation keeps its GDAL prefixes even when inventory is excluded.

## Check the local installation

From the checkout root, use an existing Python 3.11+ interpreter. These commands work before the first successful discovery.

```sh
python -I -B -X utf8 tools/unified_mcp.py doctor
python -I -B -X utf8 tools/unified_mcp.py doctor --json
```

The command checks the selected profile, defaulting to the full installation. It lists local image tags in the same Docker context as the launcher, checks the Compose plugin, looks for source files, Toolkit installation metadata, sample files and nonempty workspace inputs, and parses the cached catalog. It never builds, downloads, starts a container, selects a global Docker context or changes the catalog. Docker command output is excluded from the report.

The JSON field `modules` reports each service as `unconfigured` when excluded, `unavailable` when selected with a missing prerequisite or invalid profile catalog, and `available` when its local checks pass. If the profile has no usable catalog, every selected service is unavailable until discovery succeeds. Use `urban_catalog` for the configured list and test an actual operation to confirm live behavior.

A zero exit code indicates the checked prerequisites are present. Exit code 1 lists missing prerequisites. In JSON, inspect `checks` by stable `id` and use `action` for each failed check. For a new installation, resolve missing runtimes and inputs before running `refresh` to create the catalog. If the engine is unavailable, resolve that first and rerun the command before acting on image failures.

These checks do not establish image or dataset integrity, a functioning Python environment inside the Toolkit, a successful live MCP call, or municipal qualification. Use the integration checks below for actual operations. See [the release roadmap](https://github.com/polisplexity/urban-mcp/issues/87) for the clean-install and portability milestones.

## Choose a Docker context

Run `docker context show` in the launch environment. With no Urban MCP override, the gateway uses the name returned by that command. To pin a different local context for the gateway, set `URBAN_MCP_DOCKER_CONTEXT` in the MCP client process environment. For example, to check an existing context named `default` in a POSIX shell, run the following command.

```sh
URBAN_MCP_DOCKER_CONTEXT=default python -I -B -X utf8 tools/unified_mcp.py doctor --json
```

In PowerShell, set `$env:URBAN_MCP_DOCKER_CONTEXT = 'default'` for the current process before launching the command. Remove the override with `Remove-Item Env:URBAN_MCP_DOCKER_CONTEXT` to follow Docker again. For a desktop client, configure the environment of its stdio server directly. A shell variable set after the client started will not reconfigure a running server.

Doctor, discovery and tool execution check the name with `docker context inspect`. Invalid or unavailable names fail without silently choosing another engine. Each gateway process pins the selected name at its first Docker operation. Restart the process after a context change. The gateway passes the selection with `--context` and leaves Docker's global setting untouched.

Use a trusted local engine that can access the same host files as the launcher. Compose paths and bind mounts may contain spaces. A remote daemon cannot generally see local files. Run doctor and refresh with the same environment as the client. The Windows run and the limits of POSIX fixture coverage are recorded in the [test record](../MASTER_TEST_RECORD.md).

## Local dependencies and maintenance

The full operator configuration uses Python 3.11+, a local Docker context with Compose and Linux containers, prebuilt local images for the 20 Docker services, and a sibling checkout of Urban MCP Toolkit with its own installed `.venv` including Shapely. Keep the gateway script and both checkouts at their configured locations. The package for local walking is the repository's synthetic grid. The temperature ZIP belongs at `.urban-mcp/unified/24REDMET.zip`, and the Hello fixture uses the case's prepared inputs. Keep the dedicated `municipal`, `walking`, `vegetation`, `sumo`, `swmm` and `local` work directories under `.urban-mcp/unified/` outside Git. Original records remain separate. Use case preparation workflows for any changed datasets or methods.

From the repository root, after a reviewed change to the installed tools, run the first command to rediscover the full catalog. Use the second for a single request outside an active MCP session. The final command starts the server used by Codex.

```powershell
.tools/venv/Scripts/python.exe -I -B -X utf8 tools/unified_mcp.py refresh
'{"name":"urban_catalog","arguments":{"module":"sumo"}}' | .tools/venv/Scripts/python.exe -I -B -X utf8 tools/unified_mcp.py call
.tools/venv/Scripts/python.exe -I -B -X utf8 tools/unified_mcp.py serve
```

A restarted client reads the updated catalog. Running services start on demand. The five city backends retain their sessions until disconnect. Other backends stop after each request. A failed or cancelled operation is never retried automatically.


## Recover from a failed call

Read the response before issuing another operation. The gateway sends one request and never automatically repeats it. A timeout, cancellation or disconnection can leave a write in progress or an output already saved. Reconcile run IDs and artifacts before deciding whether you need another run.

Tool failures have `isError: true`, a short text explanation and a machine-readable object under `_meta["org.polisplexity/error"]`. The one-shot `call` command exits with code 1 for a failed tool and does not export the error as a result. Protocol failures retain the JSON-RPC numeric error code and carry the same recovery fields in `error.data`. A host that hides metadata can read the bracketed category and next action in the tool text. For example, an incomplete starter profile produces this recovery object.

```json
{
  "code": "invalid_input",
  "message": "Invalid request or arguments.",
  "next_action": "Check the method, tool name, required fields and units against tools/list.",
  "automatic_retry": false,
  "diagnostic": "Provide one profile with start_utc, interval_minutes, unit and series."
}
```

| Code | What to check |
| --- | --- |
| `invalid_input` | Inspect the schema. For the starter example, omit the whole profile or supply every field with equal-length series. |
| `missing_data` | Verify the data, source permission and expected version. Use module status or project readiness before staging files. |
| `unsupported_region` | Check the supported cities, study geometry, coordinate order, units and CRS. Never silently substitute a city. |
| `restricted` | Ask the operator to verify permissions. Leave restrictions in place. |
| `project_not_selected` | Call `list_projects` and `select_project` on the current connection. |
| `session_disconnected` | Discard the old session ID. Reconnect and inspect existing results before starting another session. |
| `timeout` | Check the session or task status and saved outputs. A timeout does not establish rollback. |
| `contract_changed` | Review the backend version and rediscover the selected profile. |
| `backend_error` | Check local dependencies, model integrity and engine state. |

The gateway uses fixed messages and optionally preserves a recognized diagnostic. Older engines that supply only text can produce a generic category. Raw exceptions, unrecognized error text and backend stderr stay out of the client stream. Successful engine warnings and project readiness blockers remain part of the original results. The recovery contract applies to calls after startup. Local installation, setup and export destination errors remain CLI diagnostics.

For an outstanding request, send `notifications/cancelled` with its exact `requestId`. The notification has no response. Stop waiting for the cancelled result. A client can still send `ping` and inspect the catalog. A new connection starts without a selected project or live SWMM session.

Run `python -m unittest discover -s tests -p test_client_recovery.py` for cancellation, timeout, redaction and dispatch counts with an instrumented worker. With an existing full catalog and the local SWMM image, run `python -B tools/check_client_recovery.py` for two fresh stdio connections and a synthetic drainage model. The check requires no historical study inputs.

## Connect one client

If you installed the development wheel, [generate the client settings](../launcher/README.md#generate-client-settings) for your installation. The configuration below starts the gateway directly from the checkout.

For a full installation or a profile including `registry` or `shapely`, install the [Toolkit](https://github.com/polisplexity/urban-mcp-toolkit) in a sibling directory named `urban-mcp-toolkit` with its editable geometry extra. The tested revision was `9b75956`. Keep each runtime in its own environment. Build the images and prepare the licensed inputs using the relevant [case instructions](../README.md#executable-cases-on-main). Docker runs use the local images without pulling. The registry searches research metadata and never installs a candidate.

After discovery, configure one stdio server. Replace both absolute paths with your local Python interpreter and checkout. Keep only this entry for Urban MCP in the client. A Codex TOML example follows.

```toml
[mcp_servers.urban_mcp]
command = "C:/Urban/urban-mcp/.tools/venv/Scripts/python.exe"
args = ["-I", "-B", "-X", "utf8", "C:/Urban/urban-mcp/tools/unified_mcp.py", "serve"]
startup_timeout_sec = 60
tool_timeout_sec = 600
```

## Check two independent stdio clients

From the repository root, use Python 3.11 or later with venv, Node.js 20 or later on PATH and a fresh output directory. The shell examples assume a single launcher wheel in the build directory.

```sh
python -m pip wheel --no-cache-dir --no-deps --wheel-dir .urban-mcp/dist .
python -I -B tools/check_mcp_clients.py .urban-mcp/dist/urban_mcp-*.whl .urban-mcp/compat-starter
```

The [Python client](../tools/check_mcp_clients.py) reads the generated Codex TOML entry and sends numeric request IDs with MCP 2025-11-25. The [Node client](../tools/compatibility_client.mjs) reads the generic JSON entry and sends string IDs with MCP 2025-06-18. Each launches the offline installation in its own working directory. Neither edits an AI host profile. Both offer empty client capabilities, verify the server's tools, resources and prompts, and check that a rejected subscription (JSON-RPC `-32601`) leaves the connection responsive. The harness allows 60 seconds for initialization, 120 per subsequent reply and 30 for shutdown.

CI runs the starter check. Both clients page through `urban_catalog`, correct an invalid load profile, create and select a synthetic project, then close stdin. After reconnecting they check that the project persists without an active selection, select it again and repeat a load calculation. The starter has no resources or prompts to retrieve.

To exercise real resources and prompts, use a local Docker context with Compose, access to the temporary mounts and both `urban-mcp-inventory:dev` and `urban-mcp-vegetation:dev` already built. This command includes the starter check.

```sh
python -I -B tools/check_mcp_clients.py .urban-mcp/dist/urban_mcp-*.whl .urban-mcp/compat-gdal --gdal
```

Each client gets a disposable runtime with networking disabled for the two engines. The same file name refers to one synthetic point in the municipal workspace and two in vegetation. Both clients match `vector_info` and `vegetation_vector_info` to resource reads under their respective schemes. Encode the entire file parameter, including slashes, as in `metadata://%2Fdata%2Fsample.geojson/vector`. Both retrieve the original and aliased CRS prompts with an explicit destination CRS. The check compares the returned messages without acting on them.

Keep the complete JSONL transcripts private. Each run writes a `receipt.json` with their hashes. The [recorded example](stdio-compatibility.json) includes full error, correction and resource exchanges. The suite compares complete stable replies across clients, verifies negotiation separately and checks generated project metadata within each session. Transcript hashes can vary with project IDs and creation times. Both clients follow MCP list cursors if present. In this run only the catalog needed multiple pages. The tests cover orderly disconnection over stdio. They do not measure host latency, forced crashes, HTTP transport or AI agent behavior.

## Repeat the integration checks

With just the BIM image built, run `python -B -X utf8 tools/check_unified_profile.py`. This creates a temporary checkout containing the gateway and BIM Compose file, verifies strict startup without a full catalog, checks failed discovery against a missing Docker context, and calls the IFC inventory over stdio after recovery. The full suite below uses all 22 modules.

The [17 December 2026 report](unified-mcp-coverage.json) lists the successful calls by tool. See the [test record](../MASTER_TEST_RECORD.md) for the observed failures, corrections and limits.

The [stdio client](../tools/check_unified.py) uses a new temporary folder under `.urban-mcp/gateway-checks/` for every group. It copies the Helsinki inventory snapshot ZIP, the Amsterdam walking inputs, the Helsinki vegetation inputs, the Bologna SUMO inputs, the Odense SWMM sources and the temperature ZIP from the provisioned gateway. Use the locked snapshots. The harvest calls verify or unpack them. The tests do not require a language model. Allow several minutes and several gigabytes of free disk space. The suite keeps results for inspection, including the two full 72-hour drainage outputs.

```powershell
.tools/venv/Scripts/python.exe -B -X utf8 tools/check_unified.py
```

To split the work, pass one or more group names after the script name. The groups are `municipal`, `walking`, `vegetation`, `sumo`, `swmm` and `examples`. The last group includes the local walking study, both SUMO reference services, both Toolkit services, the module index and the [41 small-case requests](../tests/unified-examples.json). Its hand-entered sensor, queue, geometry, energy and consultation values exercise interfaces only.

Each completed group prints its folder name. Pass `--verify` followed by the six folder names from the same revision to check the recorded response hashes and produce compact per-tool call counts. The verifier requires one successful group of each kind, identical duplicate-free tool lists and successful coverage of every advertised name. The recorded full profile had 165 names. The verifier derives the required set from discovery. Repeated steps and simulations increase the call count only. Successful calls require content and no MCP error. Selected checks also verify returned IDs, generated files, a planar area, a hotstart and an explicit cancellation state. Model quality, all input combinations and human review require separate evidence.
