# Contributing

Contribute a source, reproducible municipal case, interface fix, independent reproduction or new operation. You do not need to install every engine. Use English for new documentation, code comments, tasks and reports; keep source place names and historical evidence verbatim.

1. Select a public issue or propose a specific original tool, operation and municipal question. Define the study boundary, denominator, decision and required inputs first.
2. Inspect the original source/API/MCP before implementing anything. Document existing functions, licensing, concrete gaps and why the chosen runtime fits the native tool.
3. Admit actual assets: publisher URL/query, rights/attribution, version/hash, coverage/date, units/CRS, quality and unresolved inputs. A discovery portal is not an input dataset.
4. Document every preparation/binding step. Preserve failed acquisition receipts, reject incomplete/invalid inputs and separate observations from scenario assumptions.
5. Build a pinned, bounded Docker recipe. Keep bulk caches/private inputs outside Git. Publish only permitted snapshots with their original data license and immutable hashes.
6. Run the municipal case directly through the native engine. Then compare real MCP calls, artifacts, parameters, errors and lifecycle with that baseline. Exercise every exposed tool and resource/prompt family. Synthetic regressions support specific contracts; they do not replace real-city evidence.
7. Run the same blind task in independent, initially empty host workspaces. Review tool traces, numerical artifacts and final claims separately from process exit codes. Do not expose credentials, private host configuration, memories or reasoning.
8. Update the [master test record](MASTER_TEST_RECORD.md), case guide, function matrix and machine-readable evidence. A result is admitted only for its declared operation, inputs, parameters and city scope.

## Independent third-city gate for the final product

Before promoting a transferable capability to a final release or final product repository, a person outside its original implementation/initial test team must harvest and reproduce a **third city** after the initial two, with native/MCP comparisons and separate Codex/Hermes observations. Submit a public evidence PR for maintainer review. Another agent/model launched by the original operator does not satisfy independence.

Follow the [qualification policy](docs/product-qualification.md) and complete the independent-reproduction issue template. Keep the [qualification register](registry/product-qualification.json) and master pending until the review is accepted. Case-scoped `ready_to_run` and integration into `main` remain separate from `product_qualified`. Name and review the final destination and exact source version in a subsequent promotion change.

## Required checks

```sh
python -m pip install -r requirements-dev.txt
python tools/validate.py
python -m unittest discover -s tests
```

For walking changes, follow [the two-city case](cases/two-city-walking/README.md) and run native/MCP Docker checks in both cities. For vegetation changes, follow [its two-city guide](cases/two-city-vegetation/README.md), including the categorical/integrity regressions, original GDAL regressions and full native/stdio suites in both cities. For service-inventory changes, follow [the Helsinki case](cases/helsinki-service-inventory/README.md), including its original-server regression suite. Live source calls belong in acquisition reviews, not routine CI; CI restores locked permitted snapshots without model credentials.

`planning/*.tsv` contains editable catalog decisions. Rebuild data registries/matrix with `python tools/build_data_registry.py` after changes. `tools/build_planning_catalog.py` imports reviewed research updates; do not mark readiness to make CI pass. Case admission derives from `case.json` and reviewed evidence, not a generic tool's reputation.

For SUMO changes, run [both historical-city suites](cases/two-city-sumo/README.md), all advertised MCP tools, resources, the prompt, synthetic contracts and isolated original-source probes. Preserve publisher demand, signal file order, vehicle attributes, seed, processing settings, model time and every censored or teleport-identified row. Review all comparison pages, actual host responses and complete artifact and JSON equality. Check the [departure windows](cases/two-city-sumo/departures.md) against individual scheduled trips. Review prose and recovered failures separately. Historical replay does not establish current calibration. A third city operated by an independent person is still required for final-product qualification.

For SWMM changes, follow [the Odense/Utrecht guide](cases/two-city-swmm/README.md):
15 synthetic regressions, 22 unchanged original MCP tests, seven explicitly
isolated alternative-method probes, and both native/stdio city suites across
all advertised tools, eight resource families and the prompt. Compare the
[overflow screen](cases/two-city-swmm/overflow.md) with the two EPA flooding
tables, including rows printed as zero and unlisted nodes. Preserve model physics,
hourly interval/timezone handling, source rights, full node/outfall denominators,
report rounding, warnings and balances captured before engine close. Use the
separate inspection input for live controls/hotstarts/cancellation. Review
complete actual host pages, native binary queries, structured claims, task
omissions and prose independently. Merging code does not rerun the agents or
replace their failed answers. [Issue #46](https://github.com/polisplexity/urban-mcp/issues/46)
requires a different person harvesting/reproducing a third city before
final-product qualification; current forecasts remain unadmitted.

## Review questions

- Do these data actually feed this operation, with explicit transformations and omissions?
- Is the new code limited to a justified gap, while reusing the native solver/API?
- Can an independent person reproduce the municipal result without the author's credentials?
- Do the native/protocol/host checks establish the stated claim, including errors and recovery?
- Are scope, licenses, source completeness and practical decision limits clear?

Recognize upstream authors and contributors. Do not copy unlicensed source or private product code into an open demo. OSM-derived data remains ODbL even though repository code is MIT. Preserve meaningful failures and explain corrections. Independent reproductions and careful data-quality findings are valuable contributions even when they reveal that a proposed use is not yet supported.
