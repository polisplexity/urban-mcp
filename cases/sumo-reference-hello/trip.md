# Simulate one trip through SUMO MCP

Call `run_sumo_hello_trip` to find out when a car arrives and how far it travels on the synthetic Hello network. The tool runs the original SUMO server on every call. It reports **49 seconds and 496 metres** for `veh0`, with zero waiting time. This exercise has no observed traffic or geographic reference.

## Run it

From the repository root, fetch the [six original inputs](README.md#rights-and-attribution) and build the existing Linux amd64 image once. Only the setup commands require network access.

```sh
python tools/reference_case.py --fetch-for-review
docker compose --profile sumo build sumo
```

Run a trip locally, then verify the full stdio path, error handling, cancellation and recovery.

```sh
docker compose -f cases/sumo-reference-hello/compose.yaml run --rm --no-deps -T trip run
docker compose -f cases/sumo-reference-hello/compose.yaml run --rm --no-deps -T trip verify
```

## Check the inputs

For an MCP client, use the `urban_mcp_hello_trip` entry in [mcp.json](mcp.json) with the repository root as the working directory. Supply the absolute path to [compose.yaml](compose.yaml) after `-f` if the client starts elsewhere. The input directory must exist for Docker to mount it. After initialization, request the input check.

```json
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"check_sumo_hello_inputs","arguments":{}}}
```

Proceed only on `status: inputs_verified`. Check the case, source revision, six file identities, vehicle ID and required units. This read-only operation checks the files without starting SUMO. A structured `blocked` response can arrive with a successful transport status. Inspect `code`, `detail` and `next_action`. A CSV demand header containing `id` and `depart_min` identifies the specific minutes-versus-seconds mismatch in the [exercise](handoff.md). A hash mismatch alone does not establish units. Restore the original reviewed file before retrying.

## Request the trip

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {"name": "run_sumo_hello_trip", "arguments": {"vehicle_id": "veh0"}}
}
```

An empty argument object selects the same vehicle. Other vehicle IDs return an MCP error. The tool fixes the files, server, time window, port and seed. The separate [route inspector](binding.md) only reads the inputs.

## Read the result

| Field | Interpretation |
| --- | --- |
| `departure_s`, `arrival_s`, `duration_s` | The trip record reports departure at second 1 and arrival at 50. Duration is the simulated time spent on the network. |
| `distance_m`, `waiting_s` | SUMO recorded 496 m and 0 s. The [distance calculation](README.md#run-the-native-trip) accounts for the initial position and junction connector. |
| `terminal_state` | TraCI state after a single advance to second 10,000. Its departure and arrival counters describe that query. Use the trip XML for individual events and totals. |
| `native_match`, `output_sha256` | Every trip attribute, simulation clock field and model statistic matched the [native receipt](evidence/native-20261216.json). The digest covers the same normalized object in sorted, compact JSON. Host performance counters and XML comments are excluded. |
| `process_cleanup` | The solver disappeared after disconnect, a state query reported no connection and the SDK released the server process. |

The [verification receipt](evidence/trip-20261216.json) records a successful run, rejection of an unknown vehicle and an identical retry. The verifier checks both the JSON text and structured result. It also exercises two failures with the real server.

- A missing file yields native exit code 1. The server returns a connection error as text with `isError=false`. The verifier requires the matching file diagnostic on stderr, no XML and a disconnected session.
- A cancellation immediately after connection skips the simulation step. The verifier triggers cancellation at that boundary, checks the live SUMO process and observes the disconnect. A new trip must succeed in the same scratch space.

## Why a single trip tool?

The [original server](https://github.com/XRDS76354/SUMO-MCP-Server/tree/6b62a25c1b13751d636309a03e4388594fcd7620) supplies `control_simulation` and `query_simulation_state`. These operations return acknowledgements and live state. Neither returns the completed car's distance and elapsed time after shutdown. The [trip tool](trip.py) follows the [reviewed request sequence](binding.md#which-mcp-can-use-the-plan), reads the finished XML and checks it against the direct run. All routing and vehicle dynamics come from Eclipse SUMO. The original server files are unchanged.

The [source review](../two-city-sumo/upstream-audit.md) records the alternatives. AgentSUMO rewrites the baseline configuration and changes rerouting. The reviewed shikharvashistha server discards the returned connection. The selected XRDS server can run this exact configuration through live control. Its simple runner adds `--random` and would change the experiment.

The [Dockerfile](../../adapters/sumo/Dockerfile) retains the MIT-licensed XRDS archive and notice. The upstream package is 0.1.0. The [runtime](../../adapters/sumo/runtime.lock.txt) uses MCP SDK 1.25.0, TraCI and sumolib 1.28.0 with Eclipse SUMO 1.28.0. The upstream project also declares `sumo-rl` and `requests`. Neither is installed in the tested image. The two exercised operations work without them. Other operations, including training and downloads, are outside this test.

The container has a read-only root, read-only inputs, no external network and a private 8 MiB work directory in memory. TraCI uses loopback inside the container. Each call gets a fresh server, verifies its source files and the executable, and uses the exact native settings. Calls sharing a service run one at a time. If another writer remains after cleanup, the service stops before reusing the directory.

In an initial direct probe, TraCI printed a retry line on the JSON-RPC stream. The server also outlived an eight-second wait after stdin closed. The tested path reuses the existing [stderr redirection](../../urban_mcp_sumo/compat.py) and SDK shutdown sequence. A first cancellation test interrupted that sequence and the process check stopped the container. The current worker keeps the channel available for disconnect. These results establish a bounded synthetic replay. An independent agent exercise and municipal qualification remain separate.
