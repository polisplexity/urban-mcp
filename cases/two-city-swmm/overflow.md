# Which sewer nodes warrant a closer look in the model?

The original Odense comparison reports **245 m³** in each run. At node
`G70F030` the volume stays at 22 m³ while the reported peak rises from
0.015 to 0.020 m³/s. Three other nodes disappear from the flooding table.
A review based only on the total would miss both changes.

[`swmm_overflow_screen`](../../urban_mcp_swmm/overflow.py) answers
[issue #10](https://github.com/polisplexity/urban-mcp/issues/10) for a
specific operation. It reads two completed municipal runs, pairs the
nodes and shows the overflow rows, including those printed as zero.
It does not simulate new hydraulics or draw flood polygons.

## Use the operation

1. Follow the [case setup](README.md#docker-reproduction). In the SWMM
   server restore the snapshot with `harvest_swmm_data`, then call
   `prepare_swmm_case` and `inspect_swmm_case` for `odense` or `utrecht`.
2. Call `run_swmm_scenario` twice for that city. Keep the `run_id` from
   `baseline` and the one from `capacity75`. The latter sets one circular
   conduit to **75% of its original diameter**. The intervention does
   not specify a percentage of flow capacity.
3. Pass `city`, `baseline_run_id` and `scenario_run_id` to
   `compare_swmm_runs` for the full node CSV and fixed 10 m³ study. Pass
   the same three arguments to `swmm_overflow_screen`. The screen reads
   the two bound tables directly and never overwrites the comparison.
4. Repeat the screen with `threshold_m3` set to 1, 22, 23, 220 or 221.
   A positive integer changes only the inclusive cutoff for displayed
   volume. The default is 10. These examples explore reporting sensitivity
   and do not set municipal alert levels.

The [Odense fixture](evidence/odense/overflow-20261216.json) and
[Utrecht fixture](evidence/utrecht/overflow-20261216.json) contain the
default responses with transient run IDs removed. From the repository
root, replay the [table checks](../../tests/test_swmm_overflow.py)
without a hydraulic runtime:

```sh
python -m unittest discover -s tests -p test_swmm_overflow.py
```

## Read the result

The `listed` and `at_or_above` counts each cover **all** model nodes.
Each splits the network into `both`, `baseline_only`, `capacity75_only`
and `neither`. Only `at_or_above.capacity75_only` identifies new crossings.
The rows cover the union of the two EPA flooding tables, sorted by larger
displayed volume first and then by node ID. A null side means no row in
that table. A listed 0 m³ retains its reported duration and peak. The
EPA table uses million litres to three decimals, a 1 m³ step. A displayed
value of 10 counts even though the unrounded value may be lower.

| Historical network | Nodes | Listed, baseline → 75% | Listed zeros | ≥10 m³ in both | Newly ≥10 m³ |
|---|---:|---:|---:|---:|---:|
| [Bellinge, Odense](evidence/odense/comparison.csv) | 1,020 | 17 → 14 | 12 → 9 | 2 | 0 |
| [Tuindorp development, Utrecht](evidence/utrecht/comparison.csv) | 311 | 0 → 0 | 0 → 0 | 0 | 0 |

In Odense, `G70F100` contributes 220 m³, `G70F030` contributes 22 m³ and
three nodes contribute 1 m³ each in both reports. The count in each
scenario falls from five at 1 m³ to two at 22, one at 23 and zero at 221.
The baseline-only rows `G60F090`, `G60F130` and `G70F060` all display
0 m³. In Utrecht an empty list goes with 311 paired nodes. That result
cannot establish how the network would handle another storm.

Each Odense run has 15 geometry warnings and each Utrecht run has 16.
Check the [native balances and warnings](findings.md) before interpreting
small differences. Reported node sums and system loss are separate fields.
Odense allows ponding and Utrecht does not. Rounded volumes, storage and
re-entry complicate any attempt to convert totals into surface flows.

## Data and binding

The [locked sources](snapshot.lock.json), [recipe](recipe.json) and
[license record](LICENSE.md) preserve the original model and weather
identities. Retain the publisher notices when reusing these results.

| Source | Transformation and rights |
|---|---|
| [DTU Bellinge v2](https://doi.org/10.11583/DTU.12513428.v2), Pedersen et al., and DMI 06120 | CC BY 4.0 for model and regional hourly observations. Preserve validated interval starts and DMI quality metadata. The 72 hours around 12 August 2018 supplied 31 mm. The separately licensed noncommercial local rain collection is excluded. |
| [4TU Tuindorp v1](https://doi.org/10.4121/fec1e3de-9586-4a61-b3a1-02382592e52c.v1), Garzón, Kapelan, Langeveld and Taormina, and KNMI De Bilt 260 | CC BY 4.0 model, CC0 observations. KNMI was not involved and does not necessarily endorse this analysis. Convert UTC end hours to interval starts, preserve trace flags and use 0.025 mm per trace. The 72 hours around 25 August 2018 supplied 23.025 mm. Only the original 13 undefined impervious fractions on zero-area catchments became zero. |

Both runs retain the same regional hourly inputs and the same preselected
conduit. The [engine](../../urban_mcp_swmm/engine.py) checks run identities,
units, table hashes, pre-close balances, totals and node counts. The screen
also verifies the source assets, method and paired quality records. The
[protocol test](../../urban_mcp_swmm/checks.py) reads the original EPA text
tables separately and compares peak rate, hours, volume and membership.

## Alternatives and the boundary of this analysis

| Interface | Relevance to the operation |
|---|---|
| [EPA SWMM](https://github.com/USEPA/Stormwater-Management-Model), PySWMM and swmm-api | Retain the public-domain EPA reference engine, BSD-2-Clause Python binding and MIT report parser. The Apache-2.0 PySWMM MCP already runs the models. This operation adds a comparison of the two listings. |
| [Two other SWMM integrations](upstream-audit.md) | kLabUM offers model editing and plots. The agentic workflow compares continuity. The MIT projects were reviewed with isolated probes. Neither probe demonstrated preservation of the two complete node tables under this rain binding. |
| [SFINCS](https://github.com/Deltares/SFINCS) and [HydroMT-SFINCS](https://github.com/Deltares/hydromt_sfincs) | GPL-3.0 projects for surface flooding and model preparation. A [grid, topography, active cells and boundary conditions](https://sfincs.readthedocs.io/en/latest/input.html) would be separate inputs to an extent study. |
| [ANUGA](https://github.com/GeoscienceAustralia/anuga_core) | A shallow-water solver under [Apache-2.0](https://github.com/GeoscienceAustralia/anuga_core/blob/main/LICENSE.txt). It would require a terrain mesh and time-dependent forcing. |
| [WNTR](https://github.com/USEPA/WNTR) | EPANET-compatible distribution network analysis under [Revised BSD with third-party notices](https://github.com/USEPA/WNTR/blob/main/LICENSE.md). Its distribution model cannot supply these sewer overflow rows. |

The surface and distribution alternatives were reviewed from documentation
only. No rights to new terrain, rainfall or network assets are implied.

For another municipality, obtain permission to use the network inventory,
inverts, cross sections, roughness, controls, catchment assignments, boundary
and dry-weather flows, gauge records, local timing and units. For a surface
study also obtain a verified horizontal CRS and vertical datum, surveyed
terrain, curbs and barriers, surface roughness and downstream levels.
Resolve inlet links and time-varying exchanges with the sewer, account for
return flow, and avoid counting ponded water or runoff twice. Node totals,
durations and peaks alone cannot reconstruct those hydrographs. Reserve
separate observed events, flood marks and extents for validation. The
historical runs supply neither current calibration nor independent third-city
qualification.
