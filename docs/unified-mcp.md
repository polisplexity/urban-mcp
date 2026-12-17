# Urban MCP in Codex

The [local gateway](../tools/unified_mcp.py) exposes one stdio endpoint named `urban_mcp`. It retains each backend's tool schema and results. Ask for `urban_catalog` with no arguments for names, or pass a module such as `walking` to inspect the original instructions and resource paths. A listing describes the last complete discovery. Each backend checks its live tool names and input schemas on first use.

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

## Check the local installation

From the checkout root, use an existing Python 3.11+ interpreter. These commands work before the first successful discovery.

```sh
python -I -B -X utf8 tools/unified_mcp.py doctor
python -I -B -X utf8 tools/unified_mcp.py doctor --json
```

The command checks the full local profile. It lists local image tags in the same Docker context as the launcher, checks the Compose plugin, looks for source files, Toolkit installation metadata, sample files and nonempty workspace inputs, and parses the cached catalog. It never builds, downloads, starts a container, selects a global Docker context or changes the catalog. Docker command output is excluded from the report.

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

This is an operator configuration. It uses Python 3.11+, a local Docker context with Compose and Linux containers, prebuilt local images for the 20 Docker services, and a sibling checkout of Urban MCP Toolkit with its own installed `.venv` including Shapely. Keep the gateway script and both checkouts at their configured locations. The package for local walking is the repository's synthetic grid. The temperature ZIP belongs at `.urban-mcp/unified/24REDMET.zip`, and the Hello fixture uses the case's prepared inputs. Keep the dedicated `municipal`, `walking`, `vegetation`, `sumo`, `swmm` and `local` work directories under `.urban-mcp/unified/` outside Git. Original records remain separate. Use case preparation workflows for any changed datasets or methods.

From the repository root, after a reviewed change to the installed tools, run the first command to rediscover the full catalog. Use the second for a single request outside an active MCP session. The final command starts the server used by Codex.

```powershell
.tools/venv/Scripts/python.exe -I -B -X utf8 tools/unified_mcp.py refresh
'{"name":"urban_catalog","arguments":{"module":"sumo"}}' | .tools/venv/Scripts/python.exe -I -B -X utf8 tools/unified_mcp.py call
.tools/venv/Scripts/python.exe -I -B -X utf8 tools/unified_mcp.py serve
```

Discovery replaces the local catalog only after all modules respond. A restarted client reads the updated catalog. Running services start on demand. The five city backends retain their sessions until disconnect. Other backends stop after each request. A failed or cancelled operation is never retried automatically.


## Connect one client

This configuration targets an already provisioned operator machine. Install the [Toolkit](https://github.com/polisplexity/urban-mcp-toolkit) in a sibling directory named `urban-mcp-toolkit` with its editable geometry extra. The tested revision was `9b75956`. Keep each runtime in its own environment. Build the images and prepare the licensed inputs using the relevant [case instructions](../README.md#executable-cases-on-main). Docker runs use the local images without pulling. The registry searches research metadata and never installs a candidate.

After discovery, configure one stdio server. Replace both absolute paths with your local Python interpreter and checkout. Keep only this entry for Urban MCP in the client. A Codex TOML example follows.

```toml
[mcp_servers.urban_mcp]
command = "C:/Urban/urban-mcp/.tools/venv/Scripts/python.exe"
args = ["-I", "-B", "-X", "utf8", "C:/Urban/urban-mcp/tools/unified_mcp.py", "serve"]
startup_timeout_sec = 60
tool_timeout_sec = 600
```

## Repeat the integration checks

The [17 December 2026 report](unified-mcp-coverage.json) lists the successful calls by tool. See the [test record](../MASTER_TEST_RECORD.md) for the observed failures, corrections and limits.

The [stdio client](../tools/check_unified.py) uses a new temporary folder under `.urban-mcp/gateway-checks/` for every group. It copies the Helsinki inventory snapshot ZIP, the Amsterdam walking inputs, the Helsinki vegetation inputs, the Bologna SUMO inputs, the Odense SWMM sources and the temperature ZIP from the provisioned gateway. Use the locked snapshots. The harvest calls verify or unpack them. The tests do not require a language model. Allow several minutes and several gigabytes of free disk space. The suite keeps results for inspection, including the two full 72-hour drainage outputs.

```powershell
.tools/venv/Scripts/python.exe -B -X utf8 tools/check_unified.py
```

To split the work, pass one or more group names after the script name. The groups are `municipal`, `walking`, `vegetation`, `sumo`, `swmm` and `examples`. The last group includes the local walking study, both SUMO reference services, both Toolkit services, the module index and the [41 small-case requests](../tests/unified-examples.json). Its hand-entered sensor, queue, geometry, energy and consultation values exercise interfaces only.

Each completed group prints its folder name. Pass `--verify` followed by the six folder names from the same revision to check the recorded response hashes and produce compact per-tool call counts. The verifier requires one successful group of each kind, identical tool lists and exactly 165 distinct successful names. Repeated steps and simulations increase the call count only. Successful calls require content and no MCP error. Selected checks also verify returned IDs, generated files, a planar area, a hotstart and an explicit cancellation state. Model quality, all input combinations and human review require separate evidence.
