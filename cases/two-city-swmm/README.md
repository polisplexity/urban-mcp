# Two-city historical drainage-capacity experiment

Municipal question: which model nodes reach at least **10 m³ of reported
overflow**, and which newly cross that threshold, when one original circular
conduit's effective diameter is reduced to 75% under observed regional rain?
The conduit is selected from original catchment areas, before examining results.
This is a reproducible computational experiment on historical neighborhood
models. It does not establish a current blockage or a calibrated flood forecast.

This development capability is available on `main` after
[PR #45](https://github.com/polisplexity/urban-mcp/pull/45), merge `27c38c7`.
Record your exact checkout with `git rev-parse HEAD`. The original full host
observations ran from `f87a41c7fd97c778345c78e88e60771eb37271bb`; integration
does not create new agent observations or change their verdicts. See the
[recipe](recipe.json), [source snapshot lock](snapshot.lock.json) and final
[blind agent task v3](agent-task-v3.md). Evidence and host verdicts are recorded
separately in the [master](../../MASTER_TEST_RECORD.md). Independent-person,
third-city acceptance remains required before final-product qualification.

## Real models and observations

| Municipality / bounded model | Network source | Rain source |
| --- | --- | --- |
| Odense, Denmark / Bellinge | [DTU model v2](https://doi.org/10.11583/DTU.12513428.v2), CC BY 4.0; original `BellingeSWMM_v021_nopervious.inp` | DMI climateData station 06120, hourly `acc_precip`, CC BY 4.0; validity and quality metadata retained |
| Utrecht, Netherlands / Tuindorp development division | [4TU v1](https://doi.org/10.4121/fec1e3de-9586-4a61-b3a1-02382592e52c.v1), CC BY 4.0; original development network | KNMI De Bilt station 260, hourly RH from the 2011–2020 archive, CC0 with source/no-endorsement notice |

The data prerelease [data-swmm-20261110](https://github.com/polisplexity/urban-mcp/releases/tag/data-swmm-20261110)
contains original model bytes, weather, publisher terms, attribution and
request/hash manifests. Tuindorp's 2.7 GB archive is accessed through
version-consistent HTTP ZIP ranges; only the selected network is extracted.
Learned GNN weights are not hydraulic models. Original Bellinge rain-gauge
collection data have a separate noncommercial license and are excluded.

Choose the largest **complete local-calendar wet day in August 2018**, using
the rainfall lower bound for KNMI traces; ties choose the earliest. Require
the preceding and following full day: 72 hourly intervals, 24 h warm-up and
24 h cooldown. DMI supplies interval start/end explicitly. KNMI HH is interval
end UTC, including HH=24; subtract one hour before conversion to the local
model clock. No DST transition occurs in these August windows. Trace `-1`
uses an explicitly declared midpoint of 0.025 mm and ±0.025 mm uncertainty
per trace interval. Missing, invalid and duplicate rain is rejected.

All original pipe/node geometry, controls, roughness, catchment parameters,
DWF and ponding settings are preserved except the declared scenario diameter.
Tuindorp has 13 `NaN` impervious percentages on **zero-area** subcatchments;
these become zero with every original row/ID retained and each edit recorded.
The unmodified publisher file remains in the snapshot. A non-finite parameter
on a positive-area catchment is refused. Original timeseries remain present;
the observed series is added and bound to each source gauge. Prepared INP files
normalize line endings to LF; original source bytes remain hash-preserved.
The time window,
hourly volume forcing and one-thread setting are explicit transformations.

## Read a paired result

Use [`swmm_overflow_screen`](overflow.md) to review every listed node,
including rounded zeros. Check the peak rates and durations at each node
and explore how a different reporting threshold affects the count.
The original comparison retains its 10 m³ threshold.

Before interpreting a change in overflow, [compare the two prepared inputs](../../docs/tasks/swmm-third-city.md#compare-the-original-gauge-assignments-and-the-hourly-rain-before-a-run)
with the source gauge assignments and the retained hourly rain. The
[two-city check](evidence/rain-binding-20261216.json) caught a swapped
pair of hourly depths even though the event total stayed the same.

Start with `quality.json` and `rainfall.csv` for the model, event, units,
transformations and source hashes. Use the two returned run IDs in baseline
and capacity75 order. Keep each run's `binding.json`, `summary.json`,
`nodes.csv` and `outfalls.csv` together. The comparison is stored with the
capacity75 run. Its rows preserve every source node ID.

Read `listed_flooding` and `flood_volume_m3` together. A listed zero records
overflow below the printed precision. An unlisted zero means that the node
has no row in the flooding table. The EPA table prints million litres to
three decimal places, equivalent to 1 m³ increments (±0.5 m³ per displayed
volume). A change from 9 to 10 m³ counts as a new crossing. A node at
10 m³ in both runs already met the threshold. Compare the sum of displayed
node volumes and the system loss separately because ponding, re-entry and
rounding can affect them differently.

The [comparison](../../urban_mcp_swmm/engine.py) checks run and scenario
identities, matching quality records, SI/CMS units, the threshold, both CSV
receipts, node IDs, counts and reported node totals before writing a pair.
Runoff and routing balances captured after simulation end and before close
must agree with the printed percentages within 0.00051 percentage points.
This tolerance accounts for displayed precision. It provides no criterion
for accepting the hydraulic model. If a check fails, retain the failed
material and reproduce the affected run in a fresh workspace.

## Docker reproduction

Use Linux Docker Engine/Compose or Docker Desktop with a Linux environment.
The pinned runtime targets linux/amd64. No model account or provider key is
needed for source, native, protocol or deterministic contract checks.

```sh
git clone --branch main https://github.com/polisplexity/urban-mcp.git
cd urban-mcp
git rev-parse HEAD
export URBAN_MCP_UID="$(id -u)" URBAN_MCP_GID="$(id -g)"
export URBAN_MCP_SWMM_WORKDIR="$PWD/.urban-mcp/my-swmm-reproduction"
mkdir -p "$URBAN_MCP_SWMM_WORKDIR"
docker compose --profile swmm build swmm
docker compose --profile swmm run --rm swmm-harvest harvest --city odense --mode snapshot
docker compose --profile swmm run --rm swmm-harvest harvest --city utrecht --mode snapshot
docker compose --profile swmm run --rm --entrypoint python swmm -m unittest urban_mcp_swmm.test_contracts -v
docker compose --profile swmm run --rm --entrypoint python -e PYSWMM_MCP_TEST_MODEL=/opt/fixture/model_full_features.inp swmm -m unittest discover -s /opt/pyswmm-mcp/tests -v
docker compose --profile swmm run --rm --entrypoint python swmm-harvest /opt/urban-mcp/tools/audit_swmm_upstream.py --output /data/evidence/upstream-audit.json
docker compose --profile swmm run --rm swmm test --city odense
docker compose --profile swmm run --rm swmm test --city utrecht
```

Each full city test runs baseline/scenario with the separately compiled
original EPA C CLI, then again through the original PySWMM MCP's isolated
workers over actual stdio. It compares every node/outfall row, native report
metrics and binary time-series/snapshot values. It exercises all 28 tools,
all eight resource families, the prompt, controls/hotstart, cancellation,
invalid inputs and recovery. Logs, original reports/binary outputs and
versioned receipts remain in the data mount. `evidence/<city>/latest.json`
points to the latest test without erasing failed attempts. Odense can take
several minutes; each native batch has a 300 s budget and MCP calls 360 s.

The [overflow replay](evidence/overflow-replay-20261216.json) exercised
28 tools with 195 checks in Odense and 179 in Utrecht. CI compares the
default response with the published rows after removing the two run IDs.
The [earlier December replay](evidence/local-replay-20261216.json) covers 15
synthetic regressions, 22 unchanged original tests, seven isolated original
methods and 181/165 city checks for Odense/Utrecht. The [November integration
record](../../docs/integration/2026-11-11-swmm-main.json) preserves the earlier
176/160 checks and source hashes. The [code audit](upstream-audit.md) describes
the limits of the isolated probes. Full alternative servers were outside
their scope.

For individual native runs use new immutable run IDs:

```sh
docker compose --profile swmm run --rm swmm prepare --city odense
docker compose --profile swmm run --rm swmm run --city odense --run-id my-baseline --scenario baseline
docker compose --profile swmm run --rm swmm run --city odense --run-id my-capacity75 --scenario capacity75
```

Native services have no network. Harvest/MCP have a bridge for public source
requests and publish no ports. Containers use a read-only root, non-root UID,
2 CPU/3 GiB RAM limits, an init process and ephemeral `/tmp`/`/.config` caches.
EPA CLI uses its own library RPATH; it must not replace the PySWMM wheel's
different toolkit library via global `LD_LIBRARY_PATH`.

The original [PySWMM MCP](https://github.com/foundanotusedname/pyswmm-mcp)
is pinned at `a4db37b45d3b30dcfbd80fc0162a8238e727a80f`, Apache-2.0.
We reuse its 18 function families and seven resource families using the
**official Python MCP SDK 2.3.0 `MCPServer`**. Two metadata responses replace
unbounded ID arrays with counts/samples; full IDs remain queryable. Nine
additions provide sources, binding, comparison and paging. A reviewed Linux
process-pidfd watcher supplements the original Windows watchdog. Native balance
metadata are captured after end/before close, and the internal state getter
uses its existing teardown lock. All changes are marked; the pristine
checkout remains `/opt/pyswmm-mcp`, the marked runtime copy is separate.
The original EPA solver source is compiled without mathematical changes.
Runtime pins are in [the lock](../../adapters/swmm/runtime.lock.txt) and
[Dockerfile](../../adapters/swmm/Dockerfile). This is not a new SWMM solver,
an LLM framework requirement or a promise to expose every SWMM GUI feature.

## Reharvest from publishers

Use a **fresh** mount, then run the same preparation and validation:

```sh
export URBAN_MCP_SWMM_WORKDIR="$PWD/.urban-mcp/my-swmm-live-harvest"
mkdir -p "$URBAN_MCP_SWMM_WORKDIR"
docker compose --profile swmm run --rm swmm-harvest harvest --city odense --mode live
docker compose --profile swmm run --rm swmm-harvest harvest --city utrecht --mode live
docker compose --profile swmm run --rm swmm prepare --city odense
docker compose --profile swmm run --rm swmm prepare --city utrecht
```

Acquisition verifies original member hashes, archive/range consistency and
weather content. Raw DMI responses retain retrieval/envelope timestamps;
the separately recorded observation-content fingerprint excludes only the
changing envelope and sorts records by ID. Updated quality-controlled records
therefore fail the pinned experiment rather than silently rewriting it.
Use a reviewed new recipe/snapshot for new observations. Failed acquisitions
remain available for investigation. Packaging: [package_swmm_data.py](../../tools/package_swmm_data.py).

## Connect Codex, Hermes or another MCP host

```sh
python tools/client_config.py --capability swmm --format mcp-json --data-dir .urban-mcp/my-swmm-client
python tools/client_config.py --capability swmm --format codex --data-dir .urban-mcp/my-swmm-codex
python tools/client_config.py --capability swmm --format hermes --data-dir .urban-mcp/my-swmm-hermes
```

On Windows add `--wsl-distro Ubuntu-22.04` when that is the installed Docker
environment. Inspect configuration and register it in your own host. Hermes
0.18.2 requires GNU `env -C` for its stdio working directory; generated Linux
configuration includes it. The tool timeout is 420 s. Use existing host
authentication, an isolated Hermes profile and initially empty mounts for
each host/city. No credentials or messaging connectors belong in evidence.

```sh
python tools/run_agent_check.py codex --capability swmm --city odense --label swmm-odense-review-1
python tools/client_config.py --capability swmm --format hermes --data-dir .urban-mcp/hermes-swmm-odense-review-1
# Add that generated MCP entry to your isolated, privately authenticated profile.
python tools/run_agent_check.py hermes --capability swmm --city odense --label swmm-odense-review-1 --hermes-home /your/isolated/profile --hermes-executable /your/hermes
# Repeat with utrecht, a distinct label/profile and a fresh mount.
```

The runner writes private process/events/answer files under
`.urban-mcp/agent-evidence/<host>-<label>`. Codex receives an isolated case
configuration using `.urban-mcp/codex-<label>` automatically. Hermes uses the
configuration already in its profile: the runner does not change its MCP data
mount. For the example above it must point to
`.urban-mcp/hermes-swmm-odense-review-1`, not the earlier manual-client example.
Do not reuse a label, data mount or production profile. These commands use the
installed host and its existing authentication; no provider is required inside
the MCP server.

Use only the [public blind task v3](agent-task-v3.md). Read complete source/comparison
CSV pages; each page is ≤12,000 characters and identifies original byte hashes.
The schema/status advertise binary output fields: live `flooding` is binary
`flooding_loss`. Copy returned resource URIs exactly. Query run/output metadata
before opening live sessions: each open session holds one of two worker slots.
Read a session's returned status URI before closing it. Expected domain errors
return an actionable SDK ToolError message.
Review successful operations, exact numeric claims and prose separately.
An exit code, a corrected answer or a different model operated by the original
team does not supply independent third-person qualification. The failed initial
batches [v1](evidence/initial-observations) and [v2](evidence/initial-observations-v2)
remain unchanged. [Issue #46](https://github.com/polisplexity/urban-mcp/issues/46)
tracks the independent person's third-city contribution.

The observed full Hermes runs omit live subcatchment `runoff` and fail prose
review despite correct numeric artifacts. The separate
[live-observation task](agent-live-observation-task.md) and
[two-city supplement](evidence/live-observations.json) demonstrate live rainfall
and runoff against direct original PySWMM. They do not replace the original
full-task verdicts. Reproduce supplements in fresh profiles/mounts using
`tools/run_agent_check.py` with `--task cases/two-city-swmm/agent-live-observation-task.md`,
then review with `tools/check_swmm_live_observations.py --help`.

### Export and review a new host observation

Keep raw logs and profiles private. The exporter retains only this case's
observed MCP payloads. Pass the task explicitly: its historical default is v1,
while the full current task is v3. For the example labels above:

```sh
python tools/export_swmm_trace.py codex --city odense --events .urban-mcp/agent-evidence/codex-swmm-odense-review-1/events.log --output .urban-mcp/agent-evidence/codex-swmm-odense-review-1/trace.json --task cases/two-city-swmm/agent-task-v3.md
python tools/export_swmm_trace.py hermes --city odense --state-db /your/isolated/profile/state.db --output .urban-mcp/agent-evidence/hermes-swmm-odense-review-1/trace.json --answer-output .urban-mcp/agent-evidence/hermes-swmm-odense-review-1/answer.md --task cases/two-city-swmm/agent-task-v3.md
```

First finish the deterministic city test in the separate reproduction mount.
Read `evidence/odense/latest.json`, then its named receipt: the
`native.baseline.run_id` identifies the independent EPA output. Use that actual
ID below; it is not an MCP run ID. For example, from a Linux shell:

```sh
export URBAN_MCP_SWMM_WORKDIR="$PWD/.urban-mcp/my-swmm-reproduction"
swmm_native_run_id="$(python - <<'PY'
import json, os
from pathlib import Path, PurePosixPath
root = Path(os.environ['URBAN_MCP_SWMM_WORKDIR'])
latest = json.loads((root / 'evidence/odense/latest.json').read_text())
receipt = json.loads((root / PurePosixPath(latest['path']).relative_to('/data')).read_text())
assert latest['passed'] and receipt['passed']
print(receipt['native']['baseline']['run_id'])
PY
)"
docker compose --profile swmm run --rm -v "$PWD/tools:/review-tools:ro" -v "$PWD/.urban-mcp/agent-evidence:/observations" --entrypoint python swmm /review-tools/check_swmm_output_queries.py --trace /observations/codex-swmm-odense-review-1/trace.json --native-output "/data/native/odense/$swmm_native_run_id/model.out" --output /observations/codex-swmm-odense-review-1/query-oracle.json
python tools/review_swmm_agents.py --host codex --city odense --workspace .urban-mcp/codex-swmm-odense-review-1 --observations .urban-mcp/agent-evidence/codex-swmm-odense-review-1 --output .urban-mcp/agent-evidence/codex-swmm-odense-review-1/review.json
```

Repeat the query oracle and review for Hermes using its own trace, workspace
and observation directory; repeat the entire sequence with Utrecht's receipt
and labels. Review `fine_grained_task_coverage`, recovered errors and prose
separately even when numeric checks pass. Bind a manual factual/length verdict
to the unedited answer's SHA-256. Publish only reviewed compact exports, source/
task/process receipts and findings; the complete private profile/database,
raw host logs and bulk native binary outputs stay outside Git. A different
checkout or edited answer is not a new observed agent test.

For additional live-acquisition evidence through actual MCP, use another fresh
mount and the public checker (no LLM account required):

```sh
export URBAN_MCP_SWMM_WORKDIR="$PWD/.urban-mcp/my-swmm-live-mcp"
mkdir -p "$URBAN_MCP_SWMM_WORKDIR"
docker compose --profile swmm run --rm -v "$PWD/tools/check_swmm_live.py:/live.py:ro" --entrypoint python swmm-harvest /live.py
```

The [live receipt](evidence/live-mcp.json) is acquisition/preparation evidence,
not an additional simulation or agent observation. Frozen and reharvested
prepared model bytes agree; original request/envelope timestamps remain distinct.
See [operation coverage](functionality.md), [code audit](upstream-audit.md),
[rights](LICENSE.md) and [development failures](evidence/development-failures.json).

## What another municipality must supply

An openly licensed, coherent hydraulic drainage model is essential: original
asset IDs, node inverts, pipe sections/roughness, catchment drainage assignment,
controls, boundary/DWF/inflow assumptions, source units and time conventions.
Open streets or a global DEM do not supply those measurements. Add permitted
rainfall with stated spatial/temporal resolution and full interval coverage,
then document all conversions and independent validation needs. Preserve
native warnings and original publisher provenance. A zero-change or no-flood
result is valid evidence; do not increase rainfall or change assets merely
to make a demonstration more dramatic.

Overflow statistics are not a 2D flood extent, property damage, population
exposure, observed blockage or safety decision. Both models remain historical;
their original calibration is not inherited. Final-product admission requires
an independent person reproducing a third city and an accepted public review.
