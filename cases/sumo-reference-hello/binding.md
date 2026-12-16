# Inspect a synthetic SUMO route over MCP

The read-only tool `inspect_sumo_hello_route` checks the six original files, reads the network with **sumolib 1.28.0** and returns the lane lengths, speed limits and proposed launch settings. It accepts `{}` or `{"vehicle_id":"veh0"}`. The example contains one scheduled car. It has no measured arrival time or real-world traffic counts.

## Run from the repository root

Use Docker with Linux amd64 containers. The first two commands require access to the pinned public inputs and build dependencies. The inspection service has networking disabled, read-only mounts and no credentials.

```sh
python tools/reference_case.py --fetch-for-review
docker compose --profile sumo build sumo
docker compose -f cases/sumo-reference-hello/compose.yaml run --rm -T hello inspect
docker compose -f cases/sumo-reference-hello/compose.yaml run --rm -T hello verify
```

The `urban_mcp_hello` entry in the [client configuration](mcp.json) starts the inspection service with the repository root as the client's working directory. If the client starts elsewhere, supply the absolute path to [compose.yaml](compose.yaml) after `-f`. The second entry starts the [trip service](trip.md). A client can send this `tools/call` request to the inspector after initialization.

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {"name": "inspect_sumo_hello_route", "arguments": {"vehicle_id": "veh0"}}
}
```

The two external lanes on `route0` measure 500 m and 1 m. Both have a 13.9 m/s speed limit. The 0.1 m internal connector appears separately. `veh0` is scheduled to depart at second 1. Any other vehicle ID returns a tool error. The [receipt](evidence/binding-20261216.json) records the full successful result and recovery after an invalid ID. The [verification script](verify_binding.py) compares both the text and structured MCP payloads against a direct call.

## Native input plan

The [original file review](README.md) records EPL-2.0 coverage, attribution and exact source identities. All six files remain unchanged under `/inputs`. The original `hello.sumocfg` names `hello.net.xml`, `hello.rou.xml` and `hello.settings.xml` relative to its own location. The construction nodes and edges check the prebuilt network. They are not extra simulation inputs.

The following command prints a separate configuration as UTF-8 XML. It does not run the model.

```sh
docker compose -f cases/sumo-reference-hello/compose.yaml run --rm -T hello render-config
```

For the planned native comparison, save those exact bytes at `/work/hello.run.sumocfg` inside a fresh output workspace. Use separate workspaces for the native and MCP runs. Check the SHA-256 against `config_sha256`. The generated file uses absolute input paths to keep references valid outside the original directory.

| Setting | Source or decision |
| --- | --- |
| Begin 0 s, end 10,000 s | From the original configuration |
| Seed 37, randomization disabled, 1 s step | Explicit choices for repeatability. The original configuration omits these values. |
| Headless operation | Retain the settings file. Its playback delay has no effect on the step length. |
| Trip records and statistics | Request `/work/tripinfo.xml` with unfinished and undeparted records, and `/work/statistics.xml`. These are expected output paths. |

SUMO 1.28.0 parsed the settings through `--save-configuration` and exited before simulation. The receipt contains the proposed native argument vector. The separate [native replay](README.md#run-the-native-trip) used those settings to measure the simulated trip and test cleanup.

## Which MCP can use the plan?

The installed [original SUMO-MCP-Server](https://github.com/XRDS76354/SUMO-MCP-Server/blob/6b62a25c1b13751d636309a03e4388594fcd7620/src/server.py) reports 11 tools. Its [package](https://github.com/XRDS76354/SUMO-MCP-Server/blob/6b62a25c1b13751d636309a03e4388594fcd7620/pyproject.toml) is version 0.1.0. The stdio handshake reported 1.25.0, matching the installed MCP SDK, with protocol 2025-11-25. The [existing Dockerfile](../../adapters/sumo/Dockerfile) pins the upstream archive. The historical [municipal server](../../urban_mcp_sumo/server.py) restricts connections to a city and run ID. Do not send this file-based plan to that server.

The original server advertises `control_simulation(action, params)` and `query_simulation_state(target, params)`. Only the first argument of each is required. Their schemas allow an optional object or null for `params`. We inspected [the connection code](https://github.com/XRDS76354/SUMO-MCP-Server/blob/6b62a25c1b13751d636309a03e4388594fcd7620/src/utils/connection.py) for the nested values and recorded exact request objects in `inspection.result.upstream_call_plan`.

1. Connect a fresh process to the derived file with the GUI disabled, port 8813 and a 45 s connection timeout. The seed and time step belong in the XML. The alternative [simple runner](https://github.com/XRDS76354/SUMO-MCP-Server/blob/6b62a25c1b13751d636309a03e4388594fcd7620/src/mcp_tools/simulation.py) adds `--random`.
2. Request the absolute target time of 10,000.0 seconds. A step argument of zero advances one step. See [TraCI's step implementation](https://github.com/eclipse-sumo/sumo/blob/daf91b5578901d599ac9af53f49d26eeb9aefc3b/tools/traci/connection.py).
3. Query the simulation state. Per-step vehicle counts cannot establish a cumulative trip total. Use the requested trip records in the later comparison.
4. Disconnect even after an error and check process termination independently.

The original server returned an unknown-action message with `isError=false` in a harmless negative probe. Check response text as well as transport status. The inspection verifier exercised version discovery and this error path only on the original server. The separate [trip verifier](verify_trip.py) executes the control sequence and checks the [result](evidence/trip-20261216.json) against native SUMO. No independent agent trial or municipal validation follows from this input inspection.
