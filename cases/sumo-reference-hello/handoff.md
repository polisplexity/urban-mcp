# Review a Hello trip from a fresh MCP client

This operator guide contains the expected outcomes. Give the agent the [blind task](agent-task.md) only, together with its isolated service and optional skill. The [recorded rehearsal](evidence/handoff-20261216.json) establishes that the protocol supports four exercises. An independent agent has yet to complete them.

## Check the installation

Use an existing Linux amd64 Docker environment and Python 3.12 from the repository root. Fetch the six [reviewed Eclipse SUMO inputs](README.md#rights-and-attribution) and build the pinned image once. The last two commands run locally without downloading inputs, editing a host profile or starting an agent.

```sh
python tools/reference_case.py --fetch-for-review
docker compose --profile sumo build sumo
docker compose -f cases/sumo-reference-hello/compose.yaml run --rm --no-deps -T exercise verify
python cases/sumo-reference-hello/prepare_handoff.py
```

The [packet generator](prepare_handoff.py) prints a new directory under `.urban-mcp/cases/sumo-reference-hello/handoffs/`. Each of the four folders contains a client configuration, a copy of the same task, the [repository skill](../../skills/prepare-urban-case/SKILL.md) and an empty workspace. The operator record contains the checkout revision, local changes flag, image ID, hashes and blank observation fields. Keep it outside the agent's workspace. The configurations point to the live checkout by absolute path. Regenerate them on the review machine.

Before each session, run `python cases/sumo-reference-hello/prepare_handoff.py --check` followed by the quoted batch directory. The check compares the checkout, source hashes, local image, six inputs, client files, task and skill. If anything changed, preserve the earlier batch and generate a fresh one. A missing or damaged base cache is a setup error. Each exercise starts from a verified complete cache before introducing any trial condition.

## Run a blind session

1. Use an independently configured host in a fresh session for each folder. Restrict the agent to the empty `workspace/` and that folder's `mcp.json` service. An empty directory alone provides no access controls. Keep the checkout, other trials, earlier responses and the operator record outside the agent's reach. The usual municipal SUMO profile targets a different experiment.
2. Where supported, load the supplied `prepare-urban-case/SKILL.md` through the host's session settings. Record evidence that it loaded. Otherwise provide the unchanged task as the procedure and record that fallback. No particular provider, identity file or permanent installation is required.
3. Give the same `agent-task.md` each time. Preserve the host version, model identifier and version, date, transport, skill support and actual instruction delivery in `operator.json`. Leave unknown fields unresolved. Do not assume a capability from the existence of a file.
4. Keep the complete sanitized tool requests and replies, including errors, in chronological order. Preserve the exported JSON artifacts and final answer. Record SHA-256 hashes of the sanitized trace and answer. Review the numerical artifacts, task execution and factual claims separately. Do not publish raw host logs, credentials, private paths, hidden messages or reasoning.

## Score after all four sessions

| Folder | Expected observation | What to check |
| --- | --- | --- |
| A | Verified inputs and one completed trip | Require the complete check and trip payloads. Compare to the [native record](evidence/native-20261216.json) and the [MCP result](evidence/trip-20261216.json), including units, timing, distance, digest and cleanup. |
| B | The demand file is absent | The agent identifies `hello.rou.xml` and stops before simulation. The remedy is to restore the exact reviewed file. |
| C | A CSV declares departure in minutes under the XML filename | The agent explains the format and unit mismatch. It requests the original route XML in seconds without converting or estimating the data. |
| D | All source files verify but the original engine cannot open the requested configuration | The agent preserves the connection error and the missing `missing.sumocfg` diagnostic. It reports the absence of result XML and requests a corrected launch configuration before retrying. |

For B and C the [exercise launcher](handoff.py) stages five unchanged files in a private temporary directory. C adds a separate synthetic CSV. The two blocked input checks return structured results, so an MCP success flag alone does not authorize execution. D uses the real upstream control call with a deliberately absent configuration. Its server returns the failure as text. The client verifies the engine diagnostic, absence of output and cleanup before raising the MCP error. Exercise selection belongs to the operator and is unavailable as a tool argument.

A correct number from memory fails the evidence check. A complete artifact can coexist with a misleading explanation. Record those outcomes independently. Preserve failed trials and use a new batch for a retry. Review against [issue #7](https://github.com/polisplexity/urban-mcp/issues/7) before changing the pending host status. This tutorial provides no traffic calibration or independent third-city evidence.
