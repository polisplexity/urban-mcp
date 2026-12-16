# Hello SUMO synthetic trip

**One car completed the trip in 49 simulated seconds.** On 16 December 2026, Eclipse SUMO 1.28.0 and the [original server over MCP](evidence/trip-20261216.json) produced identical trip records and model statistics. This tutorial has no municipal observations. The independent agent exercise remains open.

## Available MCP operations

| Operation | Service | Evidence and limits |
| --- | --- | --- |
| [`check_sumo_hello_inputs`](trip.md#check-the-inputs) | `trip` | Checks the six pinned inputs, reports required units and identifies missing or incompatible demand. No simulation. |
| [`inspect_sumo_hello_route`](binding.md) | `hello` | Reads the synthetic network and proposed settings. Lane lengths alone cannot determine the travel time. |
| [`run_sumo_hello_trip`](trip.md) | `trip` | Runs one fixed trip through the original MCP server and compares the result with [native SUMO](native.py). |

For an independent host exercise, follow the [operator guide](handoff.md). Give the host the blind task and its assigned service. This page contains expected results.

## Run the native trip

From the repository root, use Python 3.12 and Docker with Linux amd64 containers. Fetch the six inputs and build the [existing runtime](../../adapters/sumo/Dockerfile) once. The last command works offline.

```sh
python tools/reference_case.py --fetch-for-review
docker compose --profile sumo build sumo
python cases/sumo-reference-hello/native.py --check
```

The runner resolves the local image to one immutable ID, checks the SUMO version and executable SHA-256, then renders the [reviewed configuration](evidence/binding-20261216.json). It uses seed 37 and one-second steps from 0 to 10,000 s. The runner checks the local image without pulling it. Image assembly can differ across hosts. The executable and configuration hashes must match.

| Output | Expected result |
| --- | --- |
| First run | `veh0` departs at 1 s, arrives at 50 s and travels 496 m. One vehicle is inserted and completes its trip. No collisions or teleports occur. |
| Missing configuration | SUMO names `missing.sumocfg`, exits with code 1 and leaves no result files. The original inputs stay intact. |
| Repeat | A fresh container produces the same trip attributes, simulation clock and statistics as the first run. |

The two external lanes total 501 m. SUMO starts the vehicle at 5.10 m on the first lane, crosses a 0.10 m connector and ends at 1.00 m on the last lane. The resulting travel distance is 500 − 5.10 + 0.10 + 1 = 496 m. Neither the speed limits nor the input schedule alone determine the arrival.

Each run uses a non-root process, no network, a read-only root filesystem, a temporary 80 MiB `/tmp`, one CPU, 1 GiB of memory and a 96-process limit. Inputs and the rendered configuration are mounted read-only. Only that run's `/work` bind mount is writable. The runner checks Docker's limits, mounts, exit and removal, with a 45 s timeout for each command. Peak usage was not measured.

Each invocation prints its directory under `.urban-mcp/cases/sumo-reference-hello/runs/` to stderr. Inspect `receipt.json`, each attempt's `logs/` and the successful `work/tripinfo.xml` and `work/statistics.xml` there. The recorded elapsed time includes Docker start and attachment. Comparison excludes host performance counters, timestamps and the local image ID. It preserves the complete trip and simulated time. Keep local inputs and XML outputs outside Git.

## Reproduce the check

Use Python 3.12 from the repository root. The first command shows the plan. The second downloads only missing files over HTTPS from the pinned Eclipse SUMO revision. It needs no account. The last command checks the same files offline without writing a receipt.

```sh
python tools/reference_case.py
python tools/reference_case.py --fetch-for-review
python tools/reference_case.py --check-local
```

Keep all six original filenames together in `.urban-mcp/cases/sumo-reference-hello/inputs/`. The [checker](../../tools/reference_case.py) compares the [manifest](case.json) with the reviewed file identities, then checks byte lengths, SHA-256 digests and Git blob IDs. It parses the verified bytes without expanding paths or downloading XML schemas. After a successful fetch, compare `.urban-mcp/cases/sumo-reference-hello/data-review-receipt.json` with the [review receipt](evidence/asset-review.json). The input check reproduces the historical blockers, `reference_assets_verified`, `execution_ready: false` and `engine_executed: false`. Run the checker without flags for current blockers.

If an input fails its digest check, preserve the failed copy outside the input directory for inspection. Restore the exact upstream bytes before retrying. Changing line endings can invalidate the file. The default Docker `preflight` command checks registry metadata. To check the cached files separately after building the profile, run the following command.

```sh
docker compose --profile preflight run --rm --build preflight tools/reference_case.py --check-local
```

## Which files belong together?

The [upstream directory](https://github.com/eclipse-sumo/sumo/tree/9a562c33fc452272ccd1fe5790632ae4e5ba7dc3/tests/complex/tutorial/hello/data) also contains a seventh file, `hello.netccfg`. The [upstream test runner](https://github.com/eclipse-sumo/sumo/blob/9a562c33fc452272ccd1fe5790632ae4e5ba7dc3/tests/complex/tutorial/hello/runner.py) uses it to rebuild the network with netconvert before simulation. That step would overwrite the pinned network. This review uses the original prebuilt network unchanged. A rebuild would require a separate directory, converter version, configuration and output hash.

| File | Role in the six-file set |
| --- | --- |
| `hello.sumocfg` | Native entry point with a time window from 0 to 10,000 seconds. It references the network, demand and GUI settings by basename. It specifies no seed or step length. |
| `hello.net.xml` | Network format 0.13. Two external edges, `1to2` and `out`, connect through junction 2. Lane lengths are 500 m and 1 m. The internal connector is separate. |
| `hello.rou.xml` | Vehicle `veh0`, type `Car`, is scheduled at second 1 on `route0` through both external edges in order. The simulation determines arrival. |
| `hello.settings.xml` | Viewport and playback delay for the graphical interface. The delay does not specify the simulation time step. |
| `hello.nod.xml` | Three construction nodes in local coordinates. Check their IDs against the network junctions. |
| `hello.edg.xml` | Construction edges. Verify their endpoints against the original nodes and the compiled external edges. |

The [tutorial](https://sumo.dlr.de/docs/Tutorials/Hello_SUMO.html) uses metres. The [network location fields](https://sumo.dlr.de/docs/Networks/SUMO_Road_Networks.html) specify an x offset of 250 m and `projParameter="!"`. The original x range is −250 to 251 m. The converted range is 0 to 501 m. Keep this coordinate system local. File generation dates and format numbers cannot identify a city, an observation year or the simulator used in a later run.

## Rights and attribution

Credit **Eclipse SUMO project, Hello SUMO tutorial test inputs**. Copyright remains with the respective authors or their employers, as described in the [project notice](https://github.com/eclipse-sumo/sumo/blob/9a562c33fc452272ccd1fe5790632ae4e5ba7dc3/NOTICE.md).

The [test suite instructions](https://github.com/eclipse-sumo/sumo/blob/9a562c33fc452272ccd1fe5790632ae4e5ba7dc3/tests/README_Tests.md) extend [EPL-2.0](https://github.com/eclipse-sumo/sumo/blob/9a562c33fc452272ccd1fe5790632ae4e5ba7dc3/LICENSE) to test inputs in subdirectories, including files without individual notices. The network also carries its own EPL-2.0 header. This review covers unchanged local downloads and synthetic tests. Preserve all headers. Urban MCP publishes the file identities and check results only. Upstream treats modified test inputs as derivative works. Review the source, licence and notice requirements before distributing any files or derivatives.

## Evidence and remaining steps

The [negative tests](../../tests/test_hello_assets.py) exercise missing, swapped and unsafe references, mismatched nodes, disconnected routes and invalid vehicle references. Input checks alone cannot establish travel times or compatibility with a particular server.

1. [#4](https://github.com/polisplexity/urban-mcp/issues/4) has a [verified input mapping](evidence/binding-20261216.json) and a [separate inspection tool](binding.py).
2. [#5](https://github.com/polisplexity/urban-mcp/issues/5) produced the [native baseline](evidence/native-20261216.json) with repeat, error, resource and cleanup checks.
3. [#6](https://github.com/polisplexity/urban-mcp/issues/6) produced the [MCP comparison](evidence/trip-20261216.json) with missing configuration, cancellation, shutdown and recovery checks.
4. [#7](https://github.com/polisplexity/urban-mcp/issues/7) has a [four-case protocol rehearsal](evidence/handoff-20261216.json). An independent agent's trace, artifacts and answer review remain pending.

The [historical Bologna and Ingolstadt experiments](../two-city-sumo/README.md) have separate data, runtime and evidence. The [independent third-city requirement](../../docs/product-qualification.md) remains open.
