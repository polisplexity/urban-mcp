# Master test record

This is the project entry point for evidence: what we tested, why it matters to a municipality, and how far the evidence supports a claim. A catalog entry, a successful container startup and a tool listing do not establish a working capability.

## 20 December 2026 — León transfer and Celaya station-area access

The [municipal mobility case](cases/leon-celaya-mobility/README.md) documents the RI-01 to L-01 transfer at Terminal San Jerónimo and reproduces two shortest walks each with and without a modeled street closure in Celaya. In León, the published routes share the terminal, while platform assignments, walking distance, wait and step-free continuity require observation. In Celaya, removing one graph edge adds 195.67 m from the bus terminal and 309.19 m from Madero. The walks end at a provisional intersection. They were reproduced against the comparator's archived OpenStreetMap graph. The public asset supports an independent geometry and time check. The case records source versions, rights, procedures and field limits. Repository validation and all 743 unit tests passed on Windows with pinned geographic dependencies. The installed walking adapter retains its existing city coverage.

## 18 December 2026 — Urban MCP #121 release candidate audit

Candidate wheel `urban_mcp-1.0.0rc1-py3-none-any.whl` (SHA-256
`128e3ac476048cb8fedcc66684d1165b30e73d57ad9880528b3b8d8c3af752d1`, engineering
build #120) and gateway source `tools/unified_mcp.py` (SHA-256
`b4bcfef1fd177544200838fb536dbeea5480f7bc238e85a91a34d9b1e75b8d63`) were
audited against [docs/release-matrix.json](docs/release-matrix.json).  Evidence is in [docs/release-capability-matrix.md](docs/release-capability-matrix.md).

This record covers 44 tool and profile pairs across 27 distinct installed names per operating system, with 162 successful tool calls plus associated resource and prompt operations, 49 rejections, and 16 recoveries distributed across five profiles on Windows AMD64 Python 3.11.9 and Linux x86_64 Python 3.12.14. The gateway layer exercised 165 names in 183 calls, 11 prompts, 7 fixed resources, 44 templates, and 10 deliberate rejections. Remote deployment, agent behavior covered in #113, independent qualification addressed in #122, and the release decision reserved for #123 are all out of scope. On Linux, a minimal GeoTIFF profile failed until `libexpat1` became available, and missing project snapshots blocked the local gateway until they were restored. All raw evidence remains private.

## 18 December 2026 — Urban MCP #120 engineering prerelease rehearsal

**Purpose** Municipal continuity verification, baseline 0.9.0.dev5 to
candidate 1.0.0rc1 and rollback to 0.9.0.dev5.

**Platforms tested**

- Windows, Python 3.11.9, wheels built on this platform.
- Isolated offline Linux x86_64, Python 3.12.14, same Windows-built wheel
  files used unchanged.

**Procedure** Two synthetic projects are created once under the
baseline installation. Each stage runs the full contract check against both
projects, selecting each project and computing 8 kW and 6.5 kWh loads. Storage
snapshots are taken before and after each contract check. Returned metadata
lists are compared across all three stages. The post-rollback snapshot is
compared against the post-baseline snapshot.

**Correction in this release** Review of the previous rehearsal identified
that the post-rollback storage snapshot was not compared against the
post-baseline snapshot. This check has been added to `run_rehearsal`.

**Reference files** See [docs/candidate.md](docs/candidate.md) and
[docs/candidate.sha256](docs/candidate.sha256) for build instructions and recorded digests.

**Limits** Results cover only the configurations listed above. No macOS
testing was performed. Reproducible builds are not claimed across different
builder environments. This record covers the engineering prerelease rehearsal
only. No stable release, publication, or independent qualification has
occurred.

## Urban MCP #119 — Staging rehearsal

**Date** 18 December 2026

**Platform** Windows, Python 3.11.9, OpenSSL 3.5.9

**Wheel** urban-mcp 0.9.0.dev5

The initial run failed with 401 on the baseline GET because
`_base_headers` was not called for that request.

    [ok] baseline /readyz 200 ready=true qualified=false
    [ok] unauthenticated /readyz => 401
    [ok] resources/read hash verified energy_kwh=5 coincident_peak_kw=3
    [ok] exclusive export verified from disk
    [ok] reader gets error envelope not contents
    [ok] reader with analyst session => 404
    [ok] old candidate token rejected 401 on fresh Starter
    [ok] tools/list create_project absent in Starter
    [PASS] staging rehearsal complete

The rehearsal exercises HTTPS MCP create, select, calculate, and
export for a 3 kW and 5 kWh configuration read via resources/read.
An exclusive temporary analyst file is re-read to confirm isolation.
The reader is denied a resource it does not own and a foreign session.
Sessions are deleted.

Reproduce with

    python -I -B tools/check_staging.py

See [docs/staging.md](docs/staging.md) for full steps.

No external validation has been performed.
Results are confined to the single machine described above.

## Local health and project recovery — 18 December 2026 — urban-mcp 0.9.0.dev5

**Purpose** Municipal energy calculations served over authenticated local HTTP (Urban MCP).

**Environment** Windows, Python 3.11.9, Node 24.13.0.

**Earlier failures**

- The loopback HTTP listener failed all probe requests because `read_request` returned three values while callers unpacked two.
- An earlier revision of the restore check — `RuntimeWarning: coroutine was never awaited`

**Corrected evidence**

- `python tools/validate.py`
- `python -m unittest discover -s tests`
- `node --test tests/inventory_client.test.mjs`
- `python -I -B tools/check_launcher.py WHEEL --geo-wheels GEO_WHEELS`
- `python -I -B tools/check_mcp_clients.py WHEEL NEW_OUTPUT`

The launcher check covers installed local synthetic projects, recovery steps and HTTP listener checks. The client check covers the stdio starter and restart behaviour.

**Limits** No external validation service was contacted. No public deployment was made. No scientific qualification is claimed. The `qualified` field remains `false` throughout.

## Load Job Tools — 18 December 2026 — urban-mcp 0.9.0.dev4

**Municipal use** Disposable synthetic load data under `--scratch-projects`.
Not qualified for production deployment or independent regulatory submission.

**Evidence**

Authenticated local HTTP integration test with two users (Alice and Bob).
Both users submitted 672-offset jobs observed running concurrently, then
cancelled. A 1 ms deadline timed out as expected. Resubmission returned
the existing job ID. Cross-user access was denied for status, result and
cancel. Thirty manager unit tests cover injected worker failure followed by
a successful subsequent job, and manager restart losing prior job IDs with no
durable recovery. Site validation rejects strings outside `[a-z][a-z0-9_]{0,23}`.

Profile — `start_utc` 2026-01-01T00:00:00Z, `interval_minutes` 60, `unit` W,
`series` with site a carrying [1000, 2000] and site b carrying [0, 2000].
Sweep target site b.

Expected result — `baseline_coincident_peak_kw` 4,
`best_coincident_peak_kw` 3, `best_shift` 1 interval,
`best_shift_energy_kwh` 5.

**Corrections in this version**

- Missing deadline
- Immediate cancellation failure

**Limitations**

No SUMO or SWMM execution through these tools. Cooperative deadline only —
no hard preemption. Session close cancels running work and discards results.
New session starts empty with no resume. Native engine limits unchanged.
No calibration, forecast or operating advice.

## Test Record 18 December 2026 — urban-mcp 0.9.0.dev3

This record covers scratch-project session isolation for municipal energy planning workflows on an authenticated local HTTP server with `--scratch-projects` enabled, installed from the wheel on Windows Python 3.11.9.

Two concurrent synthetic users each called `create_project`, `select_project`, and `run_load_calculation` supplying a `project_id` and a load profile, then confirmed the returned receipt contained a `run_id`, a URI, and a `receipt_hash`. Both users retrieved their results by calling `get_run_artifact` with `project_id` and `run_id` and by calling `resources/read` on the receipt URI, observing 5 kWh and 3 kW in both paths, then verified the SHA-256 digest of the exact UTF-8 resource text against the `receipt_hash`. Repeated calls produced distinct random run IDs each time. Each user listed only their own projects. Attempts to select a foreign project, read a foreign artifact, supply mixed session and project IDs, and delete a foreign artifact were all denied. A cancellation notification and a DELETE carrying another session ID were denied. Closing one session left the other session fully operational with results unchanged. Requests carrying insufficient permissions were rejected. Cleanup of the per-session temporary directory was confirmed at normal close.

Limits include no real municipal data, no energy forecast, no test of stopping an active simulation, and no production deployment or independent qualification. An earlier development test incorrectly looked for metrics on the receipt object and now correctly reads the artifact before checking values.

## HTTP bearer grants and scoped calls · 18 December 2026

