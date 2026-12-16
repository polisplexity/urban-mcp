# Independent third-city historical SUMO reproduction

The initial Bologna/Ingolstadt case is available on `main` after merged PR #43. Final-product
qualification requires a person outside its original implementation and
initial testing team. A different model/agent launched by that team does not
meet the [policy](../product-qualification.md). This is [issue #44](https://github.com/polisplexity/urban-mcp/issues/44).
Use the [independent reproduction form](../../.github/ISSUE_TEMPLATE/independent-reproduction.yml)
to record your role, relationships, assistance received and any undocumented steps.

Choose a distinct municipality with a permitted published model or authorized
local network, time-specific demand, vehicle types and required signal/stops.
Document missing independent field observations and retain `forecast_admitted=false`
unless a separately reviewed calibration/validation case establishes more.
The current case admits historical computational reproduction, not operational
traffic advice. A useful contribution can expose an unsupported assumption or
source model-quality failure instead of manufacturing a successful forecast.

## Check the proposed inputs before simulation

Use the [offline checker](../../tools/check_sumo_binding.py) with Python 3.11 or later.
It uses the standard library and reads only local files. After following the
[snapshot instructions](../../cases/two-city-sumo/README.md) for the two initial
cities, run these commands from the repository root.

```sh
python3 tools/check_sumo_binding.py --city bologna --inputs "$URBAN_MCP_SUMO_WORKDIR/inputs/bologna"
python3 tools/check_sumo_binding.py --city ingolstadt --inputs "$URBAN_MCP_SUMO_WORKDIR/inputs/ingolstadt"
python3 -m unittest discover -s tests -p test_sumo_binding.py
```

The last command runs entirely on [invented files](../../tests/test_sumo_binding.py).
It exercises an additional city key, missing or altered inputs, reordered files,
invalid time windows, ambiguous XML and recovery. It needs neither snapshot.

For your city, work outside the historical input trees. Keep a separate proposal
using the [recipe structure](../../cases/two-city-sumo/recipe.json) with one
entry under `cities` and a nonnegative integer experiment `seed`. Supply the
following fields for the selected entry.

| Fields | What to supply |
| --- | --- |
| `publisher_repository`, `publisher_commit`, `license`, `attribution`, `model_date` | Original source and version, rights, attribution and historical coverage. Include the licence text among the permitted assets. |
| `assets` | One object per local file with `file`, `url`, positive `bytes` and lowercase `sha256` of the original bytes. Include the publisher configuration. Preserve acquisition receipts and licence evidence separately. |
| `config`, `network`, `routes`, `additional` | Paths relative to the input directory. Retain the publisher's route and additional-file order. Supply lists for `routes` and `additional`. |
| `excluded_optional_files` | List only GUI settings or explicitly reviewed polygon overlays, relative to the configuration directory. Use an empty list when none are omitted. Verify manually that each omitted file is purely visual. |
| `begin`, `cohort_begin`, `cohort_end`, `depart_end`, `end`, `step_length` | Numeric seconds. Nest the evaluation window within the selected departures and the simulation horizon. Justify warm-up, step and clearance time. |
| `processing` | Original processing options and their exact string values, excluding the separately checked step length. Use an empty object if none are declared. |

Set `CITY` to the entry key, `PROPOSAL` to the path of your proposal JSON and
`INPUTS` to the directory containing that municipality's permitted files.

```sh
python3 tools/check_sumo_binding.py --recipe "$PROPOSAL" --city "$CITY" --inputs "$INPUTS"
```

Save the JSON receipt or the error before making changes. Exit 1 indicates a
blocked check. Restore missing files from the trusted source. Investigate
changed bytes and register a new version where justified. Keep the original
publisher files and failed receipts. Do not edit the source configuration to
force agreement.

The check accepts the two demonstrated XML layouts, UTF-8 metadata up to
1 MiB each, direct relative paths with forward slashes and explicit input
lists. Convert other layouts through a separately reviewed procedure. The
checker rejects links within the input tree, includes and ambiguous input
options. It compares the primary configuration with the declared files.
It does not parse route contents, inspect nested model references, determine
legal rights, verify source authenticity or run a simulation. The licence,
source and version fields are operator declarations. Review them against the
actual publication before sharing evidence.

## Check the case itself

The [historical checks](../../cases/two-city-sumo/evidence/source-binding-20261216.json)
illustrate two different cases. Bologna retains two route files and four
additional files. Its one-second step is an experiment setting. Ingolstadt
retains the mandatory WAUT signal program and the publisher's quarter-second
step. The 24-hour source window contains the shorter experiment. A missing
WAUT file cannot be classified as an optional map overlay.

A successful file check leaves the [runtime](../../urban_mcp_sumo/data.py)
restricted to the initial cities. Supply the new case's reviewed acquisition,
recipe, lock, preparation, native reference and run instructions before using
its key in the engine or hosts. Test the original two cities again. Inspect
vehicle types, explicit vehicle routes, network edge identities, stops,
detectors, loaded signal programs, coordinate units and departure selection
in the original simulator. Retain native model warnings and failed attempts.

Compare the same seed and scheduled vehicles across baseline and works.
Keep all scheduled corridor rows. Exclude pairs lacking two arrivals first,
then completed pairs with a teleport in either run. Check that the eligible
and excluded counts reconcile. Include insertion delay in scheduled-to-arrival
time and keep exactly 30 seconds outside the strict increase count. Retain
the full paired CSV. Publish the results only within the demonstrated model
scope. Use the [blind task](../../cases/two-city-sumo/agent-task.md) and
record any necessary changes to its assumptions before either host runs.

## Submit evidence for review

The public reproduction PR must include:

- Independent operator identity/relationship to the initial team and municipality/study area.
- Exact assets, rights, attribution, publisher revision/hash, source dates,
  coordinates/units, raw-versus-modeled demand and missing inputs.
- Reproducible live acquisition or permitted snapshot, native configuration,
  signal/additional-file order, departure/initialization/seed/processing choices.
- A municipal question and explicit corridor/cohort/counterfactual contract.
- Native XML/state/log oracles, all exposed MCP tools/resources/prompts,
  censored/teleport accounting and complete comparison CSVs.
- Separate fresh Codex and Hermes workspaces using the public task without
  expected answers; complete public payload/page/hash/JSON reviews and manual
  answer-hash-bound prose verdicts, including failures and recovery.
- Docker/client/start instructions and a master entry saying what passed,
  what failed, why the test matters, and exactly what remains unsupported.
- A request for public maintainer review of evidence and independent status.

Keep credentials, private configuration/databases, reasoning and bulk caches
out of Git. Use the [SUMO guide](../../cases/two-city-sumo/README.md),
[findings](../../cases/two-city-sumo/findings.md) and
[operation coverage](../../cases/two-city-sumo/functionality.md).
Keep `product_qualified=false`, the master and qualification register pending
until accepted review. A later promotion change must name the final repository
or release destination and exact admitted scope.
