The SWMM development workflow uses Bellinge (Odense) and Tuindorp (Utrecht) as two original-team cities. Final-product qualification requires a **different person outside the original implementation/test team** reproducing a third, distinct municipality. Another Codex/Hermes instance operated by the original team is insufficient.

The development implementation is on `main` after [PR #45](https://github.com/polisplexity/urban-mcp/pull/45), merge `27c38c7`. Clone `main` and record the exact commit. Follow `cases/two-city-swmm/README.md` and `docs/product-qualification.md`; merging experimental code is not product qualification. The original host observations remain bound to their original source/task hashes and retain their negative task/prose verdicts.

- [ ] State public operator identity, role and independence from the initial implementation/test team.
- [ ] Choose another actual municipality/neighborhood with an openly licensed, coherent hydraulic model and permitted observed rainfall. Record asset IDs, units, coordinates/time conventions, coverage, calibration history and unresolved boundary/DWF/condition assumptions. OSM streets, invented pipes, learned GNN weights and synthetic rainfall are not replacements for original municipal assets.
- [ ] Harvest original bytes with requests, time, rights, attribution, archive/member sizes and hashes; publish a permitted immutable snapshot and refresh route. Do not relabel noncommercial or private utilities data as unrestricted.
- [ ] Add an English city recipe and explicit transformation ledger. Preserve original model parameters except the declared, justified experiment. Missing rain is not zero; trace handling and regional/coarse forcing must be explicit. Do not tune target/rainfall to force a positive result.
- [ ] Reproduce the original EPA native oracle, original PySWMM MCP and full protocol suite. Test all advertised tools, resource/prompt families, full node/outfall/comparison rows, invalid inputs/recovery, asynchronous cancellation, controls and hotstarts. Preserve model warnings, mass balances and interval/unit conversion checks.
- [ ] Test fresh independent Codex and Hermes workspaces with the same versioned blind task and the operator's own host authentication. Preserve failed attempts. Compare complete actual pages, native binary queries/artifacts, structured claims and prose separately; never replace a failed observed answer with edited prose.
- [ ] Submit a public reproduction PR with exact source/image/task/host versions, source/evidence hashes, permitted compact traces, findings and all author assistance/undocumented prerequisites. Keep private reasoning, credentials, full host profiles and messaging connectors out of Git.
- [ ] Obtain an accepted maintainer review of the evidence and independence declaration. Only then may a separate change name the final repository/release destination and set product qualification.

Until accepted, `product_qualified=false`, `calibration_revalidated=false` and `forecast_admitted=false`. Successful computational reproduction alone does not establish current field calibration, 2D inundation, damage, exposure, safety or flood forecasting. No particular overflow count or positive scenario change is required.

This task does not close or replace walking issue #41 or SUMO issue #44.

## Compare the original gauge assignments and the hourly rain before a run

A pair of models can agree with each other while both send a catchment to
the wrong gauge. Two rain series can have the same total and different peak
hours. The [offline check](../../tools/check_swmm_rain.py) compares each
prepared input with the original model and a separately retained event.
Use it for the existing **72-hour, single regional series** method only.

After the [Docker reproduction](../../cases/two-city-swmm/README.md#docker-reproduction),
run this from the repository root with Python 3.11+ and an IANA time zone
database. Keep the same `URBAN_MCP_SWMM_WORKDIR` used for preparation.

```sh
for city in odense utrecht; do
  python3 tools/check_swmm_rain.py \
    --source "$URBAN_MCP_SWMM_WORKDIR/sources/$city/model.inp" \
    --reference "cases/two-city-swmm/evidence/$city" \
    --models "$URBAN_MCP_SWMM_WORKDIR/models/$city" || exit 1
done
```

For a proposed municipality, supply the three paths explicitly. This check
does not register a new city in the server. Keep the files outside Git until
their rights and contents have been reviewed.

1. Supply the original model bytes as `--source`. Preserve the archive,
   member and SHA-256 in the acquisition record. The check reads the model
   without opening any referenced time series file.
2. Prepare `--reference` from the archived observations **before** inspecting
   scenario results. Keep a separate record of station ID, location, source
   units, flags, time basis, conversions and event selection. Compare all
   intervals with the original data. For example, KNMI hour 24 on 23 August
   2018 ends at midnight UTC. The interval starts at 23:00 UTC, or 01:00 on
   24 August in Utrecht. A trace has a different meaning from a missing hour.
3. Place [rainfall.csv](../../cases/two-city-swmm/evidence/utrecht/rainfall.csv)
   and [quality.json](../../cases/two-city-swmm/evidence/utrecht/quality.json)
   in that reference directory using the field conventions below. Use the
   new city's actual values. Retain these files separately from the two
   inputs under review.
4. Point `--models` at the directory containing `baseline.inp` and
   `capacity75.inp`. Keep the short inspection model separate. Archive
   the JSON result and exact checker revision. Exit 1 means a mismatch,
   unavailable input or unsupported layout. Preserve the failed attempt
   and review the source and transformation ledger before retrying.

| Input | Required for this check |
| --- | --- |
| Reference CSV | Header `interval_start_local,rainfall_mm,trace_midpoint_used`. Exactly 72 ordered local interval starts, ISO seconds without offsets, from midnight. Nonnegative decimal millimetres with up to six fractional places. Lowercase `true` or `false` on every row. |
| Reference JSON | `source_binding.original_model_sha256`, `flow_units` set to `CMS`, and original `counts.raingages` and `counts.subcatchments`. Under `event`, supply `timezone`, `start_local`, exclusive `end_local`, `hourly_intervals`, `forcing_total_mm`, `trace_intervals`, `trace_midpoint_mm` and `trace_total_uncertainty_mm`. |
| Prepared INPs | Same metric clock and report window, original gauge IDs and subcatchment assignments. Each gauge uses `VOLUME 1:00 1.0 TIMESERIES OBS_RAIN`. Every explicit `MM/DD/YYYY HH:MM` start and depth must match. |

If the reference includes `wet_day`, supply the middle calendar date,
`event_day_mm` and `selection_day_lower_bound_mm`. Traces contribute zero
to the selection lower bound. The check does not select the day from the
full station record. Use a null midpoint and zero count and uncertainty
when the publisher has no trace convention and there are no traces.
The trace rule assumes a declared interval from zero to twice the midpoint,
with total uncertainty equal to the midpoint times the number of traces.
The [recipe](../../cases/two-city-swmm/recipe.json) records the KNMI rule.
Do not transfer that assumption to another publisher without evidence.
A clock change, multiple spatial series, rainfall adjustments, reuse of
interface files or a different trace convention need a separately reviewed
method. Never make a source fit by filling gaps or changing its units silently.

A match establishes agreement with the supplied reference. It cannot
authenticate the reference, establish station representativeness, verify the
rest of the hydraulics or replace the EPA, MCP, host and operator reviews.
See the [two-city results and six rejected changes](../../cases/two-city-swmm/evidence/rain-binding-20261216.json).