A municipal integrator can [test separate permissions](launcher/README.md#start-an-authenticated-client-test) for discovery, temporary project reads, project creation and load calculations. Launcher 0.9.0.dev2 now requires an explicit trusted issuer snapshot for loopback HTTP. This supersedes the unauthenticated development startup described in the earlier entry. Stdio remains unchanged.

The [offline wheel check](tools/check_launcher.py) ran on Windows with Python 3.11.9 and wheel SHA-256 `47d389551fb1b0808ebe1252e4a2af6d759bf80fdcc65950bca2c9bc9c3ec8f5`. Missing, expired and wrong-audience credentials received HTTP 401. A reader could list projects. Its rejected creation left the list empty. An editor created, selected and reopened synthetic project metadata. Neither grant could run a calculation. A separate calculation grant obtained the same 3 kW peak and 5 kWh as stdio. DELETE removed the temporary directories. The check searched response headers, bodies and captured launcher output for the disposable bearer values. A separate run using the installed LocalIssuer also returned the bundled 6.5 kWh, denied a project read and closed the session.

The [socket tests](tests/test_streamable_http.py) checked missing configuration, malformed records, wrong issuer, inactive grants, expiry during a session, the scope matrix and denied calls before dispatch. A different grant could neither cancel a pending request nor delete the session. During implementation review, temporary storage cleanup moved to gateway shutdown because project selection itself closes project workers.

Repository validation, 466 Python tests, five Node tests, the installed geo workflow, 15-slab BIM check and two independent stdio clients with both GDAL modules passed. This is an offline issuer fixture with opaque grants on one isolated computer. No TLS, external login, remote deployment, live revocation or persistent multi-user project isolation was tested. The two-host agent trial remains pending.

## Loopback Streamable HTTP · 18 December 2026

A municipality can [test a client on one isolated computer](launcher/README.md#try-streamable-http-on-one-computer) with the offline starter. The optional HTTP command uses a new starter gateway per session. It rejects project roots, runtimes, module selection and engine flags. This development endpoint has no authentication or remote deployment. Project data and the historical engines remain outside HTTP.

The [installed-wheel check](tools/check_launcher.py) ran on Windows with Python 3.11.9 and launcher 0.9.0.dev1 (wheel SHA-256 `52ffab13896de755dbc91a6a747e5798915f57cf93a557ff316977c2b921921b`). It started a literal loopback listener on an ephemeral port and compared complete HTTP and stdio responses for four discovery requests, a catalog search, an invalid profile and a corrected load calculation. The two synthetic hourly series yielded a 3 kW coincident peak and 5 kWh. DELETE closed the session and the next call with that ID received HTTP 404.

[Socket tests](tests/test_streamable_http.py) exercised initialization order, unsupported methods, invalid origins and Host headers, session limits, idle expiry and invalid request framing. In an instrumented router, simultaneous requests with the same ID in two sessions remained independent. Explicit cancellation stopped one pending call, while the other finished once. Dropping a socket did not replay the call. Session deletion and listener shutdown drained outstanding test calls. Shutdown now stops accepting connections and drains pending calls before waiting for sockets to close. This does not establish interruption of synchronous calculations or native engines.

Repository validation, 459 Python tests, five Node tests, the installed geo workflow, the live 15-slab BIM check and both stdio clients with the local GDAL modules passed. The HTTP evidence covers fixed-length requests and single JSON replies with a scripted client. The separate two-host agent trial remains pending.

## From user layers to a GIS export · 18 December 2026

A municipality can request [project_gis_export](launcher/README.md#guide-an-ai-from-project-layers-to-gis-files) in English or Spanish. The prompt checks project selection, boundary revision and available inputs before giving guidance. Two JSON resources provide qualified examples. The prompt can guide a whole-layer export or a district service inventory with separate tabular and geometry files. It never supplies a substitute layer.

The Windows offline [installed-wheel check](tools/check_launcher.py) used Python 3.11.9, launcher 0.8.0.dev3 (SHA-256 `e5811d27fdbbedc55a028d0fa1942470065b117c6fae76403b2f3e7ca10d5b2b`) and the pinned geo dependencies. It retrieved both resources and exercised prompt recovery from an unconfirmed area and missing layers over stdio. The first test helper conflicted with the tool parameters `name` and `operation`. Making its dispatch argument positional-only resolved both collisions.

The check imported six synthetic service rows and two EPSG:4326 districts and verified both preflights before writing. District 01 had two school registrations, one with unknown access, and a rate of five per 10,000. District 02 had one registration and a null rate for missing population. Two duplicate rows and one other category were excluded. Complete structured results agreed with the reopened count and audit CSVs, the two GeoJSON features and both manifests. Source, study and output digests matched. Each vector page held one district.

Repository validation, 452 Python tests, five Node tests, the live 15-slab BIM check and the Python and Node stdio compatibility suite with both GDAL modules passed. The bilingual project workflow ran through the Python client. [Gateway tests](tests/test_project_workflow.py) exercise selection mismatch, stale revisions, denied operations, malformed requests and missing geo dependencies. The examples and prompt do not prove behavior by an AI host, authorize redistribution or establish actual access to services. Geometry and counts remain separate exports. A human must confirm the intended area and data rights.

## Two independent stdio clients · 18 December 2026

A municipal integrator can [repeat the connection check](docs/unified-mcp.md#check-two-independent-stdio-clients) with generated TOML and JSON settings before connecting an AI host. On Windows, Python 3.11.9 and Node v24.13.0 independently exercised launcher 0.8.0.dev2 (wheel SHA-256 `d9d033898071f7701e95553c26ba50682724a6223ebe961e2c10697754a25c21`) over MCP 2025-11-25 and 2025-06-18 respectively.

The [synthetic receipt](docs/stdio-compatibility.json) covers 39 request/reply pairs per client across three sessions. All 32 stable payloads matched in full. Negotiation and project-specific replies were checked separately. The starter exposed eight tools across two catalog pages. Both clients recovered from an unsupported subscription and an invalid profile, calculated 3 kW peak and 5 kWh, then reconnected, reselected the persisted project and obtained 8 kW and 6.5 kWh from the built-in sample.

The isolated municipal and vegetation GDAL profile exposed 49 tools across nine catalog pages, three resources, 34 templates and eight prompts. An initial resource request with literal path separators failed. Encoding the file parameter fixed the request. A helper argument also collided with the project name parameter and was renamed. Both clients then confirmed distinct feature counts of one and two via tools and matching resource reads and retrieved both CRS prompts. All six saved transcript hashes matched the receipt.

Repository validation, 448 Python tests, five Node tests and the live 15-slab BIM check passed. The starter-only compatibility command also passed separately. This is protocol evidence from two test implementations. It covers selected operations with synthetic data, orderly restart and local GDAL images. It establishes neither complete engine coverage nor acceptance by external AI hosts, agents or an independent municipality.

## Client recovery and session isolation · 18 December 2026

The gateway and one-shot launcher now provide [bounded recovery guidance](docs/unified-mcp.md#recover-from-a-failed-call). For a municipality, this lets a client distinguish missing inputs from unsupported coverage, check permissions and avoid duplicating a run after a connection failure. Successful tool results retain their original diagnostics. Unrecognized failure text and backend stderr are withheld. Older engines can still yield a generic category.

The Windows 0.8.0.dev2 wheel (SHA-256 `d9d033898071f7701e95553c26ba50682724a6223ebe961e2c10697754a25c21`) passed the offline installation and geo checks, including unequal load series followed by a corrected 0.9 kW peak, project reselection after restart, missing input, outside-study data and a restricted raster crop. Early test inputs exercised the minimum series length instead of unequal lengths, then appended a value when the extra sample needed removal. The corrected fixture verifies the original safe diagnostic and the successful result.

The [live recovery check](tools/check_client_recovery.py) used a synthetic inlet and a local SWMM image. An early unsupported city produced a generic error and verbose backend stderr. The gateway now keeps stderr private and classifies that failed case using its declared coverage. The final check rejected an unsupported city and a missing model, then started, advanced, stopped and closed a session. A second stdio connection rejected the stale ID and opened a different session. Both sessions reached 00:00:30 with zero depth at N1. This exercises lifecycle recovery only.

Repository validation, 444 Python tests, five Node tests and the 15-slab BIM check passed. [Instrumented tests](tests/test_client_recovery.py) covered in-flight cancellation, timeout, disconnect, sensitive error text, fresh requests and dispatch counts. Each interrupted write was dispatched once. These tests do not establish rollback, cancellation of every native engine, calibration or third-party host acceptance.

## Searchable operation discovery · 18 December 2026

A connected client can [search the active catalog](docs/unified-mcp.md#search-the-current-connection) by public or backend name, units, effect and scope before choosing a municipal workflow. Existing names and no-argument discovery remain available. The gateway distinguishes example, reference, research and project capabilities and marks modules outside the current profile separately. When a service starts, changed contracts or duplicate live names stop dispatch.

The 0.8.0.dev1 development wheel (SHA-256 `86405199df43f16f5d389007d637b19a63dfd80240746a10f3d7042bdf1bf23a`) passed the offline Windows install, stdio, project and geo checks, replacement and removal. The starter found the kW example and computed 8 kW and 6.5 kWh. An isolated BIM profile recovered from a missing Docker context and returned 15 slabs. On the complete saved profile, `python -B tools/check_unified.py --discovery` matched all 165 unique tool contracts across 28 pages to `tools/list`, distinguished both GDAL namespaces and validated starting arguments for 22 modules plus the gateway. The advertised BIM call returned 15 slabs. Counts come from discovery.

Repository validation, 438 Python tests and five Node tests passed. Synthetic backend tests rejected duplicates, removals, renames and input, output or annotation drift before forwarding. A description-only edit recovered successfully. This check did not rerun every backend or refresh any historical study. Search metadata cannot establish live dependencies, permissions, calibration or independent qualification.

## Municipal transfer walkthrough · 18 December 2026

The [two-area client](docs/municipal-transfer/README.md) ran against the installed 0.7.0.dev7 launcher with geo dependencies, the local walking runtime and Docker. The León replay used the 17 December archive from `3a8a915` (private comparison table SHA-256 `a52ed59b49e92556cadfe980190eefae31fae868b359bf996c8bb2cdeff5faa7`). All 403 primary IDs matched the archived straight-line table within 0.05 m. Municipal counts were 333 locations, 24 libraries with unverified access and 12,228,308 valid cover pixels. For the 2 km core, 50 of 52 origins routed and 25 met the threshold before and after the hypothetical closure. The two missing routes were disconnected, with zero snap rejections. Both complete walking CSV hashes and the seven cover counts matched the [reference](docs/municipal-transfer/leon.json).

The second project used fixture-01. A separate, publicly repeatable invocation ran fixture-02 and fixture-01, distinguishing two lost routes from two longer routes. All eight files per portable result passed digest verification. Early attempts exposed a missing projects directory, INEGI geometry CRS metadata and a tile entirely outside the study. The client creates the directory, transforms the declared CRS explicitly and skips all-NoData tiles. Validation, 433 Python tests, five Node tests and the 15-slab unified stdio check passed. No analysis engine changed.

This is internal replication using mixed vintages and synthetic transfer cases. Keep the combined records private. Street network and routing derivatives © OpenStreetMap contributors, ODbL 1.0. See the walkthrough for INEGI, SIC and ESA WorldCover rights. No second real municipality, calibrated local service model or independent third-city verdict follows.

## Local project drainage replay · 17 December 2026

A client can [inspect the selected project's SWMM inputs and replay a pipe diameter reduction](launcher/README.md#run-a-project-swmm-comparison). The package uses one external rainfall file with an explicit interval and fixed model clock. Scenario identities include the study binding and input hashes. Saved results include the native reports, binary outputs, all warnings, node and outfall tables and sampled system flows and rainfall. This is a computational comparison. No local flood forecast, calibration or [independent third-city acceptance](https://github.com/polisplexity/urban-mcp/issues/46) follows from it.

### Project checks

- Launcher 0.7.0.dev7 wheel SHA-256 `15618daab02d1b96ae371e4d4d08396cbdac0bc2f64a0366717ae24af96a7d09` passed starter and geo tests on Windows Python 3.11 and offline Linux Python 3.12. The installed Windows launcher used the local Linux SWMM image with the original EPA CLI, PySWMM 2.2.0, solver 5.2.4 and the existing adapter's pre-close balance fix. The SUMO project check also passed after sharing the readiness dispatcher. Both flags survived the Codex settings round trip.
- Run [the installed stdio check](tools/check_project_swmm.py) with the installed executable path and `--context` naming a local Docker context. The synthetic two-hour event supplied 40 mm in eight 15-minute depths. Changing C1 from 0.50 to 0.25 m increased reported system flooding loss from 0 to 296 m³. Direct EPA runs and MCP agreed on both node rows, the outfall row and all 24 five-minute outfall and rainfall observations per scenario. The routing errors were −0.0341% and −0.0565%. Runoff error was −0.0377% in both. The 0.00051 percentage point comparison tolerance tests agreement with the printed report only.
- Missing rain blocked the package. A broken connection failed native preflight. The next valid request succeeded. Cross-project calls, stale hashes, time gaps, unsupported file paths and unit mismatches were rejected. The test verified result digests, empty preflight output directories and container cleanup. See [contract tests](tests/test_project_swmm.py). No operator files were published.

### Separate historical checks

The [two-city procedure](cases/two-city-swmm/README.md) ran offline on fresh copies of the locked sources. The first direct container invocation omitted the Compose init process and failed the orphan-worker test. With the prescribed init process and temporary mounts, all 15 contracts and 22 original tests passed. The seven isolated probes used cached upstream archives verified against the pinned hashes. No upstream implementation changed.

Odense passed 195 checks and Utrecht 179, each exercising 28 tools, eight resource families and the prompt. The complete overflow screens matched the reviewed records. Windows lacked the time zone database for the separate rain check. Running it inside the Linux image verified all 72 hourly intervals per model and both scenarios in each city. Historical coverage and current project limits differ. The project profile accepts at most 24 hours, a single gauge and a restricted set of model sections. Existing host evidence remains distinct from this deterministic replay.

## Local project traffic replay · 17 December 2026

A municipality can [inspect its own small SUMO package](launcher/README.md#run-a-project-sumo-comparison), test one lower edge speed against a same-seed baseline, and see which trips were excluded. The study hash binds the package to a selected project. It does not verify the physical location of the network. No counts, calibration, forecast or independent qualification were accepted. [Review #44](https://github.com/polisplexity/urban-mcp/issues/44) remains open.

### Native and installed client evidence

- Launcher 0.7.0.dev6 wheel SHA-256 `fd85ee7b50c6c062fae8df96fa7a5778a2a14782623d5733ce43dd120b6b8e5b` passed starter and geo checks on Windows Python 3.11 and offline Linux Python 3.12 with libexpat1. The project SUMO test used the installed Windows command and a local Linux container with SUMO 1.28.0. No live model provider or historical city was needed.
- With the local image provisioned, run `python tools/check_project_sumo.py /absolute/path/to/urban-mcp --context local-context` using the installed executable and your local Docker context. The [test](tools/check_project_sumo.py) generates a synthetic 3 × 3 grid with an embedded static controller. It compares every scheduled vehicle over MCP with a separate direct CLI run. The generated JSON client setup launched the server. The Codex TOML and example binding also passed local checks.
- Six departures, seed 37, 120 seconds, a one-second step and a 4 m/s limit on B1C1 gave three completed pairs, two unfinished vehicles and one awaiting insertion per run. No teleports occurred at the 300-second threshold. Mean elapsed time from scheduled departure increased by 29 seconds among the three pairs. An initial comparison misclassified vehicles carrying SUMO's end-of-run marker as removals. The corrected states matched the native records.
- With a deliberately short three-second teleport threshold, the native logs and statistics agreed on three events per run. Three censored pairs and two additional completed pairs with teleports left just one eligible pair (+18 seconds). These synthetic results do not estimate traffic in León or any real municipality.
- An incomplete package stopped before execution. A route referencing a missing edge failed native preflight. Stale settings and changed demand were rejected. The [contract tests](tests/test_project_sumo.py) also check missing fields, units, signal declarations, input restrictions, process isolation, missing trips and unmatched teleport evidence. Preflight writes no project output. Published bundles retain all scheduled rows, warnings, hashes and exclusions.

### Separate historical regressions

The [two-city procedure](cases/two-city-sumo/README.md) used fresh copies of the locked inputs, the default time limits and no network. Bologna passed 100 checks and Ingolstadt 89, including native XML, TraCI, stdio, all 14 tools, resources and the prompt. The 12 synthetic contracts passed. The original-method audit initially failed to fetch sources offline. Supplying identical local source bytes verified against the [published digests](cases/two-city-sumo/evidence/upstream-audit.json) through the URL reader allowed all seven isolated probes to run. No upstream code changed.

Both Ingolstadt runs retained 20 teleport events and two simulated collisions each, with 222 baseline and 227 works emergency stops. Bologna showed zero for these three diagnostics in both runs. The repository suite also checked archived host pages, artifacts, numerical claims and the separate prose verdicts. No new agent-host review or independent city evidence is claimed.

## Classified land cover in a selected project · 17 December 2026

A client can [measure a supplied categorical band](launcher/README.md#measure-classified-land-cover) over the current study and named zones. The local map and JSON carry the class legend and source lineage. The following checks concern computation and data handling. They establish neither the accuracy of a municipal classification nor legal land use.

- Run `python -m unittest discover -s tests -p test_land_cover.py -v` with the development dependencies. The [six synthetic tests](tests/test_land_cover.py) include two boundaries on a 30 × 20 m UTM grid. A polygon with a hole returned 2 tree, 5 water and 1 bare cell (4,800 m² valid). The central strip returned 2, 1 and 2 respectively (3,000 m² valid). Separate Rasterio masks, native counts and cell areas agreed. Zero was a valid tree code. The mask and NoData excluded cells independently.
- The geographic example checked latitude-dependent areas and 23 paged polygons, including overlapping, water-only, empty and missing-data zones. Other checks covered projection, permissions, incomplete legends, source changes, Web Mercator rejection and an unsplit antimeridian zone. An aligned window reopened with matching indices, palette, mask, CRS, transform and hashes. Preflight left no export.
- Run [the offline wheel check](launcher/README.md#repeat-the-wheel-check) with `--geo-wheels`. Launcher 0.7.0.dev5 (SHA-256 `dd4d609227f211a2963e52d0d60178686ad2f30925e935233fabe28007381fa7`) ran over stdio on Windows Python 3.11 and network-disabled Linux Python 3.12 with libexpat1. A second 30 × 30 m synthetic grid yielded 9 and 5 valid cells (8,100 and 4,500 m²) after changing the study. Both calls verified the exported GeoTIFF digest.
- Separately, [the historical vegetation suite](cases/two-city-vegetation/README.md) ran offline on copies of the locked inputs. Native and MCP checks passed in Helsinki (376) and Amsterdam (745), exercising 26 tools per city. All 27 categorical and snapshot tests and 69 original GDAL tests passed. The upstream synthetic audit still reproduced the documented limitations. Neither historical case substitutes for a new project's data or field validation.

## Project walking studies · 17 December 2026

A connected client can [check a local graph, run a baseline and closure, compare runs and page the results](launcher/README.md#run-a-project-walking-study) in a selected project. Launcher 0.7.0.dev4 passed the starter and geo wheel checks on Windows Python 3.11 and network-disabled Linux Python 3.12 with libexpat1. Both used wheel SHA-256 `1d65d1717c666c7877e8a651ec1f8c5799ac4fb5489654c8df33ad12ee3acdb5`. The additional live project tests used the installed Windows launcher with the local Linux walking image and current runtime code. A Linux host running the Docker launcher was not tested.

### Project results

- Two disposable projects used the same synthetic grid and the same baseline ID. Neither could read the other's scenario. Switching back recovered the first project's evidence. Modifying a copied graph blocked preflight and replay. With link 2–3 removed, two of three schools crossed the 1,200 m threshold. Independently closing 1–2 disconnected one school with no finite crossing. All four files for all three runs were reconstructed and checked over 74 pages.
- A third project used an existing local municipal candidate for León, code 11020, with a synthetic enclosing test boundary. The recipe defines a 2 km core, a 150 m connector limit and a 1,200 m distance threshold. Of 52 mapped school records, 50 had routes and 25 were within the threshold. Seven accepted library records had unknown access. The suggested hypothetical link removal affected 10 origins and disconnected none. The within-threshold count remained 25. Both four-file runs matched their digests over 24 pages.
- The local candidate uses © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) walking data under ODbL-1.0, INEGI DENUE November 2026 primary-school establishments and Secretaría de Cultura SIC library records. Source rights remain separate. No raw inputs or local outputs are distributed. Selection, mapped entrances, public access, connector feasibility and field conditions remain unverified. These are exploratory model results for the study disk.

### Repeat the checks

Run `python -m unittest discover -s tests -p test_project_walking.py`. For actual stdio, provision the local profile as in the launcher guide, then run `python tools/check_project_walking.py LAUNCHER RUNTIME --work PRIVATE_DIRECTORY` with the installed executable and existing directories. To repeat the municipal path, supply a reviewed five-file package via `--municipal-package` and the corresponding `--school-source` and `--library-source` labels. The private León package is needed to reproduce its specific figures.

The [historical walking regression](cases/two-city-walking/README.md) passed 62 contract, runtime and transfer tests. The network-disabled Docker runs verified the locked inputs, ran native analyses and passed 122 Helsinki and 121 Amsterdam checks across all 19 tools per city, resources and prompt. The project binding reuses the local study engine. It leaves [#34](https://github.com/polisplexity/urban-mcp/issues/34) and the independent-person review in [#41](https://github.com/polisplexity/urban-mcp/issues/41) unchanged. No independent host workflow, calibration or qualification is claimed.

## Project service inventory and nearest registrations · 17 December 2026

A municipal client can [count services and find the nearest registration](launcher/README.md#count-services-and-find-the-nearest-registration) with its own points, categories, districts and origins. Launcher 0.7.0.dev3 passed the [installed-wheel check](launcher/README.md#repeat-the-wheel-check) with local `--geo-wheels` on Windows Python 3.11 and network-disabled Linux Python 3.12 with libexpat1. The tested wheel had SHA-256 `111def9d8ccf768d830f8ef894552f877679adc62ae4e244cf8a6fad20936d5f`. Over MCP stdio five synthetic registrations yielded two matching schools after excluding a duplicate pair and one shop. The exported count gave five per 10,000 residents for 4,000 people. A coincident registration with unknown access won under `all_registered`. Limiting the search to records labelled open selected another point about 7.9 km away.

Run `python -m unittest discover -s tests -p test_project_services.py`. In the manual fixture, 12 rows included 10 library records. Two rows shared an ID, one had no ID and one was outside the study. Of six eligible points, three were assigned, one touched two districts, one touched a single edge and one fell in a gap. The CSV returned district counts 2, 1 and 0, with populations 4,000, missing and zero. Only the first rate was defined. Tests also verified a 3–4–5 metre triangle, exact ties, no candidates, pagination, source corruption and export restrictions. An initial preflight misclassified a denied district layer as missing. The corrected check reports the restriction and blocks the direct call.

### Helsinki regression

With networking disabled, the [historical Docker workflow](cases/helsinki-service-inventory/README.md) restored the locked public snapshot `20261110T112344Z-500b5c`, prepared the inputs and ran native service IDs 813 and 703. The existing MCP suite passed 191 checks across all 22 tools, resources and prompt. Both native CSVs matched the committed evidence byte for byte. With the geo dependencies installed, run `python tools/check_project_inventory.py .urban-mcp/helsinki/results` after the native runs. This check imports the two preselected point sets without their district assignments, using district polygons and populations without counts. The project tool reproduced all 34 district rows for each category, including rates at six decimals, for 46 library and 23 health registrations.

The Helsinki comparison reuses the original selection and a synthetic enclosing rectangle. It does not independently validate categorization or access. The new operations require aligned study and layer CRSs, population on district records when used, and a local UTM CRS for straight-line distances. Travel, calibration, independent host testing and third-city qualification remain outside this evidence. Historical reviews [#33](https://github.com/polisplexity/urban-mcp/issues/33) and [#36](https://github.com/polisplexity/urban-mcp/issues/36) remain separate.

## Locked public data retrieval · 17 December 2026

An analyst can [retrieve an approved INEGI response and restore a chosen snapshot](launcher/README.md#download-and-replay-approved-public-data). Launcher 0.7.0.dev2 passed the [installed-wheel check](launcher/README.md#repeat-the-wheel-check) with local `--geo-wheels` on Windows Python 3.11 and network-disabled Linux Python 3.12 with libexpat1. Both used wheel SHA-256 `3c48291b2d0faa05fcb230813047ea471c16ef9ba72c7ed0bec22bab0d571e45`.

Actual stdio calls fetched a locked synthetic polygon for code 11020 from a local fixture. A same-length change and a truncated response failed against the original lock. Explicit refresh with a new approval retained both versions. After removal of the working approval and fixture and restart, offline replay restored each version byte for byte. A separate GeoJSON import of the newer copy returned one row with the expected hash.

Run `python -m unittest discover -s tests -p test_downloads.py` for nine targeted tests. These include the standard HTTP response parser with synthetic streams for all three routes, fixed-length and chunked bodies, redirects, partial or ambiguous responses, timeouts, recovery after failure, tampering, stale studies and staging conflicts. Initial reader tests exposed incorrect acceptance of a mutable EOF marker and inconsistent exception types. The integrated reader enforces bytes and consistent validation failures.

The HTTPS transport was exercised with a substituted connection. No live INEGI download, coverage, response schema, current rights or independent user workflow was verified. Only preapproved bytes are supported, with no generic URL or restricted feed. Replay remains scoped to the current study revision. No historical case or product qualification changed.

## Municipal source discovery · 17 December 2026

A connected client can [identify sources to investigate](launcher/README.md#discover-data-sources) before requesting municipal data. Launcher 0.7.0.dev1 passed the offline installed-wheel check with `--geo-wheels` on Windows Python 3.11 and network-disabled Linux Python 3.12 with libexpat1. Both used wheel SHA-256 `1614bbe1e2e322399c6a909cdc594e8e9296b67d0a422288fb37eb3481e05aee`. An initial import error prevented startup and was corrected before both clean installs.

Over MCP stdio, two separate projects used synthetic triangles. León's declared code 11020 returned selectors 11 and 020 and six leads across INEGI, DENUE, SIC, OpenStreetMap and ESA WorldCover. A synthetic Canadian town returned two global leads and an explicit national catalog gap. Adding a local directory to the same study revision returned an operator lead with unknown rights. No lead was downloaded or admitted.

Run `python -m unittest discover -s tests -p test_discovery.py` for the eight targeted tests, including unchanged file contents with socket creation blocked, leading zeros, country isolation, tampering, stale revisions, bounded metadata and hard links. The [wheel check](launcher/README.md#repeat-the-wheel-check) with local geo dependencies repeats the calls. These checks establish offline discovery only. Actual boundaries, current coverage, publication terms, asset hashes, field availability and independent user workflows remain unverified. No historical case or product qualification changed.

## Portable project results · 17 December 2026

An analyst can [export a verified layer or coordinate result](launcher/README.md#export-portable-gis-results) to GeoPackage, GeoJSON or CSV and reopen it through the same project. Launcher 0.6.0.dev7 passed the installed wheel check with `--geo-wheels` on Windows Python 3.11 and network-disabled Linux Python 3.12 with libexpat1. Actual MCP calls exported a synthetic UTM 31N result in all three formats. The service rejected projected GeoJSON until the caller explicitly requested WGS 84. After restart the client read the two rows separately, recovered the UTF-8 label and missing value, reconstructed all three files from byte pages and matched their SHA-256 digests. Changing the imported CSV snapshot invalidated a subsequent page request.

Run `python -m unittest discover -s tests -p test_exports.py` to repeat the independent file checks. SQLite and Python struct decoded GeoPackage point headers and coordinates without GDAL. GDAL reopened the Python-written GeoJSON and WKT CSV. All three readers found two rows, the accented label and the original codes with leading zeros. Source positions matched within 0.0000000001 degree. The projected point matched within 0.001 m and the explicit return to WGS 84 within 0.000000001 degree. Additional tests covered a polygon, feature identifiers, paging budgets, stale conversions and revisions, use restrictions, project isolation, linked directories and collisions.

No source rows are silently omitted. Invalid requests fail as a unit. Selected attributes are scalar text. The manifest carries the CSV CRS and the declared credit. Hashes detect changes but cannot certify authorship or rights. The readers provide format checks on synthetic data. These checks do not constitute independent municipal or scientific qualification.

## Project analysis readiness · 17 December 2026

An analyst can [check a proposed operation](launcher/README.md#check-analysis-readiness) in a selected project before requesting an output. Launcher 0.6.0.dev6 passed the offline wheel check on Windows Python 3.11 and network-disabled Linux Python 3.12 with libexpat1. Run `python -m unittest discover -s tests -p test_readiness.py` for the synthetic regressions and add `--geo-wheels` with the prepared wheel directory to `tools/check_launcher.py` for the installed operation checks.

Through stdio, the empty starter distinguished missing libraries from absent layers. After installation of the geo extra, a distant boundary blocked the proposed projection and its actual execution. With a covering synthetic boundary the preflight saved no output, and the returned call produced the UTM 31N GeoPackage. An operator rule blocked both a raster check and a direct crop. Once the synthetic restriction was removed, the crop passed preflight and ran. Separate tests covered changed restrictions between calls, malformed rules, incomplete parameters, project isolation, paging and missing calibration.

Readiness applies to one proposed call. It cannot guarantee output storage, license validity, measurement suitability or model quality. Inventory, nearest service, walking, land cover, SUMO and SWMM remain unavailable for arbitrary projects. No reference case, model, live municipal data or independent validation was used.

## Project GeoTIFF import and crop · 17 December 2026

An analyst can [inspect an authorized grid and crop one band](launcher/README.md#import-and-crop-a-geotiff) while keeping class zero separate from missing data. Launcher 0.6.0.dev5 used Rasterio 1.4.3 with Affine 2.4.0. Run `python -m unittest discover -s tests -p test_rasters.py` for the synthetic fixtures and `tools/check_launcher.py` with `--geo-wheels` for installed stdio checks.

The fixture contained 12 pixels in EPSG:32614 at 30 m resolution. Two cells were masked and a different cell contained NoData 255. Nine remained valid, including two zeros. After removing the staged file and reconnecting, an aligned 3 × 2 crop returned one masked cell and counts of two for ID 0 and one each for IDs 1, 4 and 5. Nearest resizing to 6 × 4 preserved the extent at 15 m resolution, with four masked cells and each valid count multiplied by four. Missing method and bilinear class requests failed. Tests also covered continuous interpolation, an all-missing window, overlapping mask and NoData, a high unsigned integer ID, source integrity and size limits.

Windows Python 3.11 passed the offline wheel check. The first network-disabled Python 3.12 slim container lacked `libexpat.so.1` and could not load Rasterio. A fresh isolated environment on a local Linux Python 3.12 image with Debian's `libexpat1` passed the same check with networking disabled. Affine 3.0.1 raised pending deprecation warnings with Rasterio 1.4.3. The geo extra now uses the existing project pin of Affine 2.4.0.

The fixtures establish local grid and mask handling. They do not verify a real asset's class meanings, accuracy, suitability, municipal coverage or independent qualification. This change does not modify the historical vegetation adapter or its evidence.

## Coordinate validation and transformation · 17 December 2026

A municipality can [check imported coordinates](launcher/README.md#check-and-transform-coordinates) against its current study boundary and explicitly create a linked GeoPackage for GIS use. Launcher 0.6.0.dev4 used pyproj 3.7.2, Shapely 2.1.2 and pyogrio 0.11.1. The installed wheel passed `tools/check_launcher.py` with `--geo-wheels` on Windows with Python 3.11 and network-disabled Linux with Python 3.12. Actual MCP requests rejected a distant study boundary and an unknown target CRS. Two synthetic EPSG:4326 points then produced a UTM 31N extent of approximately (277539.363387, 221196.538750, 500000.000000, 442127.390253) metres. All four values agreed with the native PROJ reference within 0.001 m absolute tolerance. The source remained byte-identical and the receipt reopened after restart.

Run `python -m unittest discover -s tests -p test_coordinates.py` for CSV, GeoJSON and GeoPackage checks. A separate UTM 18N test reads back both points from the output and compares them with the direct pyproj Proj API at the same tolerance. The inverse test checks longitude and latitude to 0.00000001 degree. Regressions cover swapped axes, mixed units, partial coverage, a line crossing a polygon hole, missing or unknown CRS, inappropriate UTM zones, changed files and stale study revisions.

The comparisons share PROJ and establish computational agreement on synthetic fixtures. They provide no independent accuracy or municipal qualification. Only UTM metres can pass the planar coordinate gate. Vertex checks cannot establish the exact geodetic area of use, and a plausible axis or unit declaration may still be wrong. The derived layer holds geometry and source links. Original attributes remain in the authorized input.

## Project layer import · 17 December 2026

An analyst can [stage a local survey or vector file](launcher/README.md#import-project-layers) and inspect its schema through a connected MCP client. The 0.6.0.dev3 wheel with Shapely 2.1.2, pyproj 3.7.2 and pyogrio 0.11.1 passed the offline `tools/check_launcher.py` run with `--geo-wheels` on Windows with Python 3.11 and network-disabled Linux with Python 3.12. Synthetic inputs supplied two CSV points, one GeoJSON feature and one feature from the east layer of a two-layer GeoPackage. The server rejected the missing coordinate mapping and ambiguous package. Explicit requests in the same session succeeded. Each schema reported one missing tag and a digest matching the exact file. After removing the staged files and restarting, all three saved schemas matched the original replies.

Run `python -m unittest discover -s tests -p test_datasets.py` for storage, schema and geometry regressions. The first multi-layer test expected insertion order. The listing returned dataset ID order, so the assertion now checks that order. Cases include duplicate IDs, outside paths, links, size limits, invalid polygons, pagination, changed snapshots and project isolation.

The operator controls the private root and authorizes the complete input, including other GeoPackage layers. Schema and existence checks do not establish provenance, license validity, coordinate accuracy, study-area coverage or independent municipal qualification. No data was reprojected or uploaded.

## Local study boundaries · 17 December 2026

An analyst can [set a study area](launcher/README.md#set-a-study-area) in an explicitly selected project using a supplied polygon or a local catalog. Launcher 0.6.0.dev2 with Shapely 2.1.2 and pyproj 3.7.2 passed the offline wheel check on Windows with Python 3.11.9 and network-disabled Linux with Python 3.12.14. Two unrelated synthetic triangles shared a name. The direct EPSG:4326 polygon was recorded in degrees. Ambiguous lookup, an empty polygon and missing CRS failed. The exact string code `002` then selected the EPSG:32633 polygon in metres. After restart, the second revision reopened with its hashes and the first remained byte-identical.

The first Windows stdio call timed out during native module loading while the input worker was running. Increasing the wait from 10 to 45 seconds did not resolve it. Loading the optional libraries during tool discovery before starting that worker passed with the original 10-second response limit. Separate regressions exercised a MultiPolygon, a self-intersection, invalid units, links, changed metadata and selection isolation.

The local catalog supplies names, codes and provenance. No official register was queried. The checks do not establish source authority, legal boundaries, accuracy of the declared CRS, suitability of a projection for a location or independent municipal qualification. No coordinate transformation was performed.

## Project creation and selection · 17 December 2026

An analyst can [create and reopen studies](launcher/README.md#create-and-reopen-projects) in a private local directory with launcher 0.6.0.dev1. The wheel check ran on Windows with Python 3.11.9 and on network-disabled Linux with Python 3.12.14. Creation left the selection unchanged, invalid IDs failed and a fresh stdio process listed the original records without inheriting a selection. Explicit reselection returned identical metadata. Reinstallation and uninstall preserved both manifests.

Two simultaneous Windows stdio clients using the BIM runtime created different IDs for the same label and kept separate selections. An inventory request still returned 15 slabs from the [Esplan sample](cases/bim-footprints/ATTRIBUTION.md) and left project data directories empty. Filesystem regressions covered 18 concurrent creations, a forced ID collision, identical filenames in two studies, linked directories, malformed or misbound metadata and invalid dates. An initial test left the BIM selection set without passing its required runtime. Supplying the runtime let the fixture exercise the missing project root directly.

The operator grants access to a whole root. Connection-local selection is not user authentication. The tests assume a trusted local filesystem and cover no adversarial concurrent changes, project layer imports, new municipal datasets or independent third-city qualification.

## Clean installation through export · 17 December 2026

An analyst can [save a structured demand result](launcher/README.md#calculate-and-export) with `urban-mcp call --output`. The local command refuses to replace existing files. The starter's MCP tool has no filesystem argument. A clean source export built wheel 0.5.0.dev6 with the pip cache disabled. Its SHA-256 matched the offline build. No package was published.

The [installation check](tools/check_launcher.py) ran on Windows with Python 3.11.9 and in network-disabled Linux with Python 3.12.14. The Linux container received only the wheel and the check script. A fresh home directory and virtual environment required no Toolkit or operator data. Both generated client commands returned the synthetic 8 kW peak and 6.5 kWh total. Each session rejected a short series, then accepted the corrected request with a 0.9 kW peak at 01:00 UTC and 1.6 kWh total. Each exported JSON object matched the complete corrected answer. Replacement and uninstall preserved both files and the external study.

On Windows a separate upgrade from 0.5.0.dev5 to 0.5.0.dev6 exercised the [documented examples and rollback](launcher/README.md#upgrade-roll-back-or-remove). The rejected profile created no file. Returning to the previous wheel reproduced the corrected result and preserved both exports through uninstall. This rollback covered only those two development builds. macOS and Windows on ARM remain untested. Programmatic stdio checks and synthetic interval arithmetic do not establish independent AI host performance or municipal qualification.

## Copyable connection settings · 17 December 2026

An analyst can [generate stdio settings](launcher/README.md#generate-client-settings) for an installed launcher without editing a client profile. The [wheel check](tools/check_launcher.py) installed 0.5.0.dev5 in paths containing spaces on Windows with Python 3.11.9 and in a network-disabled Linux container with Python 3.12.14. It parsed the Codex TOML and generic JSON previews, compared them with normal output and launched each command without a shell. Each session discovered the index and starter, returned 8 kW and 6.5 kWh for the synthetic example, rejected an incomplete series and returned 0.9 kW and 1.6 kWh after correction.

The first runtime fixture caught TOML timeouts nested under the environment table. Emitting the environment last fixed the mismatch. A Linux negative test initially retained an invalid module selection before the executable check. The corrected fixture tested those errors separately. Both platforms passed all seven launcher tests, including unchanged mock settings, quoted paths and rejection of mismatched response IDs. The response check assumes one request at a time.

On Windows both generated commands also used a separate BIM runtime and selected only that module. Each returned 15 slabs from the [Esplan sample](cases/bim-footprints/ATTRIBUTION.md). These tests use a programmatic client. They do not establish host-specific configuration acceptance, model behavior or independent municipal qualification.

## Offline launcher · 17 December 2026

An analyst can [install the development wheel](launcher/README.md) and compare simultaneous electricity demand before provisioning any city modules. Hatchling 1.27.0 built `urban-mcp` 0.5.0.dev4 from a clean Git export. The local SHA-256 matched the working-tree build. The wheel contains the launcher, gateway, interval calculation code, MIT license and synthetic fixture, with no operator files or historical dataset. No package was published.

The [wheel check](tools/check_launcher.py) installed from a local file on Windows with Python 3.11.9 and in an isolated Linux container with Python 3.12.14, networking disabled and no repository mounted. Version and doctor passed. A stdio client initialized and discovered two tools. The synthetic school and library example peaked at 8 kW and totaled 6.5 kWh. An incomplete series returned a tool error. A corrected request in the same session returned 0.9 kW and 1.6 kWh. Replacing the same build through pip's upgrade path and uninstalling preserved the external study file. Migration between different releases remains untested.

On Windows, the installed launcher also discovered an explicit BIM runtime in a separate directory and read 15 slabs from the [Esplan sample](cases/bim-footprints/ATTRIBUTION.md). The catalog and Compose file survived uninstall. The offline arithmetic omits engine checks and cannot establish grid capacity. These client tests do not establish AI host performance or independent municipal qualification.

## Selecting installed modules · 17 December 2026

A municipal analyst can [connect just the installed modules](docs/unified-mcp.md#start-with-one-module). On Windows with Python 3.11.9, Docker 29.10.1 and Compose 5.8.1, `python -B -X utf8 tools/check_unified_profile.py` used the prebuilt BIM image and a temporary checkout with only the gateway and BIM Compose file. The full diagnostic detected the absent sibling Toolkit. Strict discovery with missing dependencies failed without publishing a partial catalog. A BIM-only refresh succeeded. An unknown Docker context made BIM unavailable and a failed refresh left that catalog byte-for-byte intact. Full startup rejected the subset. Restoring the context let a stdio client list four BIM tools and the index, then read 15 slabs from the [Esplan IFC example](cases/bim-footprints/ATTRIBUTION.md), consistent with the native inventory. This sample describes model geometry and does not establish municipal parcel coverage.

Separate full discovery returned 22 modules and 165 tools including the index. The routes for every single-module view of that discovery matched the corresponding tools, prompts, resources and templates from `0c1db80`. A vegetation-only refresh and live read of `vegetation-reference://glossary/geospatial/raster` preserved its public URI. The full-profile examples group completed 57 calls. The profile tests used installed images on one host. Module diagnostics check local prerequisites. This run did not re-execute all 165 operations, test a fresh installation on another operating system or establish independent third-city qualification.

## Docker context portability · 17 December 2026

A municipal analyst can [select an existing local Docker context](docs/unified-mcp.md#choose-a-docker-context) without switching the machine-wide selection. On Windows with Python 3.11.9, Docker 29.10.1 and Compose 5.8.1, doctor passed for the active `desktop-linux` context and an explicit `default` override. An unknown override returned exit 1 with no selected context. Both working contexts reached the same local Docker installation.

With the explicit override and a fresh data path containing spaces, discovery loaded 22 modules. An MCP stdio client negotiated 2025-11-25 and listed 165 tools. A read-only temperature ZIP mount returned May 2024 station data with 744 expected observations per station. The separate synthetic walking preflight passed. The global Docker context and original catalog hash were unchanged.

[Argument fixtures](tests/test_unified_context.py) cover Windows and POSIX paths, unavailable contexts and context pinning. No native Linux or macOS host, remote daemon or new municipal dataset was validated in this check.

## Local installation diagnostics · 17 December 2026

The [gateway diagnostic](docs/unified-mcp.md#check-the-local-installation) gives an operator a list of prerequisites before connecting a client. On Windows with Python 3.11.9, Docker 29.10.1 and Compose 5.8.1, 55 checks passed and the cached catalog listed 165 entries. An isolated copy of the launcher with no Docker on PATH, no sibling Toolkit, no cases and no catalog exited with code 1, reported 54 missing checks and created no data directory. A separate live BIM inventory call returned 15 slabs. The [diagnostic tests](tests/test_unified_doctor.py) exercise missing images, unavailable Docker, timeout, missing inputs and corrupted catalogs. File presence is only a prerequisite. This test makes no new scientific or host qualification claim.

## Unified stdio coverage · 17 December 2026

The [per-tool record](docs/unified-mcp-coverage.json) reports 183 successful calls across all 165 distinct names, including the module index. The [integration client](tools/check_unified.py) ran in six fresh workspaces against the gateway in `e31f223` with Python 3.11.9 and Docker 29.10.1. The six catalogs matched the tool names observed by the separate Codex client. Response hashes were checked against the local files. Raw results and simulation outputs stay outside Git.

- Helsinki covered public-library inventory, a vegetation threshold comparison and two separate GDAL workspaces. Amsterdam exercised a walking link closure and route analysis. Walking data include © OpenStreetMap contributors, ODbL 1.0. The offline grid and SUMO Hello examples are synthetic.
- The Bologna replay covered session control, a 1,348-vehicle scheduled corridor cohort and baseline versus works30. Odense covered the 72-hour baseline and capacity75 runs, time series, interactive controls, hotstart reload, cancellation and cleanup.
- The initial block example exceeded the local geographic extent. A helper argument collision stopped the two raster reprojections. The first SWMM check misclassified the expected cancellation message as an error. Corrected requests and an explicit task-ID and state check resolved these issues. All groups ran again on fresh copies.

These are successful example calls through MCP. The eight Codex calls below remain a separate host check. No field calibration, independent review or general-purpose runtime installation was tested.

## Single local Urban MCP connection · 17 December 2026

The [Codex gateway](docs/unified-mcp.md) combines 157 operations in this checkout at base `94db502`, seven from the separate Toolkit at `9b75956` and a module index. Python 3.11.9 served the aggregate. An isolated Codex app-server session loaded the registered stanza, matched 165 tool names, seven resources and 44 templates, and executed eight calls without a model turn. Direct stdio also listed 11 prompts. The local checks across 22 modules exercised 67 distinct tools, 13 resource reads and seven prompts. Forty of the 41 previously recorded small-case results matched structured hashes. The remaining DXF differed in bytes. Reopening it confirmed a closed 5,000 by 4,000 mm outline and 20 m².

Initial probes rejected older records for Helsinki, SUMO, vegetation and SWMM. Current case manifests and source were mounted read-only. Helsinki was prepared again on a copy and the other workspaces used matching prepared records. Rechecks passed. Machine-specific logs and inputs remain under the ignored `.urban-mcp/unified/` directory. This first check covered local routing and selected operations. The subsequent full stdio run is documented above. Independent agent interpretation, calibration and third-city qualification remain separate.

## Where do the projected slabs overlap? · 17 December 2026

The [BIM case](cases/bim-footprints/README.md) projects 15 slabs in an Estonian IFC2X3 example (© Esplan, CC BY 4.0). The raw URL returned an LFS pointer. The full model matched its hash. IfcOpenShell 0.9.0.post1 reproduced the original slab plans from a reduced file. Repeated snapping initially broke the area partition. Floating overlay of gridded plans gives 887.49546 m² in common between the 0 and 3,350 mm groups.

Python 3.12.14 and MCP SDK 1.30.0 exercised [73 calls](cases/bim-footprints/evidence/stdio.json) including ten expected errors and recovery. The case checks 107 DXF rings via ezdxf 1.4.3 and all 30 ordered storey pairs. A separate client checked the source and 80 synthetic drawings in a total of 141 calls. No mapped parcel, survey accuracy, external CAD compatibility, host performance or independent qualification follows.

## Which building meshes can be exported? · 17 December 2026

The [Delft case](cases/city-models/README.md) compares three buildings at three levels of detail (© 3DBAG by tudelft3d and 3DGI). The API returned 50 of 116 matches. The first native probe expected two output streams where cjio returned one. With cjio 0.10.1 and mapbox-earcut 2.0.0, six OBJ meshes passed. Three contained a zero-area triangle each despite closed edges. Their exports are blocked and their mesh volumes withheld. Source polygon measurements remain available.

The first branch run failed because the observed set of degenerate triangles differed from the local fixture. Replaying with different OpenBLAS kernels reproduced changes in triangulation. Pinning the kernel initially left the SDK child process on its default. The final container and stdio suite both use the Katmai kernel with one thread. The [case notes](cases/city-models/README.md#why-pin-a-numerical-kernel) retain the other observations.

Python 3.12.14 and MCP SDK 1.30.0 completed [38 calls](cases/city-models/evidence/stdio.json) with ten expected errors and recovery. A separate client checked 144 calls including comparisons with trimesh 4.9.0, source groups and 120 synthetic tests. No field validation, host trial or independent qualification.

## Which LiDAR points have ground support? · 17 December 2026

The [Zürich case](cases/lidar-heights/README.md) uses 4,274 ground and 2,465 building returns from swissSURFACE3D 2018 (© swisstopo). With a 3 m search, 1,589 matched points give a P95 of 18.79 m. The 876 unsupported points stay outside the statistic. A negative value of −3 cm is retained. The Helsinki catalog returned 403 and map requests timed out. The first Swiss catalog query also timed out before a successful retrieval.

PDAL 2.10.2 agreed with every supported height at five radii. A first test incorrectly assumed a point at the crop edge used ground outside the crop. Direct neighbour lookup identified a verified buffer example. Python 3.12.14 and MCP SDK 1.30.0 exercised [200 stdio calls](cases/lidar-heights/evidence/stdio.json), including eight expected errors and recovery. A second client checked all 12,325 point results, 80 cells and 100 synthetic samples. No survey validation, building-level inference, host trial or independent qualification.

## Which consultation responses can be compared by channel? · 17 December 2026

The [Madrid consultation case](cases/participation/README.md) covers 50,649 survey responses from 2004 to 2013. Fourteen of 19 consultations have both online and in-person counts. Of their 44,614 responses, 6,555 were online (14.693%). The publisher identifies 882 Centro responses as mobile. Four other consultations have blank online counts. No population turnout or individual preferences follow from these figures.

Python 3.12.14 and MCP SDK 1.30.0 reproduced [412 calls](cases/participation/evidence/stdio.json) including ten expected errors and recovery. A separate client checked 55 periods and 342 ordered comparisons against the municipal workbook, plus 220 synthetic audits. DataStore returned 404 for the inactive resource. Both file downloads succeeded. No person-level processing, host trial or independent qualification was performed.

## How does line choice change simulated waits? · 17 December 2026

The [two-counter experiment](cases/queue-choice/README.md) uses a morning profile of 264 Hamburg bicycle detections as hypothetical visits. With 60-second service and spread arrivals, mean waits over 20 paired seeds were 202.554 seconds for random choice and 88.369 for shorter-line choice. A deterministic shared line gave 85.205 seconds. Changing the within-quarter arrival assumption changes the result substantially.

Python 3.12.14, Mesa 3.3.1 and MCP SDK 1.30.0 reproduced [45 calls](cases/queue-choice/evidence/stdio.json) including ten expected errors and recovery. A separate client verified 3,300 rule runs against a workload calculation across 264 calls. The source measures passages only. No queue, behavior, host-agent outcome, calibration or independent validation was observed.

## How much does result timing change a bicycle peak? · 17 December 2026

The [Hamburg case](cases/sensor-coverage/README.md) binds a municipal SensorThings 1.1 stream to 672 quarter hours from 7 to 13 December 2026. The full series has 3,793 detections. Only 155 results met a test budget of 15 minutes after interval end. The maximum rolling hour changed from 122 to 62 detections when all four results had to meet the budget. Result timestamps cannot establish first availability.

Python 3.12.14 and MCP SDK 1.30.0 reproduced [88 calls](cases/sensor-coverage/evidence/stdio.json) including 12 expected errors and recovery. A separate local caller checked 14,112 interval classifications and 58,894 candidate windows against the API page. The observation and result clocks remain separate. No agent verdict, operational uptime, calibration or independent validation follows.

## Which Madrid stations recorded a change at night? · 17 December 2026

The [noise case](cases/environmental-noise/README.md) covers 744 monthly records from Madrid in 2024 and 2025. The October comparison retained 30 of 31 station codes. RF-01 rose from 62.6 to 71.3 dB for Ln. RF-18 changed label, so its difference is withheld. The initial preflight caught an ordering error at that change. The case preserves one missing station-month.

Python 3.12.14 and MCP SDK 1.30.0 reproduced the [187-call suite](cases/environmental-noise/evidence/stdio.json) including ten expected errors and recovery. A separate caller checked 34,224 station comparisons against the municipal CSV and four synthetic energy averages. This is monitoring and interval arithmetic only. NoiseModelling, source attribution, calibration, host trials and independent qualification remain outside the result.

## Did the four Konstanz sites reach their peaks together? · 17 December 2026

The [electric load comparison](cases/electric-load/README.md) uses September 2016 grid imports from Open Power System Data and CoSSMic. Among 640 common hours, the highest simultaneous mean was 282.870 kW and the separate maxima summed to 306.264 kW. Including 80 differences affected by interpolation markers changes the latter to 310.514 kW. No shared feeder, capacity or savings is inferred.

Python 3.12.14, pandapower 3.5.6, OpenDSSDirect.py 0.9.4 and MCP SDK 1.30.0 reproduced 2,880 values per binding. The [stdio check](cases/electric-load/evidence/stdio.json) covers 78 calls including nine expected errors and recovery. A separate client checked 22 summaries and 660 daily profiles against decimal differences of the original counters, including nulls at excluded hours. This verifies the profile arithmetic. No power flow, calibration, host-agent trial or independent review was performed.

## What happens to heating when office lighting falls? · 17 December 2026

The [Chicago reference office](cases/building-energy/README.md) tests weekday lighting at 90%, 75%, 60% and 45% of installed power during the 08:00 to 17:00 period. At 60%, annual electricity falls by 4,047.05 kWh and gas input rises by 1,202.14 kWh relative to 90%. Each alternative changes 2,268 hourly lighting values. These are typical-year simulations of a reference building.

EnergyPlus version 25.2.0, Python 3.12.14 and MCP SDK 1.30.0 passed the [native and stdio comparison](cases/building-energy/evidence/stdio.json) for all 48 monthly peak days. The initial Linux image needed libX11.so.6. Each completed run had zero severe errors and 315 to 352 warnings, including low-temperature coil operation and possible frost. The [local cross-check](cases/building-energy/evidence/cross-check.json) matched hourly meter records to 245,280 SQLite values. Both SQLite completion flags nevertheless reported FALSE. That discrepancy remains open. The native end markers reported success. No calibration, host-agent evaluation or independent qualification is implied.

## Which Metro stops overlap a selected historical shaking intensity? · 17 December 2026

The [Valley of Mexico overlay](cases/shaking-exposure/README.md) matches 195 line-stop records from a 2026 SEMOVI resource with the USGS ShakeMap Atlas for 19 September 2017. At a descriptive MMI cutoff of 7, 18 matched or exceeded it, including 11 of 20 on line 12. The enclosing node range straddled that cutoff in 21 cases. All records were covered. Transfers count separately by line. This cannot establish damage, safety or event-day operations.

Python 3.12.14 and MCP SDK 1.30.0 passed [31 stdio calls](cases/shaking-exposure/evidence/stdio.json) including eight expected errors and recovery. A separate local client checked all 7,735 nodes against the original XML, 195 stop identifiers and labels against the SEMOVI shapefile table and 21 cutoffs. An initial test expected no threshold crossing for two identical Tláhuac points at 7.4. The four original node values span 7.3 to 7.4, so the corrected assertion counts both. This is a computational check of the same sources. Engine qualification, calibration, host trials and independent review remain open.

## How much warmer was Merced than Pedregal at matched hours? · 17 December 2026

The [REDMET case](cases/urban-temperature/README.md) reads 125,319 reported 2024 air temperatures in the Mexico City network. Only 23 of 28 columns have readings. Eight entire rows are absent. In May, MER averaged 3.19 °C above PED in 416 matched hours across 21 days. The observed 10th to 90th percentile range was 2.4 to 4.0 °C. The 55.91% coverage limits interpretation.

Python 3.12.14, xlrd 2.0.2 and MCP SDK 1.30.0 passed the [98-call native and stdio comparison](cases/urban-temperature/evidence/stdio.json) including six expected errors and recovery. A separate Compose client checked pair counts, direction and mean differences against direct workbook calculations across all 378 station pairs and 12 months, including empty hours. The linked bulk directory returned HTTP 403. The annual file was available from the hourly publication. CI uses a [synthetic fixture](cases/urban-temperature/evidence/synthetic.json) because redistribution rights for the ZIP remain unconfirmed. Agent review, calibration, heat attribution and independent qualification are outside this result.

## Can a map for print and a 3D layer report the same shares? · 17 December 2026

The [vegetation atlas](cases/two-city-vegetation/atlas.md) adds `export_vegetation_atlas` and `vegetation_map_at_point`. Of 34 [Helsinki zones](cases/two-city-vegetation/evidence/helsinki/atlas-20261217.json), two fall below 20% mapped vegetation on valid land. In [Amsterdam](cases/two-city-vegetation/evidence/amsterdam/atlas-20261217.json) the count is 26 of 111. The corresponding tree-class counts are three and 39. Extrusions encode historical land shares. No physical heights are measured.

The two suites checked every SVG ring, KML geometry against original GDAL MCP conversion, colour and symbolic height for both metrics. The first Amsterdam verification failed on whitespace between SVG subpaths. The corrected reader splits and trims each ring before checking vertices. GeoPandas 1.1.1, Shapely 2.1.2, Rasterio 1.4.3 and FastMCP 2.12.3 passed 376 checks in Helsinki and 745 in Amsterdam across 26 tools per city. All 27 synthetic contracts and 69 original server regressions passed. Viewer-specific display, agent evaluation of the additions and independent qualification remain open.

## Where does developed land account for a larger share? · 17 December 2026

The [England land-use comparison](cases/england-land-use/README.md) uses the April 2022 DLUHC district tables. Manchester recorded 51.09% developed use against Birmingham's 41.42%, despite 5,184.73 fewer developed hectares. A separate 10 ha transfer from vacant to residential land in Manchester raises the residential share by 0.0865 percentage points under a fixed-area assumption. This is arithmetic only. Site availability and development feasibility remain unknown.

The [preparation receipt](cases/england-land-use/evidence/preparation.json) records 4,512 percentage checks against P400a and 123 paired dashes across 309 districts. The [stdio receipt](cases/england-land-use/evidence/stdio.json) records three tools, 181 calls including nine expected rejections, and successful recovery under Python 3.12.14 and MCP SDK 1.30.0. The initial bare dictionary annotation omitted structured output. Explicit string-keyed return types corrected it. An external stdio client also checked all published numerical shares within 0.000001 percentage points after rounding. These are checks against the same publication. There is no agent evaluation, calibration or independent qualification.

## How large is a block? · 16 December 2026

The [two block tools](cases/two-city-walking/blocks.md) run on the walking server. With no city data mounted, `block_shape_metrics` returned 11,517.03 m² and 429.47 m for the guide's synthetic rectangle. A second example checks the effect of a courtyard. A crossed square fails until the caller explicitly requests repair.

`walking_block_shapes` retained 281 complete street outlines in [Helsinki](cases/two-city-walking/evidence/helsinki/block-shapes-20261216.json) and 665 in [Amsterdam](cases/two-city-walking/evidence/amsterdam/block-shapes-20261216.json). These are exploratory planar faces within two central study disks. Road selection and grade separation can alter the result. Official block boundaries remain unverified.

Python 3.12.14, OSMnx 2.1.1, Shapely 2.2.0, pyproj 3.8.0, FastMCP 3.4.2 and MCP SDK 1.30.0 passed 122 checks in Helsinki and 121 in Amsterdam across 19 tools per city. All 62 offline regressions passed. Independent coordinate sums agree with the measurements on the same 946 faces. This tests arithmetic and protocol behavior. Agent evaluation of the additions and independent third-city qualification remain open.

## What land cover surrounds a point? · 16 December 2026

[`landcover_radius`](cases/two-city-vegetation/radius.md) compares two ways of selecting cells in 18 historical examples. At 24.922° E, 60.22° N, Helsinki, the centre rule found 5,323 tree-class cells inside a 500 m radius. Positive overlap included 5,447. Their share of valid land fell from 67.86% to 67.65% because the denominator also increased. This is boundary sensitivity on the same WorldCover 2021 grid.

The [replay](cases/two-city-vegetation/evidence/radius-replay-20261216.json) passed 358 checks in Helsinki and 727 in Amsterdam across 24 tools, plus 23 synthetic contracts and 69 original-server tests. The six largest examples also used the original GDAL MCP window extraction. No new host evaluation or independent qualification took place.

## Which districts overlap a study window? · 16 December 2026

[`query_district_window`](cases/two-city-vegetation/district-windows.md) found 29 districts in the central Amsterdam example and five in Helsinki. Both rectangles cover 12 km². The enclosing examples returned all 111 and 34 districts. Edge and exterior examples preserve uncovered area. No population is allocated to clipped polygons.

The native and stdio suites passed 304 checks in Helsinki and 673 in Amsterdam across 23 tools. Twenty synthetic contracts and 69 upstream tests passed. An extra projection round trip changed 20 Amsterdam centre clips by more than 0.01 m², with a maximum of 0.605 m². Clipping the same input on both paths passed at the original tolerance. No agent or independent qualification claims changed.

## Which service categories have points? · 16 December 2026

[`discover_service_data`](cases/helsinki-service-inventory/discovery.md) follows a Finnish open data catalogue entry to the locked Helsinki archive. Of 1,113 categories, 794 have direct registrations, 780 have usable points and 779 have district assignments. [Sixteen published counts](cases/helsinki-service-inventory/evidence/service-discovery-20261216.json) differ from direct membership. For Finnish-language pre-primary education the catalogue reports 465. The exact-ID inventory reproduces 260 registrations across all 34 districts. The publisher's counting rules remain unresolved.

The Helsinki replay passed 191 checks across 22 tools and 69 upstream tests. All 12 discovery pages matched a separate native scan. The test also verified refusal without the archive and recovery after restoration. This adds computational evidence only. No new host or independent evaluation took place.

## Which services fall inside a radius? · 16 December 2026

[`nearby_services`](cases/helsinki-service-inventory/nearby.md) returns two public libraries within 1,200 m of 24.94° E, 60.17° N. The upstream square query also includes a third library 1,541 m away. The [six stdio searches](cases/helsinki-service-inventory/evidence/nearby-20261216.json) matched native registry-point calculations, including an unassigned unit with two matching services.

The Helsinki inventory suite passed 145 checks across 21 tools and the original server passed 69 tests. The first run expected field names in three type errors. The protocol rejected all three inputs by type, so the checks now verify the actual type diagnostics. This replay measures straight-line distances only. Host and independent field evaluations remain open.

## How much vegetation is in one connected patch? · 16 December 2026

[`vegetation_patch_profile`](cases/two-city-vegetation/patches.md) groups the same mapped cells using shared edges alone or shared edges and corners. In Mellunkylä, the largest patch accounts for 51.02% or 92.65% of mapped vegetation respectively. The land share stays at 61.89%. Among the [34 Helsinki zones](cases/two-city-vegetation/evidence/helsinki/patches-20261216.csv) and [111 Amsterdam zones](cases/two-city-vegetation/evidence/amsterdam/patches-20261216.csv), 120 have a larger maximum patch when diagonal contact counts. No extra land or vegetation was added.

The [offline replay](cases/two-city-vegetation/evidence/patch-replay-20261216.json) used Rasterio 1.4.3 with GDAL 3.9.3, GeoPandas 1.1.1, Shapely 2.1.2, FastMCP 2.12.3 and MCP SDK 1.14.0. The [suite](urban_mcp_vegetation/checks.py) exercised 22 tools, resources and prompts in each city. It compared the service with a separate traversal of the cells inside each original polygon. Helsinki passed 270 checks and Amsterdam passed 621. Both retained the earlier baseline and sensitivity CSVs. All 17 synthetic contracts and 69 upstream regressions passed. Unknown IDs were rejected. Water, missing data, all-bare and diagonal cases are tested separately.

These results describe WorldCover 2021 within fixed boundaries. They cannot establish habitat connectivity or assign 2025 residents to patches. The previous host verdicts, including failed prose reviews, remain tied to the earlier 21 tools. There is no new agent evaluation, field validation or independent third-city review.

## Overflow at individual sewer nodes · 16 December 2026

[`swmm_overflow_screen`](cases/two-city-swmm/overflow.md) shows where an unchanged system total can hide differences in the two flooding reports. At [Odense](cases/two-city-swmm/evidence/odense/overflow-20261216.json) node `G70F030`, reported volume stays at 22 m³ and the peak rises from 15 to 20 L/s. Three rounded-zero listings disappear. [Utrecht](cases/two-city-swmm/evidence/utrecht/overflow-20261216.json) retains all 311 nodes in the denominator and has no listed rows. Neither model has a new crossing at 10 m³.

The [fresh replay](cases/two-city-swmm/evidence/overflow-replay-20261216.json) used EPA SWMM 5.2.4, PySWMM 2.2.0, swmm-toolkit 0.17.0, swmm-api 0.4.74 and MCP SDK 2.3.0. Both cities exercised 28 tools, eight resource families and the prompt. Odense passed 195 checks and Utrecht passed 179. The SDK results at 1, 10 and 23 m³ matched the separately parsed EPA text tables. Read-only stdio calls on earlier completed pairs also checked 22, 220 and 221 m³, invalid thresholds and mismatched runs. [Synthetic and archived cases](tests/test_swmm_overflow.py) cover new and lost crossings, ties, unlisted rows and reporting precision.

The Windows Python environment lacked the required time zone data and the first rain check stopped with `ZoneInfoNotFoundError`. The same check in the Linux runtime verified all 72 hourly inputs in both scenarios in both cities. The original 27-tool host observations retain their verdicts. There was no new agent assessment, calibration, surface flood simulation or independent third-city validation.

## Corridor outcomes by scheduled departure · 16 December 2026

[`sumo_departure_profile`](cases/two-city-sumo/departures.md) groups an existing comparison without running another simulation. In [Bologna](cases/two-city-sumo/evidence/bologna/departures-20261216.json), all 59 incomplete pairs fall in the last five minutes. The mean increase of 213.89 seconds in that interval covers 149 of 208 vehicles. In [Ingolstadt](cases/two-city-sumo/evidence/ingolstadt/departures-20261216.json), one completed pair with a teleport warning drops out of the first interval and two incomplete pairs drop out of the second. Each run retains 577 signal program warnings, 20 native teleports and two simulated collisions.

A read-only stdio replay against completed SUMO 1.28.0 runs used Python 3.12.14, MCP SDK 1.25.0 and Pydantic 2.12.5. It exercised both cities with intervals of 1, 5, 7, 10 and 30 minutes. Both rejected invalid intervals, an unsafe identifier and an unrelated baseline. The [tests](tests/test_sumo_departures.py) reconstruct the five-minute tables from the November CSVs and exercise empty intervals, arrival exclusions, boundaries and changed metrics. The [full suite](urban_mcp_sumo/checks.py) also checks the new tool against freshly simulated vehicle records.

This fourteenth tool has separate protocol evidence. No new agent evaluation, field observation or calibration was performed. The historical host records retain their original scope.

## Pedestrian count planning and interval summaries · 16 December 2026

[Two walking tools](cases/two-city-walking/pedestrian-counts.md) address different municipal questions. With a budget of three candidate links, `walking_count_sites` covers 22 of 45 eligible school-object routes in [Helsinki](cases/two-city-walking/evidence/helsinki/count-sites-20261216.json) and 9 of 22 in [Amsterdam](cases/two-city-walking/evidence/amsterdam/count-sites-20261216.json). The counts come from modeled routes in central areas. No observed flow is available at these sites. The separate `walking_passage_summary` example records 18 synthetic crossings in 45 minutes of observation. Missing time leaves the full-hour total unknown.

The first Helsinki replay lost the stdio server during GraphML export after both new tools had passed. Docker recorded an out-of-memory event in that 3 GiB container. The [verifier](urban_mcp_walking/checks.py) now releases its own graph before the server serializes the export. After server shutdown it verifies and reloads the original graph and checks the receipt, node IDs, keyed edges and lengths against the exported file. The container limit and original solver remain unchanged.

Python 3.12.14, OSMnx 2.1.1, NetworkX 3.7, FastMCP 3.4.2 and MCP SDK 1.30.0 passed 110 checks in Helsinki and 109 in Amsterdam across 17 tools in each city. All 58 walking regressions and the [seven new synthetic tests](tests/test_walking_counts.py) passed. A [schema probe](cases/two-city-walking/evidence/passanten-schema-20261216.json) verified the shape of one hourly response. No Amsterdam sensor series was imported. The original host evidence excludes these two tools. Calibration, field validation and independent third-city reproduction remain open.

## Helsinki district assignment audit · 16 December 2026

[`audit_district_assignments`](cases/helsinki-service-inventory/district-audit.md) explains a gap in the registry totals. Of 12,455 units, 32 lacked a usable point. The remaining 12,423 included 12,397 in a unique district and 26 outside the supplied polygons. No point lay on an exact edge or inside multiple districts. The [independent predicate](urban_mcp_case/district_audit.py) agreed with every prepared assignment. The spatial join uses EPSG:4326. The [source review](docs/data/acquisition-review.md) now distinguishes it from the EPSG:3067 metric derivatives.

The [six selections](cases/helsinki-service-inventory/evidence/district-audit-20261216.json) matched the GEOS membership digests and all 34 district counts per call. Python 3.12.14, GeoPandas 1.1.1, Shapely 2.1.2, GEOS 3.13.1, FastMCP 2.12.3 and MCP 1.14.0 reproduced the [locked snapshot](cases/helsinki-service-inventory/snapshot.lock.json). The native and stdio suite passed 118 checks across 20 tools, including expected rejections for missing data, unknown IDs, excess IDs and a string ID. All 69 original server tests passed. A separate Windows Node.js 24.13.0 client matched both original inventory tables.

The [boundary fixtures](tests/test_district_audit.py) are synthetic. The original host evidence covers the earlier inventory task. No host evaluated the new diagnostic. Computational agreement cannot establish field accuracy, calibration or independent third-city qualification.

## Hello SUMO input check and four host exercises · 16 December 2026

Before a transport analyst runs a simulation, [`check_sumo_hello_inputs`](cases/sumo-reference-hello/trip.md#check-the-inputs) checks the six synthetic files and reports the required units. The [stdio rehearsal](cases/sumo-reference-hello/evidence/handoff-20261216.json) exercised the same blind task setup with MCP SDK 1.25.0 and SUMO 1.28.0. One trip reproduced the original model results. Missing demand and a CSV with departures in minutes stopped before simulation. A separate real connection attempt reached the original solver with a missing configuration. Its error text became an explicit MCP error with no output XML. All four sessions released their processes and scratch files.

A Windows protocol client also used the four generated configurations. Deliberate attempts to run despite the two input blockers failed before simulation. The input status remained unchanged on retry. The original Pydantic warning about the lifespan annotation persists.

The [operator guide](cases/sumo-reference-hello/handoff.md) separates task, skill, local client and observation records. No model or independent host participated in these protocol checks. Host version, skill loading, artifact recovery and factual answer review remain open under [#7](https://github.com/polisplexity/urban-mcp/issues/7). The synthetic example cannot qualify a municipality or establish calibration.

## Hello SUMO trip through MCP · 16 December 2026

The [trip tool](cases/sumo-reference-hello/trip.md) lets a transport analyst test the path from MCP to SUMO and back before supplying municipal data. The [result](cases/sumo-reference-hello/evidence/trip-20261216.json) matches the full normalized native record. The synthetic vehicle departed at 1 s, arrived at 50 s and travelled 496 m. XRDS SUMO-MCP-Server 0.1.0 at `6b62a25` ran the original control and query operations over stdio with MCP SDK 1.25.0, TraCI and Eclipse SUMO 1.28.0. The client reads the completed XML for trip measurements missing from those responses.

The raw server printed an unframed retry line and failed to exit within eight seconds after stdin closed. The XML matched despite that lifecycle failure. The tested client redirects TraCI messages to stderr, uses SDK shutdown and checks the actual processes. The original server returns a missing-configuration error as text with `isError=false`. It produced no result XML. The Pydantic lifespan warning persists.

Cancelling a first implementation during connection left a solver in the private container. The process guard stopped the service. The revised implementation allows disconnect to finish. The [verifier](cases/sumo-reference-hello/verify_trip.py) cancels after connection and checks that the step is skipped, the processes exit and scratch storage is empty. A subsequent trip succeeds. An unsupported vehicle returns an MCP error and a retry matches the first result. The Windows stdio client also received matching responses to two overlapping valid requests.

This is a synthetic protocol test. [Agent handoff](https://github.com/polisplexity/urban-mcp/issues/7), calibration and [independent municipal qualification](docs/product-qualification.md) remain separate.

## Hello SUMO native simulation · 16 December 2026

The [replay command](cases/sumo-reference-hello/README.md#run-the-native-trip) lets a transport analyst check a local SUMO installation against a known trip before attempting municipal work. The [receipt](cases/sumo-reference-hello/evidence/native-20261216.json) records the Linux amd64 image ID, Eclipse SUMO 1.28.0 executable hash and the exact settings from the route inspector. With seed 37, `veh0` left at 1 s and arrived at 50 s after 496 m. Both runs ended at simulation second 10,000 with one completed trip, no collisions and no teleports.

Between successful runs, SUMO rejected a missing configuration with exit code 1 and produced no XML. Each isolated container exited and was removed. A local timeout probe also stopped and removed a sleeping process after a two-second deadline. The [offline tests](tests/test_hello_native.py) reject unfinished or removed vehicles, duplicate rows, unexpected counts, incidents and an incomplete clock. The inspector still emits a Pydantic warning for the lifespan annotation. Its reviewed response was unchanged.

This result applies only to the synthetic tutorial. It supplies the native comparison for [#6](https://github.com/polisplexity/urban-mcp/issues/6). MCP execution, agent use, traffic calibration and [independent third-city review](docs/product-qualification.md) require separate evidence.

## Hello SUMO route inspection · 16 December 2026

The [read-only stdio tool](cases/sumo-reference-hello/binding.md) uses sumolib 1.28.0 to check the vehicle's planned path before a traffic experiment. It reported 501 m across two external lanes and a separate 0.1 m internal connector. The [receipt](cases/sumo-reference-hello/evidence/binding-20261216.json) includes settings parsed by SUMO, schemas from the original server and the proposed control sequence. The synthetic inspection runs separately from the municipal profiles.

The first implementation returned text only. Declaring a typed dictionary exposed structured output. The final test matched both payloads to the direct inspection, rejected an unknown vehicle and recovered on the next call. A Windows client also used the [Docker stdio configuration](cases/sumo-reference-hello/mcp.json) successfully. The original server returned an unsupported-action message without setting the MCP error flag. A Pydantic settings warning about the lifespan annotation appeared on stderr during initialization. No simulation, arrival measurement, new agent run or independent qualification is claimed.

## Hello SUMO input review · 16 December 2026

The [six-file review](cases/sumo-reference-hello/README.md) checks whether the synthetic vehicle, route and construction files agree with the prebuilt network at Eclipse SUMO revision `9a562c33fc452272ccd1fe5790632ae4e5ba7dc3`. The [receipt](cases/sumo-reference-hello/evidence/asset-review.json) records the upstream EPL-2.0 basis, individual digests, Git object IDs and the verified file references. A fresh fetch and offline checks of both the original cache and a fresh copy returned the same JSON.

In isolated XML checks on revision `ec5f1a4`, removing the route file declaration, naming the demand file as the network, referencing an absent route, reversing its edges and changing a construction endpoint all went undetected. The revised [checker](tools/reference_case.py) rejected each altered copy. These tests isolate the XML checks from the byte checks, which already rejected modified assets. The [regressions](tests/test_hello_assets.py) also exercise missing inputs, corrupt files and changed origins.

No Hello simulation or agent session took place. A single scheduled vehicle provides no municipal demand estimate. The [two historical city experiments](cases/two-city-sumo/README.md) retain their own evidence and limitations. Independent third-city qualification remains pending.

## Municipal source checks · 16 December 2026

The [acquisition review](docs/data/acquisition-review.md) traces the population behind Helsinki's district rates. On revision `7859fcc`, changing the saved year to 2024 and recomputing its file digest in a temporary copy left the 2025 response eligible for activation. The revised [checks](tests/test_harvesting.py) rejected that copy and accepted the original archive. The archive and the historical evidence retain their original bytes.

An offline replay of snapshot `20261110T112344Z-500b5c` used Python 3.12.14, FastMCP 2.12.3 and MCP 1.14.0. All 100 native and MCP checks across 19 tools and 69 original GDAL-MCP tests passed. The Windows [Node.js client](cases/helsinki-service-inventory/client-reproduction.md) on v24.13.0 matched both native tables across 34 districts, with 46 library and 23 health-station points. The [registry tests](tests/test_admission.py) checked the nine municipal package references and receipt digests. No live refresh, new agent session or independent qualification took place.

## Helsinki inventory selection rules · 16 December 2026

The [RFC 0001 review](docs/rfcs/0001-inventory-operation.md) traces one operation from the locked sources through preparation, native execution, MCP and the archived hosts. With no service filter, the inventory selected 12,423 points. A library query needs an explicit category to obtain the 46 relevant records. The [preview](tools/plan_inventory.py) uses status from the selected workspace and never executes the proposed call.

The [replay](cases/helsinki-service-inventory/evidence/operation-20261216.json) passed 100 native and protocol checks and 69 original-server tests. Omitting the filter, sending null and sending an empty array produced identical district CSVs. The server accepted 100 distinct IDs with one repeated entry and rejected 101 distinct IDs. The control groups have no new municipal interpretation. The earlier host verdicts and independent review remain unchanged.

## Helsinki inventory from a Windows client · 16 December 2026

The [review of issue #36](cases/helsinki-service-inventory/client-reproduction.md) found that all four archived host CSV excerpts end before the last district. The [new Node.js client](tools/check_inventory_client.mjs) outside Docker received both complete tables from a Linux server. Each contained 34 districts and 1,143 bytes. They matched their native and published counterparts, including 46 library records and 23 health-station records.

The [Windows receipt](cases/helsinki-service-inventory/evidence/node-client-20261216.json) covers six municipal tools and two expected errors. The separate Python suite passed 86 checks across 19 tools, resources and prompts, plus 69 original-server regressions. No new agent session was run. Community reproduction and independent product qualification remain open.

## Walking distances and library admission · 16 December 2026

The [review of issue #34](cases/two-city-walking/review-20261216.md) traced the two school-to-library experiments to the archived Overpass responses. The Helsinki facility data carry an OSM base timestamp 109 days earlier than the network, despite both downloads taking place on 10 November. Amsterdam's two timestamps differ by four minutes and one second.

The [Helsinki table](cases/two-city-walking/evidence/library-review-20261216/helsinki.csv) shows 41 of 45 within-limit baseline origins selecting a destination without an access tag. In [Amsterdam](cases/two-city-walking/evidence/library-review-20261216/amsterdam.csv) all 22 did. No visitor eligibility was inferred. Both historical suites passed again with 100 and 99 checks respectively. The [offline checker](tools/check_walking_access.py) and [tests](tests/test_walking_access.py) preserve the denominator, original destinations and source dates. The historical host verdicts and pending independent qualification are unchanged.

## Helsinki inventory evidence and district rankings · 16 December 2026

The [review of issue #33](cases/helsinki-service-inventory/review-20261216.md) checked the implementation merged in [PR #37](https://github.com/polisplexity/urban-mcp/pull/37) against the published task. Both historical hosts produced matching CSVs. The archived Hermes answer misranked the third lowest positive library rate. Lauttasaari ranks third and Mellunkylä seventh. The new [evidence tests](tests/test_inventory_evidence.py) verify the original hashes, all 68 service rows, ties and rankings.

Status previously reported usable preparations after six deliberate changes. The updated checks rejected all six and recovered after restoration. The [local replay](cases/helsinki-service-inventory/evidence/review-20261216.json) passed 86 checks across the same 19 tools and 69 original-server regressions. A second initial city, an independent third-city operator and accepted evidence are still required. No new agent observation or human approval is claimed.

## Checking hourly rain before comparing drainage scenarios · 16 December 2026

An unchanged storm total can hide a change in rainfall timing. For [issue #46](https://github.com/polisplexity/urban-mcp/issues/46), the [offline check](tools/check_swmm_rain.py) compared the original gauge assignments and every retained hourly depth with both prepared SWMM inputs. The [operator guide](docs/tasks/swmm-third-city.md) explains how to repeat it without starting a simulation.

The [results](cases/two-city-swmm/evidence/rain-binding-20261216.json) cover 72 hours per input. Odense matched 31.0 mm across two gauges and 713 subcatchments. Utrecht matched 23.025 mm across three gauges and 311 subcatchments, including nine traces with a combined uncertainty of ±0.225 mm from midpoint substitution. All six altered copies were rejected, including a reassignment made in both models and a swap of two hourly depths that preserved the total. The [synthetic tests](tests/test_swmm_rain.py) also cover missing values, clock changes and recovery.

The original models, rainfall records and host verdicts are unchanged. A match cannot establish local rainfall coverage, calibration, forecast skill or independent third-city acceptance.

## Checking a proposed SUMO case against its publisher configuration · 16 December 2026

[Issue #44](https://github.com/polisplexity/urban-mcp/issues/44) requires a municipality to preserve the original route order and signal programs. Matching file hashes alone cannot reveal an omitted signal program in a proposed recipe. The [offline checker](tools/check_sumo_binding.py) compares a separate local proposal with its original SUMO configuration before simulation. The [third-city guide](docs/tasks/sumo-third-city.md) explains the accepted layouts and review boundaries.

The [file checks](cases/two-city-sumo/evidence/source-binding-20261216.json) passed on 10 Bologna and 7 Ingolstadt assets with their original bytes. Six deliberately changed proposals failed with the same input trees. Reversing Bologna's route or additional-file order failed. In Ingolstadt, omitting the WAUT program, changing the teleport setting, changing the step or extending the cohort past the departure window each failed. Ten [synthetic tests](tests/test_sumo_binding.py) also covered missing files, tampering, recovery and duplicate declarations. These checks leave the model inputs, traffic engine and prior host observations unchanged. Provenance, rights, field validation and independent third-city acceptance require separate review.

## Checking an exported walking network after server shutdown · 16 December 2026

During preparation for [issue #41](https://github.com/polisplexity/urban-mcp/issues/41), a Helsinki verification ran out of memory while parsing the exported GraphML. The bytes matched the input and a retry passed. To preserve the full check within the existing container budget, the [verifier](urban_mcp_walking/checks.py) releases the temporary closure graph and waits for the MCP server to exit before reading the export. A stale receipt stops the reload. The topology check compares counts and membership for all nodes and directed keyed edges, plus every edge length, without allocating two full edge sets.

In [one local comparison](cases/two-city-walking/evidence/graphml-reload-20261216.json) using the same Helsinki inputs, image and 3 GiB limit, container memory in use immediately before reloading fell from 2,883 to 1,165 MiB. Immediately after loading, the readings were 3,072 and 2,031 MiB. These are cgroup `memory.current` samples rounded to MiB. Both runs used swap and reached approximately 3 GiB at peak. This measures the reload phase only. Larger networks and systems without swap remain untested.

The revised verifier passed 100 checks in Helsinki and 99 in Amsterdam, including all 15 tools in each city. The baseline and closure CSVs, baseline maps and exported graphs matched the preceding successful runs byte for byte. All 58 offline walking tests passed, including [three regressions](urban_mcp_walking/test_runtime.py) covering valid exports, stale receipts and altered graph data. The municipal scope and independent review requirements are unchanged.

## Selecting a school whose route uses the proposed closure link · 16 December 2026

For [issue #41](https://github.com/polisplexity/urban-mcp/issues/41), the first routed row in an access table can describe a school that never uses the selected link. The [native verifier](urban_mcp_walking/checks.py) now selects a baseline user from the exported route edges and looks up its routed destination. The original Helsinki and Amsterdam subjects remain fixed. Outside those two cases the smallest matching origin ID in lexical order is reproducible across file order, link direction and parallel keys.

Six transfer tests and 49 contract and runtime tests passed offline. The new [regressions](urban_mcp_walking/test_runtime.py) cover reordered rows and paths, reversed edges, nonzero keys, missing evidence and preservation of the pinned subject. Replaying the generic selection on both historical exports matched the first sorted ID among the comparison's link users. Both closed networks correctly failed the same selection. This checks the diagnostic rule only. Independent third-city data, execution and acceptance remain pending.

## Walking transfer before city acquisition · 16 December 2026

[PR #47](https://github.com/polisplexity/urban-mcp/pull/47) integrated the development candidate at `298baf0`. The [third-city guide](docs/tasks/walking-third-city.md) explains how to check school-to-library access before attempting an independent reproduction. The [walking workflow](.github/workflows/walking.yml) now runs the transfer module before restoring either historical snapshot. In separate offline containers with Python 3.12.14 and the walking dependencies from the local review, all six transfer tests and 46 contract and runtime tests passed. The synthetic study includes an unreachable school, missing or changed inputs and full native versus MCP artifact comparisons. No new city data or host observations were used for these tests. [Issue #41](https://github.com/polisplexity/urban-mcp/issues/41) remains open for independent reproduction and review.

## Candidate review · 16 December 2026 · local development

Can a reviewer reproduce the historical results and distinguish a longer walk from a lost route in a separate study? The [review guide](docs/local-candidate-review.md) describes the uncommitted changes over `31e553e`, approved input layout, offline commands, checks by case and unresolved external requirements. The earlier 84/83 walking, 110/131 vegetation and 176/160 drainage counts belong to the November implementations.

Nine fresh city runs passed 1,102 checks across five capabilities. The checks include expected rejections and paged reads. All 95 historical tool definitions, the resource and prompt lists and the negotiated protocol versions matched the base implementation in separate stdio sessions on the same runtimes. The city tests also exercised the tools with the historical inputs. The comparison uses distinct tool names because the walking and vegetation logs record repeated calls, including pagination. The original recipe and snapshot locks stayed unchanged. The local profiles used Python 3.12.14 with read-only code and input mounts, networking disabled and separate output directories.

| Profile | Cities in test order | City checks | Tools | Static resources + templates | Prompts |
|---|---|---:|---:|---:|---:|
| Inventory | Helsinki | 80 | 19 | 2 + 16 | 4 |
| Walking | Helsinki, Amsterdam | 100, 99 | 15 | 1 + 2 | 1 |
| Vegetation | Helsinki, Amsterdam | 131, 173 | 21 | 1 + 18 | 4 |
| SUMO | Ingolstadt, Bologna | 83, 90 | 13 | 1 + 2 | 1 |
| SWMM | Odense, Utrecht | 181, 165 | 27 | 2 + 6 | 1 |

The [separate walking profiles](cases/two-city-walking/local-study.md) also blocked a study with missing inputs. The synthetic grid produced 12 matching files in independent CLI and stdio folders. At 701 characters per page, the client verified 53 pages, including full lengths, cursors and hashes. Seven calls were deliberately rejected. An initial review script assumed a returned offset field that the contract does not provide. The corrected reader retained the request offset and checked every slice against the file. The protocol stayed unchanged.

Additional checks passed in the matching images. Walking ran 52 tests, vegetation 14 contracts, SUMO 12 contracts and SWMM 15 contracts. The original GDAL suite passed 69 tests in each of the inventory and vegetation profiles. All 22 original PySWMM MCP tests passed. Isolated upstream probes and the historical failure records remain distinct from full server tests. Ingolstadt used the documented longer wall-clock allowance. Neither default-budget failure was discarded.

The review preserved the original observations and their narrative limitations. No new host or human review was performed. The candidate still requires a published, pinned source for independent reproduction, permitted data from a different municipality, both hosts and a reviewed public submission. Inventory first needs a second initial city. Field validation, calibration, forecast use and final-product qualification remain outside this evidence.

## SWMM node overflow and balance checks · 2026-12-16 local development

Which model nodes newly reach 10 m³ of displayed overflow when one conduit retains 75% of its diameter? Neither study showed a new crossing. In Bellinge, three fewer nodes appeared in the flooding table. All three had displayed zero volume in the baseline. The [paired result guide](cases/two-city-swmm/README.md#read-a-paired-result) explains the inclusive threshold, listed zeros, rounding and system loss.

| Network and synthetic restriction | Regional rain over 72 hours | Nodes | Listed, baseline → reduced | Listed zeros | At least 10 m³ | Sum of node volumes | System loss |
|---|---:|---:|---:|---:|---:|---:|---:|
| Odense, Bellinge · `G75F65Y_G75S541_l1` 104 → 78 mm | 31.000 mm | 1,020 | 17 → 14 | 12 → 9 | 2 → 2 | 245 → 245 m³ | 245 → 245 m³ |
| Utrecht, Tuindorp · `c_906791` 300 → 225 mm | 23.025 ± 0.225 mm | 311 | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 m³ | 0 → 0 m³ |

Both Bellinge runs reported 22 m³ at `G70F030` and 220 m³ at `G70F100`. Ponding is enabled in Bellinge and disabled in Tuindorp. The model settings and all 13 documented zero-area corrections in Tuindorp were retained. An additional calculation from the locked station data matched all 144 interval starts, depths and trace flags. The wet days were 12 August 2018 at DMI 06120 and 25 August 2018 at KNMI 260. Nine KNMI trace hours contribute the stated uncertainty. Missing observations remain distinct from zero.

The pre-close balances agreed with EPA reports to within 0.00051 percentage points. Bellinge printed runoff −0.003% and routing +0.322% → +0.323%. Each run retained ten WARNING 04, one WARNING 10 and four WARNING 02 lines. Tuindorp printed runoff −0.098% and routing −0.134% with sixteen WARNING 04 lines per run. Continuity errors are separate from warning counts.

In synthetic copies of saved Odense runs, the earlier [comparison](urban_mcp_swmm/engine.py) accepted 15 of 16 inconsistent inputs. A summary could report 999 qualifying nodes and override a table showing two. The revised checks rejected all 16 before writing a comparison and preserved the valid control. [Synthetic regressions](urban_mcp_swmm/test_contracts.py) cover 9 → 10 and 10 → 9 m³, listed and unlisted zeros, inconsistent totals, duplicate IDs, invalid observations and lifecycle boundaries. The initial repository check also exposed a direct comparison of changed code with November fingerprints. [Separate checks](tests/test_swmm_evidence.py) now bind historical runs to the integration record and the current sources to fresh results. Original receipts remain intact.

The [December receipt](cases/two-city-swmm/evidence/local-replay-20261216.json) covers local changes over `31e553e`, Python 3.12.14, EPA SWMM 5.2.4, PySWMM 2.2.0, swmm-toolkit 0.17.0, swmm-api 0.4.74 and MCP 2.3.0. The offline replay used read-only sources, two workers at most and the existing Linux watcher, pre-close balance capture and state-lock adaptations. The [city suites](urban_mcp_swmm/checks.py) passed 181/165 checks over the original EPA CLI and stdio MCP, 27 tools, eight resource families and the prompt. All 12 CSVs and four native binary output hashes matched archived results. The 15 contracts, 22 original tests and seven isolated upstream probes passed. The probes exercise selected methods only.

The four November [host observations](cases/two-city-swmm/evidence/agents.json) were rechecked from storage. All 46 pages across 32 files, structured numerical claims and pre-close session reads agreed with the archived reviews. Each trace passed 33 query checks against fresh EPA output. Both full Hermes tasks omitted live subcatchment runoff. The [separate supplements](cases/two-city-swmm/evidence/live-observations.json) each passed eight checks against direct PySWMM. The [existing prose verdicts](cases/two-city-swmm/evidence/narrative-review.json) accept both Codex answers and reject both Hermes answers for factual and length problems. No agents were run again. These results support computational reproduction of two historical neighbourhood models only. Regional hourly rain, the warm-up convention and a single hypothetical diameter change cannot establish calibration, present conditions, forecasts or independent third-city acceptance.

## SUMO arrival times, exclusions and native diagnostics · 2026-12-16 local development

How much of a simulated corridor delay occurs before a vehicle enters the network? The [new reports](cases/two-city-sumo/README.md#read-the-scenario-and-paired-reports) show scheduled and completed counts, insertion delay, in-network duration, missing outcomes and native warnings. The works directory also contains `comparison.md` after comparison. All three reports per city matched between native execution and paged stdio reads.

Changing a single insertion delay in a copy of the Ingolstadt cohort previously changed the paired mean insertion delay from 0.007886 s to 31.552871 s without affecting the arrival difference. The [comparison](urban_mcp_sumo/engine.py) rejected two of seven invalid copies before the change and all seven afterwards. New checks cover duplicate IDs, schedules, timing identities, teleport flags and summary counts. Separate fixtures confirmed that zero eligible pairs leave means unavailable and differences of exactly ±30 s do not cross the strict thresholds. These are synthetic tests.

| Study | Scheduled vehicles | Corridor cohort | Without two arrivals | Completed pairs excluded for teleport | Eligible pairs | Mean change from scheduled departure to arrival | In-network component | Insertion component |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Bologna Acosta | 8,772 | 1,348 | 59 | 0 | 1,289 | +126.994569 s | +101.621412 s | +25.373157 s |
| Ingolstadt | 6,492 | 320 | 2 | 1 | 317 | +15.272082 s | +15.264196 s | +0.007886 s |

The [local replay receipt](cases/two-city-sumo/evidence/local-replay-20261216.json) covers an uncommitted checkout based on `31e553e`, Python 3.12.14, SUMO, TraCI and sumolib 1.28.0, MCP SDK 1.25.0 and Pydantic 2.12.5. The [full checks](urban_mcp_sumo/checks.py) passed 90 in Bologna and 83 in Ingolstadt across all 13 tools, three resource families and the prompt. All 12 [synthetic tests](urban_mcp_sumo/test_contracts.py) passed. Seven isolated original-method checks matched the [archived audit](cases/two-city-sumo/evidence/upstream-audit.json) using local copies verified by hash. The network was disabled. The scripts used seed 37, preserved the publisher's vehicle definitions, signal program order, processing and model clocks, and matched ten CSVs, two maps and four native warning logs byte for byte.

Two Ingolstadt attempts exceeded the standard 300 s native budget, one in the works scenario and one in the baseline. The second attempt also failed to copy temporary output metadata. Both attempts were excluded. A fresh run used the explicit 600 s native and 720 s scenario-call limits. Bologna used 300 s and 420 s. The extended result provides no assurance that Ingolstadt will finish within the standard limits on this device.

The initial repository test correctly detected different source bytes from November. The [source checks](tests/test_sumo_evidence.py) now bind the archived runs to their [integration record](docs/integration/2026-11-10-sumo-main.json) and this working tree to the new replay. The six archived runtime files were also verified against local Git commit `a3f857c`. Historical receipts remain unchanged.

Each Ingolstadt run still recorded 577 signal-program warnings, 20 teleport events and two collisions. Emergency stops changed from 222 to 227 and emergency braking events from 341 to 364. Bologna recorded zero in these categories. In a separate check of the four historical host traces, 46 complete pages, launch source, task bytes, artifacts and structured claims matched November. The [archived narrative reviews](cases/two-city-sumo/evidence/narrative-review.json) accepted both Codex briefs and rejected both Hermes briefs for factual and length issues. No host was rerun. The [study limits](cases/two-city-sumo/findings.md) remain in force. This is computational reproduction without fresh field validation, revalidated calibration, forecast admission or independent third-city acceptance.

## Population coverage in inventory and vegetation · 2026-12-16 local development

Can a municipal reviewer identify which records enter a district rate or a population sum? The local working tree based on `31e553e` used the locked November inputs in fresh offline workspaces. Both existing images ran the checkout mounted read-only, with Python 3.12.14, GeoPandas 1.1.1, Shapely 2.1.2, Rasterio 1.4.3, NumPy 2.3.3, pandas 2.3.3, pyproj 3.7.2, FastMCP 2.12.3 and MCP SDK 1.14.0. The public tool schemas matched the historical receipts.

### Helsinki inventory

In synthetic copies a missing municipal population caused an arithmetic error after seven prepared files had been written. Boolean counts were accepted and a missing district count produced an identifier error. The [population reader](urban_mcp_case/sources.py) now rejects these cases before writing assets. The [tests](tests/test_harvesting.py) also distinguish a published zero, a wrong year and repeated positions. The [inventory checks](urban_mcp_case/mcp_check.py) passed 80 checks across 19 tools and the original server passed 69 regressions.

An additional local calculation using Shapely point containment on the raw polygons reproduced each assignment and all 102 district rows across the three selections. Of 12,455 records, 32 lacked usable points, 12,397 had a unique district and 26 valid points remained unmatched. Both category CSVs matched the [original native and host hashes](cases/helsinki-service-inventory/evidence/reproduction.json). All 46 library and 23 health-station points were assigned. The 13,682 difference between published municipal and district populations is a statistical residual. These data describe [registered locations](cases/helsinki-service-inventory/README.md#reconcile-the-district-rows) and cannot establish service access.

### Historical vegetation

Two adjacent thresholds previously displayed as 26% while flagging 39 and 40 Amsterdam zones. The [report](urban_mcp_vegetation/engine.py) now preserves threshold precision, population coverage and the exact reference date. At the fraction 4,247 / 16,297, Groot water is excluded by equality. At the next larger floating-point threshold it enters the low set. The known population stays at 334,555 because the zone's population is unknown. At 40% the sum covers 64 of 65 zones.

| WorldCover 2021 study | Population date | Below 20% · zones and known residents | Below 40% · zones and known residents | Vegetation / valid land | Vegetation / all valid pixels |
|---|---|---|---|---:|---:|
| Helsinki | 2025-12-31 | 2 of 34 · 51,906 | 6 of 34 · 144,068 | 65.476258% | 19.662639% |
| Amsterdam | 2025-01-01 | 26 of 111 · 217,945 | 65 of 111 · 557,965 | 55.081371% | 44.501542% |

The [expanded suites](urban_mcp_vegetation/checks.py) passed 131 and 173 checks respectively across all 21 tools. Both thresholds were checked through complete paged summaries, CSVs and reports. Eight numerical CSVs and two maps matched the archived bytes. All 14 [synthetic tests](urban_mcp_vegetation/test_contracts.py) and 69 original-server regressions passed. The [synthetic upstream audit](cases/two-city-vegetation/upstream-audit.md) reproduced the recorded limitations in reprojection, partial windows and simplification. The profile retains its restrictions.

Separately, 18 archived CSV pages across four November host runs matched the original artifacts. The source and task hashes, bounded responses, comparisons and structured claims agreed. The [original prose reviews](cases/two-city-vegetation/evidence/narrative-review.json) still apply. Codex met the Helsinki brief and exceeded the Amsterdam length limit. Both Hermes briefs exceeded the limit and failed factual review. No host was rerun. New datasets require their own rights, preparation and observations under the [inventory](cases/helsinki-service-inventory/README.md) and [vegetation](cases/two-city-vegetation/README.md#extend-the-case-openly) guides. These local checks provide no field validation, calibration or [independent third-city acceptance](docs/product-qualification.md).

## Walking reports and maps · 2026-12-16 local development

Can a municipal reviewer trace a coverage change back to individual school records? Earlier closure reports listed no school IDs. The [report generator](urban_mcp_walking/report.py) now shows distances, library IDs, access uncertainty and status for each origin. The [engine](urban_mcp_walking/engine.py) solves the open graph again for each closure with the same inputs. The reported detours use unrounded totals. A new library is counted only when both runs have a route. The report keeps rejected and disconnected origins in the denominator.

In the [synthetic transfer test](cases/two-city-walking/local-study.md), one closure left two of three schools covered and one unreachable. The earlier singular wording error is fixed. That school has no new library and no numeric detour. Another closure left one covered and two beyond the limit, both still routed. In isolated CLI and stdio workspaces, 53 pages reconstructed all 12 artifacts across those three runs byte for byte. These are invented inputs under the MIT license.

The [historical checks](urban_mcp_walking/checks.py) independently reconstruct the displayed rows from CSV exports and access tags. A deliberately contradictory summary must fail before a map is written. The [runtime tests](urban_mcp_walking/test_runtime.py) cover presentation rounding at the threshold, an equal-distance library switch, repeated names, unknown access and disconnection. The [reading guide](cases/two-city-walking/README.md#auditing-reports-and-maps) explains the limits of interpreting a name match or a missing access tag.

The local working tree based on `31e553e` ran with Python 3.12.14, OSMnx 2.1.1, NetworkX 3.7, GeoPandas 1.2.0, Shapely 2.2.0, pyproj 3.8.0, Matplotlib 3.11.2, FastMCP 3.4.2 and MCP SDK 1.30.0. All 52 walking tests passed. The two historical suites exercised all 15 tools, resource families and prompt, passing 100 checks in Helsinki and 99 in Amsterdam. The eight CSV hashes matched November. Keyed routes were unchanged from the previous local run and the full comparisons matched except for run IDs. The reports and maps intentionally changed.

| Historical study | Within 1,200 m before → after | Longer routes | Other library reached | Unknown access among eligible libraries | Repeated school names |
| --- | --- | ---: | ---: | ---: | ---: |
| Helsinki | 45 → 40 of 48 | 11 | 11 | 30 of 31 | 3 groups |
| Amsterdam | 22 → 22 of 40 | 5 | 1 | 20 of 20 | 5 groups |

The four historical maps were inspected at the generated resolution. The legend now sits below the network, projected coordinates are displayed in metres and separate marker shapes distinguish school outcomes. Closely spaced objects can still overlap. The ID tables preserve the denominator. All 176 rows in the four historical reports and nine rows in the three synthetic reports were checked against the corresponding CSV and library access records. Native and MCP reports matched byte for byte. Historical data © OpenStreetMap contributors, ODbL-1.0. No new host evaluation, field calibration or independent third-city review took place.

## Offline walking transfer · 2026-12-16 local development

Can a reviewer run a complete study with a prepared package in a fresh workspace? The earlier local interface stopped at preflight. The [new walkthrough](cases/two-city-walking/local-study.md) uses the [local study commands](urban_mcp_walking/local_study.py) and a separate, explicitly selected [study server](urban_mcp_walking/local_server.py). The default local server remains read-only. Input checks feed their actual graph and connectors into the [shared solver and comparison](urban_mcp_walking/engine.py). The output carries the local case kind, hashes and attribution. The preflight and analysis interfaces have no acquisition tools.

In separate empty output directories the CLI and the real Docker stdio entry point agreed across a baseline and two closures on the [invented grid](cases/two-city-walking/fixtures/synthetic-grid/). The four tools received 59 calls, including deliberate rejections. All 45 artifact pages reassembled into 12 files byte-identical to the native files. Removing link 2 ↔ 3 changed two distances from 890 and 445 m to 1,780 and 1,335 m. At 1,200 m, coverage fell from three of three to one. Removing link 1 ↔ 2 in a separate run instead disconnected one school and left two covered, with zero finite crossings. The latter report exposed a singular agreement error, corrected in the report revision above. That wording issue did not change the recorded transition.

The [transfer tests](urban_mcp_walking/test_transfer.py) cover an empty workspace, recovery, invalid links, reused IDs, path restrictions, changed files, different package versions, summaries longer than one page and complete CLI/MCP comparisons. The PowerShell walkthrough repeated the same results. The tested local tree based on `31e553e` was mounted over the existing offline image with Python 3.12.14, OSMnx 2.1.1, NetworkX 3.7, GeoPandas 1.2.0, Shapely 2.2.0, pyproj 3.8.0, FastMCP 3.4.2 and MCP SDK 1.30.0. All 47 walking tests passed.

Both historical inputs passed verification. The separate historical suites passed 96 checks in Helsinki and 95 in Amsterdam with all 15 tools per city, resource families and prompt. All eight baseline and closure CSV hashes matched November. The routes and reports were byte-identical to the preceding local run. The comparisons differed only in run IDs. Historical data © OpenStreetMap contributors, ODbL-1.0. The invented grid uses MIT-licensed test data. This rehearsal provides no new municipal evidence, field calibration, agent-host result or independent third-city acceptance.

## Local walking preflight · 2026-12-16 local development

Can a municipal analyst tell whether a prepared network and service catalog have any usable origin and destination before routing? In a temporary copy of the [synthetic grid](cases/two-city-walking/fixtures/synthetic-grid/), the only library had private access. The previous identity check correctly accepted its consistent hashes. With the very same manifest, [preflight](urban_mcp_walking/preflight.py) reported one access exclusion and blocked the study with `no_destinations`. A second copy had three schools inside the core but beyond the connector limit. All three were rejected with `no_origins`. Restoring the fixture recovered the original receipt in the same MCP session.

The [CLI and isolated stdio guide](cases/two-city-walking/local-case.md) documents the separate read-only interface. Native, CLI and MCP receipts matched for an empty mount, the fixture, both unusable selections and recovery. The Docker entry point advertised only `walking_local_preflight` and rejected a reference key. The [tests](urban_mcp_walking/test_contracts.py) also cover invalid metadata, non-metric and out-of-area projections, malformed assets, duplicate keys, feature geometry, empty inputs and directed disconnection. The first attempt revealed that the test subprocess started in the data directory without the package on its path. It now starts from the package root. A missing geometry could also become a floating-point value during row iteration. Reading the geometry column directly retained the rejected feature in the counts.

The local tree based on `31e553e` ran offline with Python 3.12.14, OSMnx 2.1.1, NetworkX 3.7, GeoPandas 1.2.0, Shapely 2.2.0, pyproj 3.8.0, FastMCP 3.4.2 and MCP SDK 1.30.0. The example has three connected school objects and one library with unknown access. Its artificial distances and timestamps provide no municipal observations. A declared unit, source, license or observation window still requires independent verification. No new city analysis, agent-host evaluation, calibration or independent review took place.

All 41 walking tests passed. After the geometry fix both pinned inputs passed verification again. Fresh native and stdio runs passed 96 checks in Helsinki and 95 in Amsterdam, including all 15 historical tools per city, resources and prompt. All eight baseline and closure CSV hashes matched November. Keyed routes were byte-identical to the preceding local run. The full comparisons differed only in run IDs and the summaries only in run IDs and engine hash. Coverage remained 45 to 40 of 48 in Helsinki and 22 to 22 of 40 in Amsterdam. These are historical computational regressions. Reference data © OpenStreetMap contributors, ODbL-1.0.

## Separate walking input packages · 2026-12-16 local development

The [offline package guide](cases/two-city-walking/local-case.md) describes how to check one prospective study without touching the two reference cities. An in-memory copy of the shared recipe with another city added failed both historical manifest identities. The new [local verifier](urban_mcp_walking/local_case.py) checks a separate recipe, manifest and pair of prepared assets against a local lock. It neither downloads inputs nor adds a city to the registry.

The [synthetic example](cases/two-city-walking/fixtures/synthetic-grid/) passed its initial hash check but failed to load in OSMnx 2.1.1. Its GraphML declared numeric node attributes as doubles. The original reader expects text before conversion. Only the fixture serialization and its derived hashes changed. OSMnx and GeoPandas then read five nodes, ten directed edges, three artificial school objects and one artificial library. The new [contract tests](urban_mcp_walking/test_contracts.py) also check identity mismatches, unrecognized keys, altered bytes, links outside the package, CLI separation and recovery. This is evidence for input handling only. A consistent package does not establish geographic suitability, source rights, calibrated travel or third-city qualification.

The local tree based on `31e553e` passed 28 offline walking tests and 47 repository tests. The current package and case were mounted read-only over the image recorded below. Both historical snapshots passed preflight. The Helsinki and Amsterdam native and stdio suites passed 96 and 95 checks respectively, including all 15 tools per city. The eight baseline and closure CSV hashes matched November, and the comparison records matched the preceding local run except for run IDs. The synthetic package received a separate CLI check. No new city analysis, agent-host run or external review occurred. Historical data © OpenStreetMap contributors, ODbL-1.0.

## Walking closure coverage checks · 2026-12-16 local development

The [walking verification suite](urban_mcp_walking/checks.py) now reconciles lost coverage by origin ID. A route can exceed the limit or become unreachable. Only disconnections of previously covered origins reduce coverage. The earlier check equated the total loss with finite crossings alone and required a positive number of isolated and affected origins. The old rules failed six synthetic subcases, including two substitutions of incorrect IDs. [Four new tests](urban_mcp_walking/test_runtime.py) use a directed graph with a 1,200 m boundary route, disconnections inside and outside coverage, an isolated origin, a rejected snap and scenarios with no loss. These test the verifier. No routing algorithm or output schema changed.

With the same local image and versions as the summary reconciliation below, the November inputs passed preflight, 16 offline tests passed, and native and stdio checks passed in Helsinki (96) and Amsterdam (95), exercising all 15 tools in each. All eight baseline/closure CSV hashes matched the November references. The comparison records matched the previous local run apart from run IDs. Helsinki retained five crossings and Amsterdam zero. Neither historical closure disconnected an origin. The disconnection evidence is synthetic. No new city, host review, calibration or independent qualification is claimed. Data © OpenStreetMap contributors, ODbL-1.0.

## Walking summary reconciliation · 2026-12-16 local development

Before this correction, an in-memory change to a closure summary could report 48 covered origins in Helsinki despite 40 covered rows, or 40 in Amsterdam despite 22. The same probe accepted a wrong city, a different run ID and a false unreachable count in each city. These were deliberate contradictions. The historical data were read-only and the original results were consistent.

On the local tree based on `31e553e` with the scenario-label changes, `walking_compare` now checks both summaries against the requested city and run IDs and the complete joined rows. It checks the origin count, routed, within, outside, unreachable and snap-rejected counts, and the within share of all origins. All eight in-memory alterations were rejected. The stdio regression uses disposable copies with incorrect counts and a matching but incorrect share. The original and new route calculations are identical. In both cities, the baseline and closure CSVs from native and MCP execution match the November evidence by SHA-256 (eight comparisons).

Local verification used the November inputs mounted read-only and the current package mounted over the offline image `sha256:e74d5df005c13b510d78883ea718acc848d0f5e83cc6c9767fd02c871fa6fafc` (OSMnx 2.1.1, NetworkX 3.7, FastMCP 3.4.2). The [walking suite](cases/two-city-walking/README.md) passed 93 checks in Helsinki and 92 in Amsterdam, all 15 tools per city, plus 12 offline contract/runtime tests and 47 repository tests. This checks internal consistency for municipal reporting. It cannot authenticate coordinated changes to all outputs. The local change has no new agent-host, field or independent-person validation. Data © OpenStreetMap contributors, ODbL-1.0.

## Walking scenario labels · 2026-12-16 local verification

The two Amsterdam reports in the issue-39 evidence have identical text despite five affected routes. A separate 800 m run at 3 km/h also retained notes for 1200 m at 4.8 km/h. New reports and maps identify the scenario, closed node pairs, inclusive distance and assumed speed. The recipe, source snapshots, historic reports and route calculation remain unchanged.

To reproduce, use the [walking checks](cases/two-city-walking/README.md) on the working tree based on `31e553e`. Use fresh output directories, pinned November 10 inputs mounted read-only and the offline walking image with the current `urban_mcp_walking` package. Run the snapshot and runtime tests and `python -m urban_mcp_walking test --city CITY` for Helsinki and Amsterdam. The stdio checks compare native and MCP reports and historical CSV hashes, exercise the custom scenario and render the hypothetical closure. Count mapped OpenStreetMap school objects only. A stable count can conceal individual detours. Data © OpenStreetMap contributors, ODbL-1.0. Agent-host review and independent qualification remain separate.

The offline stdio suites exercised all 15 tools per city with OSMnx 2.1.1, NetworkX 3.7 and FastMCP 3.4.2. Helsinki passed 92 checks (45 to 40 of 48 within 1200 m, 11 affected). Amsterdam passed 91 (22 to 22 of 40, five affected). After adding a location ring for subpixel links, an additional native versus in-process MCP comparison produced byte-identical closure maps for each city. The source CSV comparisons and threshold checks refer to the preceding stdio runs.

## Final-product qualification: pending independent reproduction

The [required qualification rule](docs/product-qualification.md) separates development integration from final-product promotion. A person outside the original implementation and initial test team must harvest and reproduce the same capability in a third, distinct city after the first two, with full native/MCP coverage, two-host evidence and an accepted public review. Another model, agent instance or CI runner operated by the original team does not meet that condition.

| Capability | Initial developer-operated cities | Independent third-city review | Final-product promotion |
| --- | --- | --- | --- |
| Walking access | Helsinki, Amsterdam | Pending; no independent operator/city/evidence accepted | Blocked |
| Service inventory | Helsinki; second initial city pending | Pending | Blocked |
| Historical vegetation | Helsinki, Amsterdam, original team | Pending; no independent person/city/evidence accepted | Blocked |
| Historical SUMO works experiment | Bologna Acosta, Ingolstadt, original team | Pending; no independent person/city/evidence accepted | Blocked |
| Historical SWMM drainage-capacity experiment | Odense/Bellinge, Utrecht/Tuindorp, original team | Pending; issue #46; no independent person/city/evidence accepted | Blocked |

[Issue #44](https://github.com/polisplexity/urban-mcp/issues/44) is the independent SUMO third-city task; [its checklist](docs/tasks/sumo-third-city.md) requires accepted public evidence. It does not replace the walking task in issue #41.

The [qualification register](registry/product-qualification.json) records `product_qualified=false` for all five capabilities. [Issue #41](https://github.com/polisplexity/urban-mcp/issues/41) is the public independent walking reproduction task. Existing case admission, numerical results, observed host verdicts and merged PRs remain valid for their stated development scopes. No third-party reproduction is claimed. The destination final repository/release must be named in a later reviewed promotion change.

## Historical SWMM: integrated two-city drainage-capacity experiment, PR #45

Municipal purpose: determine which modeled sewer nodes reach **10 m³ of
reported overflow** and which newly cross that threshold under a declared
single-conduit diameter loss, while exposing missing field-validation inputs.
[PR #45](https://github.com/polisplexity/urban-mcp/pull/45) merged this development
capability into `main` at `27c38c7`. Clone `main` and record the exact commit;
the original host observations remain bound to their earlier source/tasks. See the
[reproduction guide](cases/two-city-swmm/README.md), [findings/maps](cases/two-city-swmm/findings.md),
[27-operation coverage](cases/two-city-swmm/functionality.md), [original-code audit](cases/two-city-swmm/upstream-audit.md)
and [license boundaries](cases/two-city-swmm/LICENSE.md).

The harvested inputs are actual published neighborhood hydraulic models and
observed regional rain: Bellinge in **Odense, Denmark**, DOI
`10.11583/DTU.12513428.v2`, and the Tuindorp development division in **Utrecht,
Netherlands**, DOI `10.4121/fec1e3de-9586-4a61-b3a1-02382592e52c.v1`, both CC BY 4.0.
DMI climateData hourly observations at station 06120 are CC BY 4.0; KNMI station
260's historical hourly archive is CC0 with attribution/no-endorsement notice.
The separately licensed CC BY-NC Bellinge local gauge collection is excluded.
The [data prerelease](https://github.com/polisplexity/urban-mcp/releases/tag/data-swmm-20261110)
preserves original bytes, selected member hashes, request receipts and rights.
Tuindorp acquisition reads only the chosen network through consistent ZIP
ranges; learned GNN weights and bulk generated simulations are excluded.

Original **EPA C SWMM 5.2.4** is the independent native oracle. Numerical work
uses **PySWMM 2.2.0 / swmm-toolkit 0.17.0** and original report parsing through
**swmm-api 0.4.74**. We reuse the Apache-2.0 existing PySWMM MCP's 18 function
families/seven resource families with the **official Python MCP SDK 2.3.0
MCPServer**, adding nine municipal bindings, quality resource/prompt, bounded
metadata and typed output vocabulary. No new solver or mandatory LLM framework
is introduced. Marked runtime fixes cover process ownership, native balance
lifetime and synchronized state observation; pristine upstream source remains
separate in the image.

| Verified stage / result | Odense / Bellinge | Utrecht / Tuindorp | Meaning |
| --- | --- | --- | --- |
| Original nodes / conduits | 1,020 / 1,015 | 311 / 345 | Published neighborhood networks, not complete current municipal inventories |
| Selected local wet day / 72 h forcing | 2018-08-12 / 31.0 mm | 2018-08-25 / 23.025 mm | Complete eligible hourly windows, 24 h warm-up/cooldown; regional spatially uniform observations |
| Target pipe and original → scenario diameter | G75F65Y_G75S541_l1, 0.104 → 0.078 m | c_906791, 0.300 → 0.225 m | Source-area selection before results; hypothetical effective geometry loss, not diagnosed blockage |
| Native/stdio checks | **176 passed** | **160 passed** | Full node/outfall CSVs, original native binary observations, all 27 tools/eight resources/prompt, control/hotstart/cancel and invalid-input recovery |
| Listed overflowing nodes | 17 → 14 | 0 → 0 | Listed rows can round to zero; not a 2D inundation footprint |
| Nodes ≥10 m³ / newly crossing | 2 → 2 / 0 | 0 → 0 / 0 | Full per-node comparison retained, including every zero |
| Sum of displayed node volumes | 245 → 245 m³ | 0 → 0 m³ | Native report resolution 1 m³; system loss is a separately defined quantity |
| Routing / runoff continuity error | 0.322 → 0.323% / −0.003% | −0.134% / −0.098%, both runs | Numerical diagnostics, not calibration/forecast admission |
| Native geometry warnings, each run | 15 total: 10 WARNING 04, one 10, four 02 | 16 WARNING 04 | Original model problems remain visible |
| Codex actual tools, full pages/artifacts and JSON | Passed, 66 calls | Passed, 62 calls | Same frozen source/task, separate initially empty mounts |
| Hermes same computational checks | Passed after retained recovery, 72 calls | Passed after retained recovery, 62 calls | Original-team-operated host observations; not independent-person qualification |
| Independent native binary query comparisons | 33 per host passed | 33 per host passed | Actual returned series/snapshot points and units, four object types |
| Broader final prose | Codex passes; Hermes fails facts/length | Codex passes; Hermes fails facts/length | Structured correctness does not admit unsupported municipal briefs |

Odense's two ≥10 m³ nodes are **G70F030 (22 m³)** and **G70F100 (220 m³)** in
both scenarios. No new threshold crossings occur in either city. The original
source-selected pipe and observed rain are retained despite the null aggregate
scenario change. We do not tune a demonstration to force an impact or infer
that maintenance is unnecessary. Original ponding settings differ between
models; equality of current node sums and system loss is observed, not a
general equivalence.

The [native index](cases/two-city-swmm/evidence/reproduction.json),
[four host receipts](cases/two-city-swmm/evidence/agents.json) and
[answer-hash-bound prose review](cases/two-city-swmm/evidence/narrative-review.json)
retain exact provenance. Final hosts launched from
`f87a41c7fd97c778345c78e88e60771eb37271bb` with
[task v3](cases/two-city-swmm/agent-task-v3.md), Codex CLI
0.167.0-alpha.3.2 and Hermes 0.18.2. All full required source/CSV pages agree
with original bytes; binary query responses independently agree with native
output. Both Codex briefs pass facts/length (157/156 words). Hermes Odense
misclassifies warnings and a license identifier; Hermes Utrecht truncates a
DOI and calls diagnostics acceptable without a defined criterion. Both exceed
180 words (223/228). Their unedited answers and negative verdicts remain public.

Both full Hermes tasks also omit the requested live subcatchment `runoff`;
family coverage is not complete task coverage. The separate
[live-observation supplement](cases/two-city-swmm/evidence/live-observations.json)
checks actual rainfall/runoff at initialization and 30 seconds against direct
original PySWMM, with eight checks passed per city. Both values are zero in
that initial dry interval. Odense's supplement omits its own open-resource
read, already covered in the full run. Original omissions and prose failures
remain unchanged.

**22 original MCP tests, 12 synthetic regressions and seven isolated
original-method probes** pass separately. Both cities were also reharvested
from publishers through actual MCP in a fresh mount; prepared input bytes
match the frozen experiment. [Live receipt](cases/two-city-swmm/evidence/live-mcp.json).
The [development failure record](cases/two-city-swmm/evidence/development-failures.json)
preserves the initial Linux orphan failure, a creator-thread lifetime error,
post-close zero balances, an idle-state CI race and a host vocabulary failure.
The two initial host batches remain immutable. These findings drove the final
process-pidfd watcher, after-end capture, state lock, schema enums, actionable
errors and exact resource URIs; an initial success badge did not replace the
long host tests.

The inherited model physics, uniform hourly regional rain, unresolved local
extremes and unverified empty-start warm-up limit interpretation. Tuindorp's
13 zero-area NaN percentages are explicitly normalized, with original rows/
bytes retained; no positive-area parameter is invented. Original Bellinge
models were uncalibrated; the original Tuindorp study used SWMM 5.1.015.
`calibration_revalidated`, `forecast_admitted` and `product_qualified` remain
false. [Issue #46](https://github.com/polisplexity/urban-mcp/issues/46) and its
[public checklist](docs/tasks/swmm-third-city.md) require an independent person
reproducing a third city before final-product promotion. Walking #41 and SUMO
#44 remain separate. Metadata validation alone does not establish a working
hydraulic capability.

The [SWMM integration receipt](docs/integration/2026-11-11-swmm-main.json)
records reviewed head `b151c7f`, merge `27c38c7`, documented main `0999f76`,
unchanged source/evidence Git objects and verified CI: six workflows on the
merge, then metadata and both-city SWMM on the documentation revision.
Integration review also repeated both full Docker/native/stdio city suites,
the 22 original tests, 12 regressions and seven isolated probes in fresh local
mounts. All four existing host query traces pass 33 comparisons each against
fresh independent native binaries. The guides' shell syntax/local links and
47 metadata/evidence tests pass. No Codex/Hermes experiment was rerun or
relabeled; original omissions, failed prose, model warnings and all false
qualification flags remain unchanged.

## Historical SUMO: integrated two-city experiment, PR #43

Municipal purpose: examine a hypothetical 30 km/h corridor works limit with a complete, auditable trip denominator, and expose missing calibration/model-quality inputs before operational use. [Reproduction guide](cases/two-city-sumo/README.md), [findings/maps](cases/two-city-sumo/findings.md), [13-operation coverage](cases/two-city-sumo/functionality.md), [original-code audit](cases/two-city-sumo/upstream-audit.md). [PR #43](https://github.com/polisplexity/urban-mcp/pull/43) is merged into `main` at [aadfde7](https://github.com/polisplexity/urban-mcp/commit/aadfde719309e62d04fffd3edc100345d425873d). There were no conflicts; the merge tree equals reviewed head `fb251f4`. The [integration receipt](docs/integration/2026-11-10-sumo-main.json) records review scope, exact CI heads/counts and unchanged source/evidence. All five workflows passed on the integrated merge; the documentation follow-up also passed metadata/reference and both SUMO jobs. Original host observations remain bound to their original source/task/answer hashes.

We harvested exact licensed original models in Bologna Acosta (DLR-TS, historical morning demand using November 2008 observations, EPL-2.0) and Ingolstadt (TUM-VT, 2020-09-16 modeled demand/WAUT, simulation Apache-2.0). The [data prerelease](https://github.com/polisplexity/urban-mcp/releases/tag/data-sumo-20261110) includes original assets, licenses and request/hash manifests. Neither OSM streets nor a source portal supplies calibrated demand automatically. These bundles are published real-city models, not current field observations or newly validated calibration.

Both cities were also reharvested from the pinned publishers through the production CLI **and actual MCP** in fresh mounts. All 17 request/file sets match the frozen assets and prepared route/schedule bytes; new request timestamps remain distinct. [Live acquisition/preparation receipt](cases/two-city-sumo/evidence/live-mcp.json). This is additional data-interface evidence, not a new simulation or agent run.

Original C++ SUMO/TraCI/sumolib **1.28.0** perform the numerical work. Four function families from pinned original `XRDS76354/SUMO-MCP-Server` are reused behind municipal guards; nine additions supply acquisition, binding, explicit scheduled-cohort comparison and complete output paging. Python keeps those original APIs together. The framework is the original project's **official Python MCP SDK FastMCP 1.25.0**, with Pydantic 2.12.5, not the third-party FastMCP package or a required LLM runtime. [Runtime/source receipt](cases/two-city-sumo/evidence/runtime.json), [license boundaries](cases/two-city-sumo/LICENSE.md).

| Verified stage | Bologna Acosta | Ingolstadt | Why it matters |
| --- | --- | --- | --- |
| Source network / scheduled slice / corridor cohort | 178 edges / 8,772 / 1,348 | 27,754 edges / 6,492 / 320 | Actual published models/demand, explicit study scope and planned-route denominator |
| Native/XML/TraCI/stdio checks | 80 passed | 73 passed | Every original vehicle subtree, native state/metric oracle, full numeric CSVs/maps, all 13 tools/resources/prompt and process cleanup |
| Eligible completed pairs / censored / teleport-excluded completed pairs | 1,289 / 59 / 0 | 317 / 2 / 1 | Incomplete or artificially moved trips cannot become ordinary successful observations |
| Mean paired scheduled-to-arrival change | +126.994569 s | +15.272082 s | Includes insertion delay; in-network changes are +101.621412 / +15.264196 s |
| Strictly more than +30 s | 991 / 1,289 eligible | 74 / 317 eligible | Every ID/state/nullable flag is retained in full comparison CSV |
| Native teleports / collisions / incompatible-program warnings, each scenario | 0 / 0 / 0 | 20 / 2 / 577 | Zero exit and protocol equality do not validate physical model quality |
| Codex actual responses, complete CSV pages/artifact hashes/JSON | Passed, 48 calls | Passed, 44 calls | Fresh empty city/host workspaces; source-name recovery retained |
| Hermes same computational checks | Passed after recovery, 46 calls | Passed after circuit recovery, 62 calls | Fresh isolated profiles, same agent-neutral MCP; failures remain public |
| Broader prose | Codex passes; Hermes fails facts and length | Codex passes; Hermes fails facts and length | Machine-checked numeric JSON does not admit unsupported municipal conclusions |

Ten synthetic regressions and seven isolated original-method/source probes pass separately. Original source review/probes show seed override, ignored new connections, misleading disconnected empty lists, AgentSUMO baseline dropping required additional files, and a legacy route-ID/edges mismatch. The complete alternative MCP servers are not claimed as executed. Source C++ trip semantics and TraCI stdout retry behavior drove explicit guards and regression coverage.

The [native reproduction index](cases/two-city-sumo/evidence/reproduction.json), [four host receipts](cases/two-city-sumo/evidence/agents.json), [answer-hash-bound prose review](cases/two-city-sumo/evidence/narrative-review.json) and [development failures](cases/two-city-sumo/evidence/development-failures.json) separate success stages. Final hosts launched from `a3f857ca1ae2d3689749fc71ad7b8d8a0990adaf`, with Codex CLI 0.167.0-alpha.3.2 and Hermes 0.18.2. Full returned comparison pages match native artifacts (eight pages Bologna, two Ingolstadt); public traces omit private reasoning/configuration/authentication. Later evidence/documentation commits do not create new model observations.

Useful limitations remain explicit. A native 1.19 compatibility probe still has Ingolstadt's 577 signal conflicts, 19 teleports and one collision; downgrading is not demonstrated repair. Original seeded type distributions and rerouting are preserved. Stable departure/ID merging, bounded departure slices, empty initialization and warm-up/cool-down are recorded transformations. Planned route membership is not observed traversal. FCD is sample-weighted, and TraCI counters cover an advance rather than full-run totals. Both `calibration_revalidated` and `forecast_admitted` remain false. Another municipality needs its own permitted demand/signals and independent validation. All current runs belong to the original team; final-product third-city qualification remains pending.

### PR #43 integration verified, 2026-11-10

All five workflows passed on merged main commit [`aadfde7`](https://github.com/polisplexity/urban-mcp/commit/aadfde719309e62d04fffd3edc100345d425873d). CI logs, not only status badges, confirm the expected counts. The merge is byte-identical to reviewed PR head `fb251f4`; the main-based documentation follow-up `3d54c77` preserves executable source, input locks, registries and every original case observation.

| CI on integrated main | Verified result |
| --- | --- |
| [Planning/reference contracts](https://github.com/polisplexity/urban-mcp/actions/runs/42908781018) | 42 repository tests, reference inputs and Docker metadata preflight passed |
| [Historical SUMO, both cities](https://github.com/polisplexity/urban-mcp/actions/runs/42908780937) | Bologna 80 / Ingolstadt 73 native/XML/TraCI/stdio checks; all 13 tools/resources/prompt; 10 synthetic tests and seven isolated source probes in each job |
| [Existing inventory](https://github.com/polisplexity/urban-mcp/actions/runs/42908781019) | 72 native/MCP checks and 69 original-server regressions passed |
| [Existing walking](https://github.com/polisplexity/urban-mcp/actions/runs/42908780877) | Helsinki 84 / Amsterdam 83 native/MCP checks passed |
| [Existing vegetation](https://github.com/polisplexity/urban-mcp/actions/runs/42908780824) | Helsinki 110 / Amsterdam 131 native/MCP checks, 12 synthetic tests and 69 original-server regressions per job passed |

Documentation commit `3d54c77` additionally passed [42-test metadata/reference CI](https://github.com/polisplexity/urban-mcp/actions/runs/42909170966) and the [complete two-city SUMO suite](https://github.com/polisplexity/urban-mcp/actions/runs/42909171096). Local verification rebuilt the main Docker image, restored and prepared all 17 locked assets in fresh city workspaces, matched original prepared route/schedule bytes, and passed the 10 synthetic contracts, seven source probes and Docker metadata preflight. English entry-point links and all 10 Bash blocks were checked.

The integration receipt records exact source fingerprints, all-case evidence identity and the separate review scopes. No Codex/Hermes experiment was rerun or relabeled during integration. Native signal conflicts/teleports/collisions and both failed Hermes prose reviews remain unchanged. All capabilities retain `product_qualified=false`; independent-person SUMO issue #44 and walking issue #41 remain open.

## Reproduce the current integrated source

The integrated chain is #1 → #37 → #38 → #40 → #42 → [SUMO #43](https://github.com/polisplexity/urban-mcp/pull/43), merged at [aadfde7](https://github.com/polisplexity/urban-mcp/commit/aadfde719309e62d04fffd3edc100345d425873d). Clone/update `main`, record `git rev-parse HEAD` and follow the English [SUMO Docker/live/snapshot/MCP/host guide](cases/two-city-sumo/README.md), [vegetation guide](cases/two-city-vegetation/README.md), [inventory guide](cases/helsinki-service-inventory/README.md) or [walking diagnostics guide](cases/two-city-walking/issue-39.md). Preserve old workspaces, observations and answer hashes. The earlier #42 integration records below remain historical evidence.

The [vegetation integration receipt](docs/integration/2026-11-10-vegetation-main.json) records the reviewed PR head, merge/source equality, CI heads/results and source/evidence fingerprints. Documentation changes after the merge do not create new Codex/Hermes observations. The earlier integration receipt below remains historical evidence for #1–#40. Final-product qualification is still pending independent-person reproduction in a third city.

### PR #42 integration verified, 2026-11-10

All four workflows passed on the integrated `6f929fc` main commit. Public log checks confirm the counts below. Documentation commit `ea3ad85` also passed metadata/reference CI and both vegetation jobs, with executable source, input locks and all observed case evidence unchanged. No host experiment was rerun or relabeled during integration. Issue #35 was closed by the merge; issue #41 remains open and the qualification register remains pending.

| CI on integrated main | Observed result |
| --- | --- |
| [Planning contracts and reference data](https://github.com/polisplexity/urban-mcp/actions/runs/42882308988) | Passed; 36 repository tests, metadata contracts, pinned reference assets and Docker preflight |
| [Vegetation, Helsinki and Amsterdam](https://github.com/polisplexity/urban-mcp/actions/runs/42882308943) | Passed; 110/131 native/stdio checks, all 21 tools/resources/prompts, 12 synthetic regressions and 69 original-server tests in each job |
| [Existing Helsinki inventory](https://github.com/polisplexity/urban-mcp/actions/runs/42882309048) | Passed; 72 native/MCP checks and 69 original-server regressions |
| [Existing two-city walking](https://github.com/polisplexity/urban-mcp/actions/runs/42882309050) | Passed; Helsinki 84 / Amsterdam 83 native/MCP checks |

The English [contribution checks](CONTRIBUTING.md), [agent runbook](docs/agents/day-zero.md), [roadmap](docs/roadmap.md) and [public task index](docs/tasks.md) now include the implemented vegetation workflow. Current entry-point verification covers 133 local Markdown targets and eight Bash blocks. Source/evidence hashes and exact CI job URLs are retained in the integration receipt.

## Historical vegetation: two-city evidence, issue #35 / PR #42

Municipal purpose: identify statistical zones with low **mapped 2021 vegetation share**, and report attached **2025 aggregate population**, to select a bounded local data-validation exercise. [Reproduction guide](cases/two-city-vegetation/README.md), [exact findings and maps](cases/two-city-vegetation/findings.md), [21-operation coverage](cases/two-city-vegetation/functionality.md), [source audit](cases/two-city-vegetation/upstream-audit.md). Source inputs were harvested in both cities and published as [hash-locked data snapshots](https://github.com/polisplexity/urban-mcp/releases/tag/data-vegetation-20261110). WorldCover/Helsinki attribution and CBS CC0 terms remain separate from MIT code licensing.

The numerical backend uses Rasterio 1.4.3, GeoPandas 1.1.1 and NumPy 2.3.3 with pinned GDAL/PROJ libraries. It reuses original GDAL MCP commit `418f401c7987e388eaaee6ad13289798a1ff69b6` and FastMCP 2.12.3; eight new municipal tools join the original 13. Python keeps the existing scientific and MCP runtime together; no agent framework/provider is required by the server. [Exact runtime receipt](cases/two-city-vegetation/evidence/runtime.json).

| Verified stage | Helsinki | Amsterdam | Why |
| --- | --- | --- | --- |
| Observed statistical zones / eligible mapped-land zones | 34 / 34 | 111 / 111 | Explicit boundary and water/NoData denominators, no water-label shortcut |
| Native/stdio-MCP, all 21 tools and resource/prompt families | 110 checks | 131 checks | Independent polygon-window class oracle, complete paged summaries and actual GIS operations |
| Strict share < 0.20: low zones / known attached population | 2 / 51,906 | 26 / 217,945 | Explicit source IDs, strict flags, no resident-pixel inference |
| Same-raster sensitivity < 0.40 | 6 / 144,068 | 65 / 557,965 known, one unknown | Threshold sensitivity, not vegetation loss |
| Codex actual MCP responses, all required CSV pages, CSV/map artifacts and answer JSON | Passed, 56 calls | Passed, 57 calls | Fresh empty city/host mount; no expected numeric answers |
| Hermes same transport/artifact/JSON checks | Passed, 88 calls | Passed, 93 calls | Fresh isolated profiles using Claude Sonnet 4.6; same agent-neutral MCP |
| Observed broader prose | Codex factual/length pass; Hermes factual fail | Codex factual pass but length fail; Hermes factual fail | Numerical success does not admit an inaccurate or noncompliant brief |

Twelve Docker categorical/integrity regressions and 69 original-server regressions pass separately. Four repository evidence regressions preserve numerical/answer bytes, complete returned page chains, explicit failed prose and strict claim types. [Native receipts](cases/two-city-vegetation/evidence/reproduction.json), [four host receipts](cases/two-city-vegetation/evidence/agents.json), [answer-hash-bound review and corrections](cases/two-city-vegetation/evidence/narrative-review.json). Host runs launched from `1f3a7b9f4fcb2b3ead1b22b5d4a96823dd430f34`; source fingerprints distinguish executing code from later documentation/evidence commits. Codex CLI 0.167.0-alpha.3.2 and Hermes 0.18.2 were used with existing private authentication.

Useful failures are retained. Original explicit raster dimensions shrink the footprint, explicit bounds are ignored, partial query windows mislocate clipped pixels, and a Visvalingam label runs Douglas–Peucker. This profile rejects these options instead of silently accepting them. Initial middleware ordering/test expectations failed, then were corrected and fully rerun. V1 Hermes Amsterdam analysis payloads were truncated; compact responses and ≤12,000-character artifact pages pass four fresh V2 runs with unchanged numeric CSV/map bytes. Hermes can also mistake consecutive tool-validation errors for server unavailability, requiring documented recovery. [Failure history](cases/two-city-vegetation/evidence/development-failures.json), [superseded observations](cases/two-city-vegetation/evidence/initial-observations/v1/status.json).

Helsinki's population difference of 13,682 remains unresolved. Amsterdam's known zone sum differs by 11, district counts are randomly rounded to five, and Groot water population is unknown; it has actual mapped land and becomes low at 0.40. NoData coverage is not classification confidence. Tree-class area is not fractional canopy; global accuracy is not local validation. These tests do not establish current vegetation, access, heat exposure, causality, every upstream function or independent-person final-product qualification. Issue #41 remains the separate independent walking task.

## Earlier integration, retained for audit

The earlier combined implementation was RFC #1 → Helsinki inventory #37 → two-city walking #38 → diagnostic revision #40. Vegetation #42 is now included as described above. Record `git rev-parse HEAD` for every independent reproduction. The English [two-city walking Docker guide](cases/two-city-walking/README.md), [walking task/export/review procedure](cases/two-city-walking/issue-39.md) and [agent runbook](docs/agents/day-zero.md) remain applicable. Use fresh workspaces and new host labels; preserve published observations and failed answers unchanged.

Integration checks repeat the deterministic suites. Existing Codex/Hermes observations remain bound to their original task, source and answer hashes; a merge or documentation translation is not a fresh LLM experiment. Historical research, tasks and observed transcripts retain their original language and bytes.

### Main integration verified, 2026-11-10

PRs [#1](https://github.com/polisplexity/urban-mcp/pull/1), [#37](https://github.com/polisplexity/urban-mcp/pull/37), [#38](https://github.com/polisplexity/urban-mcp/pull/38) and [#40](https://github.com/polisplexity/urban-mcp/pull/40) were reviewed and merged into `main` in that order. README conflicts were resolved during normal merges. The integrated source is [3802103](https://github.com/polisplexity/urban-mcp/commit/3802103e7c50fdf78dbacad8efbb03986a3487e5). Runtime modules, adapters, Compose, data recipes/locks and all published observations are byte-identical to the reviewed diagnostic head `65c011b`; English entry points now reproduce from `main`.

| CI on the integrated main commit | Observed result |
| --- | --- |
| [Planning contracts and reference data](https://github.com/polisplexity/urban-mcp/actions/runs/42849297144) | Passed; 32 repository tests, metadata contracts, six pinned reference assets and Docker metadata preflight |
| [Helsinki municipal native/MCP](https://github.com/polisplexity/urban-mcp/actions/runs/42849297104) | Passed; 19 tools / 72 checks plus 69 original GDAL-server regressions |
| [Two-city walking native/MCP](https://github.com/polisplexity/urban-mcp/actions/runs/42849297131) | Passed; Helsinki 84 checks, Amsterdam 83, all 15 tools/resources/prompt and seven synthetic integrity/cache regressions |

The [machine-readable integration receipt](docs/integration/2026-11-10-main.json) records merge times/commits, exact CI heads and jobs, count checks against public logs, source hashes and review scope. Local validation also passed; eight English entry points had 63 valid local targets and 16 Bash blocks checked before adding this receipt link. This documentation receipt follows the checked integration commit; the runtime and observed host evidence are unchanged.

## Current walking revision: explicit diagnostic evidence, issue #39

The [v2 interface and reproduction guide](cases/two-city-walking/issue-39.md) documents the implemented correction. `walking_compare` now explicitly identifies every school's before/after distance, destination, threshold booleans, transition and closed-link membership. `walking_route(closed_links=...)` marks every original-graph path's exact closed keyed edges, avoiding flag and overlap. The solver, pinned OSM inputs, distance rules and all original baseline/closure CSV bytes remain unchanged.

| Current test | Helsinki | Amsterdam | Why |
| --- | --- | --- | --- |
| Native/stdio-MCP suite, all 15 tools/resources/prompt | 84 passed | 83 passed | Independent CSV/keyed-route joins, every new field and full native/MCP equality |
| Exact crossing IDs | 5 | 0 | Prevent interpreting detour magnitude as a threshold crossing |
| Affected objects that remain within threshold | 6 | 5 | Preserve large non-crossing detours as a separate result |
| Baseline routes using the closed link / scenario routes | 11 / 0 | 5 / 0 | Evidence of actual directed/keyed link membership |
| Selected original-graph alternatives using the closed pair | 2 of 2 | 2 of 2 | k-shortest alternatives can both be blocked; neither is substituted for the closure rerun |
| Codex full diagnostic responses and answer JSON | Passed | Passed | Exact origin sets and per-path booleans checked independently |
| Fresh Hermes full diagnostic responses and answer JSON | Passed | Passed | Same checks through a second host/provider without expected numerical answers |

All four final workspaces restore their own public snapshots and reproduce native CSV/map/GraphML artifacts. The [v2 evidence dossier](cases/two-city-walking/evidence/issue-39/README.md) preserves full selected MCP responses, observed answers, process/task receipts and an answer-hash-bound prose review. Codex's observed briefs pass review. Hermes's targeted issue-39 facts pass, while additional prose remains qualified; this does not admit autonomous municipal recommendations. The earlier failed v1 answers and verdicts remain unchanged.

The repository suite has 32 tests, including nine diagnostic regressions and versioned artifact/answer integrity. Seven Docker regressions separately cover snapshot integrity and a three-thread cold-cache load. The real MCP suite also performs three concurrent cold inspections under the existing 3 GB cap. An initial concurrent Codex attempt reached that cap; duplicate graph loads were inferred from plain `lru_cache` semantics. Reentrant synchronization prevents duplicate cold misses in the threaded regression, and the repeated real MCP/host checks complete under the same cap. See [the failure record](cases/two-city-walking/evidence/issue-39/runtime-failure.json). [The corrected pre-integration two-city CI run passed](https://github.com/polisplexity/urban-mcp/actions/runs/42834941975); integrated-main CI is listed above.

## Earlier baseline experiments, retained

The historical Helsinki host results below describe artifact agreement. See the [subsequent district review](cases/helsinki-service-inventory/review-20261216.md) for the separate error in the Hermes ranking.

| Capability | Municipal scope and purpose | Native | MCP | Codex | Hermes | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| GDAL/GeoPandas service inventory | Helsinki: count registered library and health-station locations by district against 2025 district population | Passed, declared parameters | 19 tools, 72 checks | Passed, separate workspace | Passed, separate workspace | [Case](cases/helsinki-service-inventory/README.md), [agent checks](cases/helsinki-service-inventory/evidence/agents.json), [PR #37](https://github.com/polisplexity/urban-mcp/pull/37) |
| OSMnx/NetworkX walking access | Helsinki central study disk: mapped school-to-library access and hypothetical link closure | Passed, every school row vs separate forward solver | Passed, 15 tools / 62 checks | Artifacts and observed brief passed review | Artifacts passed; prose failed factual review | [Case](cases/two-city-walking/README.md), [city evidence](cases/two-city-walking/evidence/helsinki/) |
| OSMnx/NetworkX walking access | Amsterdam central study disk: transfer of the same method to a canal/bridge network | Passed, every school row vs separate forward solver | Passed, 15 tools / 62 checks | Artifacts and observed brief passed review | Artifacts passed; prose failed factual review | [Case](cases/two-city-walking/README.md), [city evidence](cases/two-city-walking/evidence/amsterdam/) |

## Why these tests

The first case establishes harvesting, provenance, coordinate handling and descriptive inventory. The walking case must establish network distances rather than Euclidean buffers, an explicit denominator, snap quality, disconnected paths, reproducible exports and a controlled disruption scenario. Two independent agent hosts must discover and operate the same MCP without access to expected answers. Two cities test transfer; they do not establish universal city coverage.

## Walking experiment, 2026-11-10

The runtime pins OSMnx 2.1.1, NetworkX 3.7 and FastMCP 3.4.2 with the full dependency lock and base-image digest. The [source audit](cases/two-city-walking/upstream-audit.md) found no license declaration for the third-party OSMnx MCP revision and reproduced incorrect keyed-route totals and wrong-area truncation. The new MIT adapter uses original OSMnx/NetworkX APIs; the unlicensed checkout is not redistributed. This is a capability-specific runtime decision.

| Measured result | Helsinki | Amsterdam | Why this check matters |
| --- | ---: | ---: | --- |
| Core mapped school objects | 48 | 40 | Explicit complete denominator for this snapshot/core; not pupils or residents |
| Within 1,200 m, baseline | 45 | 22 | Network distance plus both unverified endpoint connectors |
| Unreachable / snap-rejected | 2 / 0 | 2 / 0 | Missing modeled routes remain visible instead of disappearing from the denominator |
| Within 1,200 m after declared closure | 40 | 22 | A real detour can occur with zero threshold change |
| Objects with a detour | 11 | 5 | Separates route effects from threshold classifications |
| Accepted library objects with unknown access | 30 of 31 | 20 of 20 | The experiment cannot establish public-library service adequacy |

Data snapshots, source requests/responses, failed HTTP receipts and attribution are [publicly released](https://github.com/polisplexity/urban-mcp/releases/tag/data-walking-20261110). Both cases restore in fresh Docker workspaces. Every exposed tool, resource family and prompt is tested; six additional synthetic regressions check archive/input integrity. [GitHub's independent two-city runner passed](https://github.com/polisplexity/urban-mcp/actions/runs/42826900452). These checks require no model credential.

Host acceptance compares complete baseline/closure CSVs, graph/map receipts, tool coverage and a reviewed brief. [Preserved initial observations](cases/two-city-walking/evidence/initial-observations/) show why process exit or matching tables is insufficient: initial Hermes prose added unsupported explanations, and a later launcher failure still returned exit code 0. The [evidence guide](cases/two-city-walking/evidence/README.md) describes those failures and corrections. Codex prompt retrieval was not exposed by the tested host; protocol tests and Hermes check the prompt separately.

**Version 1 host result:** all four city/host runs operate the 15 tools and reproduce the native artifacts. Codex's two observed briefs pass the declared factual review. Hermes's prose is not admitted: it mislabels individual Helsinki threshold crossings and describes an overlapping Amsterdam route as available after closure. The [answer-hash-bound narrative review](cases/two-city-walking/evidence/narrative-review.md) gives exact corrections. Computational readiness does not establish unsupervised municipal recommendation readiness.

[Issue #39](https://github.com/polisplexity/urban-mcp/issues/39) is implemented by the current diagnostic revision above. Its new evidence establishes the observed classification/membership improvement while retaining the original failures and broader prose qualifications.

## What remains unproven

The research catalog is not a coverage claim. Walking access is not wheelchair accessibility, observed travel time, population coverage, school enrollment, service capacity or an authoritative municipal finding. Every result must retain its study boundary, acquisition date, data license, assumptions and known omissions.

## Updating this record

Each new row needs a municipal question, exact input assets and rights, pinned engine/interface versions, native comparison, real MCP transport checks, tool-by-tool coverage, host traces with reviewed artifacts, reproduction commands and documented failures. Mark a stage passed only after its evidence exists. Preserve unsuccessful observations when they explain a correction. New project documentation and test tasks are in English; historical agent transcripts remain verbatim evidence.
