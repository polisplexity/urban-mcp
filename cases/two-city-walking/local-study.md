# Run an offline school-to-library study

This walkthrough tests the transfer workflow with an invented grid. It needs the existing walking image, the current source tree and an empty output directory. No historical snapshots, downloads, provider accounts or host agents are required. Use only reviewed, permitted inputs. Follow the [package guide](local-case.md) before working with a different study.

## Reproduce the example

From the repository root in PowerShell, mount the five input files read-only. Give the CLI and the MCP server separate output directories. The image must already exist locally. The code mount selects the current working tree.

```powershell
$repo = (Get-Item -LiteralPath .).FullName
$package = Join-Path $repo 'cases/two-city-walking/fixtures/synthetic-grid'
$work = Join-Path $repo ('.urban-mcp/walking-example-' + [guid]::NewGuid().ToString('N'))
$native = Join-Path $work 'native'
$stdioOutputs = Join-Path $work 'stdio'
New-Item -ItemType Directory -Path $native,$stdioOutputs -ErrorAction Stop | Out-Null
$image = 'urban-mcp-walking:dev'
$common = @('run','--rm','--pull=never','--network=none','--read-only',
  '--cap-drop=ALL','--security-opt=no-new-privileges','--cpus=2','--memory=3g','--pids-limit=128',
  '--tmpfs','/tmp:rw,noexec,nosuid,size=128m',
  '--mount',"type=bind,source=$repo/urban_mcp_walking,target=/opt/urban-mcp/urban_mcp_walking,readonly",
  '--mount',"type=bind,source=$package,target=/data/local-case,readonly")
$cli = $common + @('--mount',"type=bind,source=$native,target=/data/local-results")
docker @cli $image preflight-local --city synthetic-grid
if ($LASTEXITCODE) { throw 'Review the input blockers before analysis' }
docker @cli $image analyze-local --city synthetic-grid --run-id base
if ($LASTEXITCODE) { throw 'Baseline failed' }
docker @cli $image analyze-local --city synthetic-grid --run-id cut --close 2 3
if ($LASTEXITCODE) { throw 'Closure failed' }
docker @cli $image compare-local --city synthetic-grid --baseline-id base --scenario-id cut
docker @cli $image read-local --city synthetic-grid --run-id cut --name report.md
```

The equivalent Python command prefix is `python -B -m urban_mcp_walking` with the walking dependencies installed and `URBAN_MCP_DATA` set to a fresh workspace that contains `local-case/`. Local runs go under `local-results/<city>/<run_id>/`. Every run repeats preflight. The package fixes the centre, projection, study radius, network buffer, connector limit, distance threshold and walking speed. An analysis receives a new identifier and optional closure pairs. Reusing a run ID is rejected. Use a fresh ID after inspecting a failed write.

Each `--close U V` removes all parallel edges between those nodes in both directions. Repeat it for up to ten pairs. Use node IDs from the supplied graph. The suggested link is a deterministic stress test based on baseline use. It carries no recommendation to change a street.

### Expected synthetic result

Each edge is 445 m. Three school points and one library point are on graph nodes. Connector lengths are zero to numerical precision. The threshold is 1,200 m inclusive and speed is assumed to be 4.8 km/h.

| School | Baseline | Without link 2 ↔ 3 | Change |
| --- | ---: | ---: | --- |
| `fixture/1` | 890 m | 1,780 m | Crosses the threshold |
| `fixture/2` | 445 m | 1,335 m | Crosses the threshold |
| `fixture/5` | 445 m | 445 m | Unchanged |

Coverage falls from three of three to one of three. Both affected schools still have routes. As a separate test, run `analyze-local --city synthetic-grid --run-id isolate --close 1 2` and compare `base` with `isolate`. School `fixture/1` loses its route. Coverage falls to two of three with zero finite crossings. These distances and node IDs apply only to the fixture.

The [report guide](README.md#auditing-reports-and-maps) explains the school table. In the isolation report, the missing distance and destination for `fixture/1` are shown as dashes. It did not switch libraries. In the other closure, `fixture/1` has a detour of 890 m and still reaches `fixture/3`. The question mark beside that library flags unknown access. No field visit was made. The four local study artifacts are the summary, CSV, GeoJSON and Markdown report. Map rendering belongs to the historical interface.

## Connect a local MCP client

Use the same options with the second directory and the interactive stdio flag. Configure the client to start the command directly with expanded arguments and absolute paths. The server waits for MCP messages on standard input.

```powershell
docker @common -i --mount "type=bind,source=$stdioOutputs,target=/data/local-results" $image serve-study
```

The separate `serve-local` interface still offers just the read-only input check. Only `serve-study` enables writing study runs. Neither exposes acquisition. The [transfer tests](../../urban_mcp_walking/test_transfer.py) use the MCP SDK with a real stdio subprocess, independently of any agent provider.

### Guide for an agent reviewing any mounted study

1. Obtain the exact approved key and scenario from the operator. Call `walking_local_preflight` with `city`. Stop on a false `input_checks_passed`. Report the listed actions, preserve the files and request corrected inputs. Do not substitute another study.
2. Call `walking_local_accessibility` with `city` and a new `run_id` for the baseline. Omit `closures`. Record the kind, manifest and recipe hashes, source, observation period, units, denominator, warnings and suggested link. A suggested pair may be absent.
3. Run the same tool with a different ID and an explicit `closures` list of objects containing integer `u` and `v` values. For an authorized stress test, copy only those two fields from the suggested link. Record the actual removed edges.
4. Call `walking_local_compare` with `city`, `baseline_id` and `scenario_id`. Reconcile coverage losses with the per-school transitions. Distinguish a route exceeding the threshold, a route lost entirely and a route that was already unavailable.
5. Call `walking_local_read_artifact` for each run with `city`, `run_id` and `name`. Read `summary.json`, `accessibility.csv`, `routes.geojson` and `report.md`. Start with `offset=0`. The client keeps the requested offset. Each response gives the full character count, the page text and `next_offset`. Follow that cursor until null. The limit is 1 to 50,000 characters per call. Reassemble the text in order and compare its UTF-8 SHA-256 with the returned hash and the matching native file. Matching run IDs in separate directories allow exact summary comparisons.
6. State the study kind, assumptions and exclusions. Count school objects, never residents or pupils. Report unknown library access, unverified entrances and straight connectors. Preserve attribution and license. Keep synthetic tests and municipal candidates distinct. A successful call establishes neither calibration nor independent acceptance.

## Rejection and recovery

An empty mount gives an identity blocker. Supply the intended read-only package and repeat the check. A nonexistent pair fails before creating its run, so the same unused identifier can then be used with the correct pair. Reading another path, comparing the runs in reverse order or mixing input versions must fail. Restore the reviewed package or use separate new runs for another version. The original outputs remain in place.

Use a private output directory without links or concurrent writers. The summary records the hashes of the other three outputs. These checks detect inconsistent files. They cannot authenticate a coordinated replacement of the package, lock and outputs. The [independent review policy](../../docs/product-qualification.md) remains in effect.
