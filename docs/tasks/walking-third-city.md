# Reproducing school-to-library access in a third municipality

[Issue #41](https://github.com/polisplexity/urban-mcp/issues/41) asks whether a person outside the original implementation and testing team can harvest another municipality, reproduce the complete walking case and explain how closing one link affects access. Start with the [independence and evidence requirements](../product-qualification.md). Record your role, relationships and any assistance in the [reproduction form](../../.github/ISSUE_TEMPLATE/independent-reproduction.yml).

## Check the software before collecting data

From a fresh public checkout on Linux or WSL, record the exact commit and runtime. With Docker and Compose available, run the same [transfer tests](../../urban_mcp_walking/test_transfer.py) as the [walking workflow](../../.github/workflows/walking.yml) before restoring any city snapshot.

```sh
git rev-parse HEAD
docker version
docker compose version
export URBAN_MCP_UID="$(id -u)" URBAN_MCP_GID="$(id -g)"
mkdir -p "$PWD/.urban-mcp"
URBAN_MCP_WALKING_WORKDIR="$(mktemp -d "$PWD/.urban-mcp/transfer.XXXXXXXX")"
export URBAN_MCP_WALKING_WORKDIR
docker compose --profile walking build walking
docker compose --profile walking run --rm --entrypoint python walking -m unittest urban_mcp_walking.test_transfer -v
```

The image build needs the pinned dependencies. The test container runs offline. Its invented grid exercises closure distances, disconnection, package version checks, tamper recovery, output restrictions and a fresh MCP session that reconstructs the native artifacts page by page. A pass establishes that the software can process that fixture. Save failures and the exact command if your platform behaves differently.

## Prepare the municipality

1. Choose a municipality outside Helsinki and Amsterdam. State the country and municipal ID, mapped school denominator, library eligibility rule, core and buffer, metric CRS, observation period and decision being explored. Describe gaps such as unknown opening or admission rules.
2. Preserve the exact acquisition queries, provider versions, timestamps, failures, byte counts, hashes, licences, attribution and permitted refresh or snapshot procedure. Document the conversion to a keyed walking network and service objects. For OSM-derived data retain [© OpenStreetMap contributors and ODbL-1.0 attribution](https://www.openstreetmap.org/copyright).
3. Follow the [five-file package contract](../../cases/two-city-walking/local-case.md) with a new key and `kind=municipal_candidate`. Verify identity, run preflight and inspect the actual blockers, exclusions and connector distances. Repair inputs at the source and version changes separately. Preserve the shared historical recipe and both snapshot identities.
4. Use the [offline study](../../cases/two-city-walking/local-study.md) for a trial with distinct baseline and closure IDs. Compare every school across the summary, CSV, keyed routes and report. A school already beyond the threshold can lose its route without reducing coverage. A finite crossing and a lost route are different outcomes.

## Check the scope before attempting qualification

| Interface | What can be checked today | What remains for the contributor |
| --- | --- | --- |
| `serve-local` | One read-only input check | Acquisition and analysis |
| `serve-study` | Four tools for preflight, accessibility, comparison and artifact reads | Acquisition, remaining historical operations, resources, prompt and host evidence |
| `serve` | [15 tools, three resource families and one prompt](../../cases/two-city-walking/functionality.md) for Helsinki and Amsterdam | A reviewed binding for the new municipality with its own harvest, identities and full coverage |

The [historical CLI](../../urban_mcp_walking/__main__.py) restricts city keys. The [current host reviewer](../../tools/review_walking_agents.py) evaluates the first two cities. Neither can certify a new city by changing its name. Contribute any missing binding, native comparison or reviewer support with explicit tests. If only the local study is available, submit the partial evidence and the exact unsupported operations. Keep qualification pending.

Run both [historical suites](../../cases/two-city-walking/README.md) in fresh workspaces. Test every tool, resource family, prompt and export for the new binding against independently computed native results. Include bad inputs and recovery. Join on origin IDs, compare the actual directed edge keys, test the threshold inclusively before rounding and check both directions and all parallel edges of the closure. Preserve rejected snaps, disconnections and unchanged objects. Zero crossings is a valid result.

## Run the blind review once the full binding is available

The [historical task](../../cases/two-city-walking/agent-task-issue-39.md) fixes a different origin ID for each initial city. Keep that version intact. For a new municipality, freeze a separate task before either host runs. Supply the new key, justified scenario parameters and a reproducible route-selection rule. One option is the following instruction.

> Use the baseline's suggested closure. Select the lexicographically first origin ID among baseline routes that use that physical link, considering both directions and every parallel key. Read its baseline destination. Request two original-graph paths with the pair declared in `closed_links`. For each returned path report its rank, closed-edge matches and avoidance flag. Report shared physical links and directed keyed edges when two paths exist. Compare with a separate accessibility run that actually removes the pair. If the pair or a suitable origin is missing, report the limitation and stop that diagnostic.

The [native verifier](../../urban_mcp_walking/checks.py) uses this selection rule outside its two pinned cases. It checks the selected destination against the baseline CSV. If no route uses the pair, or the selected row has no routed destination, the check stops. The [transfer fixture](../../urban_mcp_walking/test_transfer.py) exercises the rule without registering a city. The original two cases retain their published route subjects.

Retain the other diagnostic questions and structured fields from the historical task. Supply neither numerical answers nor the original cities' subject IDs. Give Codex and an isolated Hermes profile identical task bytes and separate empty mounts. Preserve the task hash, host versions, complete public traces, artifact and answer hashes, failures, recovery and any unsupported features. Review artifacts, structured claims and prose separately against the new city's native evidence.

Submit permitted evidence and exact reproduction commands in a PR, including the [master record](../../MASTER_TEST_RECORD.md), function coverage and [qualification register](../../registry/product-qualification.json). Keep private configuration, credentials and bulk workspaces outside Git. A maintainer other than the reproducer must review the evidence and independence declaration. Technical integration alone leaves product qualification pending.
