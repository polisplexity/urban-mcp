# Urban MCP local candidate review · 16 December 2026

This candidate is a set of local changes over `31e553ebd8b882e5596084126a58716fb3d219d3`. The review covers five development capabilities. No version was released. Independent third-city acceptance remains pending for all five.

**For a new municipality**, start with [the walking package](../cases/two-city-walking/local-case.md) and [the offline example](../cases/two-city-walking/local-study.md). For a reproducibility review, follow the nine historical runs below. For final-product qualification, follow the [independent review requirements](product-qualification.md).

## What to verify

| Capability | Historical cases and expected checks | Decision supported by this candidate | Limit to preserve |
|---|---|---|---|
| [Service inventory](../cases/helsinki-service-inventory/README.md) | Helsinki 80 | Reconcile registered services and 2025 population across 34 districts. Compare 46 library points and 23 health-station points. | Of 12,455 registry records, 32 lack valid points and 26 valid points lack a district. The population gap of 13,682 cannot be located from these tables. A second initial city is still required. |
| [Walking access](../cases/two-city-walking/README.md) | Helsinki 100 · Amsterdam 99 | Review each school object before and after a declared closure. At 1,200 m inclusive, counts move from 45 to 40 of 48 and stay at 22 of 40, respectively. | Five finite crossings in Helsinki, none in Amsterdam. Neither case loses a route. Mapped objects, straight connectors and unverified entrances cannot establish access for individual pupils. |
| [Historical vegetation](../cases/two-city-vegetation/README.md) | Helsinki 131 · Amsterdam 173 | At strictly below 20% and 40% of valid land, Helsinki has 2 and 6 zones out of 34. Amsterdam has 26 and 65 out of 111. | WorldCover 2021 and aggregate population from different dates in 2025. Amsterdam's 557,965 people at 40% cover 64 zones with known population. Keep `WK036399` unknown. |
| [Historical traffic](../cases/two-city-sumo/README.md) | Bologna 90 · Ingolstadt 83 | Compare time from scheduled departure to arrival under the simulated 30 km/h restriction. Eligible pairs number 1,289 of 1,348 and 317 of 320. | Exclude 59 and 2 pairs without two arrivals and one additional completed pair with a teleport in Ingolstadt. Retain native warnings. Simulated delays cannot forecast current travel. |
| [Historical drainage](../cases/two-city-swmm/README.md) | Odense 181 · Utrecht 165 | Check every node against the inclusive 10 m³ threshold with a conduit diameter reduced to 75%. Neither network shows a new crossing. | The two Bellinge nodes above threshold remain above. Preserve listed zeros, rounding, regional hourly rain, ponding settings and warnings. These models do not establish current flood risk. |

The [master record](../MASTER_TEST_RECORD.md) describes the individual regressions, numerical evidence and known failures. The counts include negative tests and page checks. They measure different things and cannot rank the five capabilities.

## Identify the exact source

1. Use an isolated copy at the base commit. Confirm `git rev-parse HEAD` and a clean `git status --short` before applying the local changes. A checkout of the base commit alone cannot reproduce this candidate.
2. If using the local review archive, check its SHA-256 and file list against the accompanying manifest. Apply its files relative to the repository root in the isolated copy. Check every resulting SHA-256, including the new Python modules and all five synthetic fixture files. Preserve line endings. The archive contains changed files only. It excludes municipal inputs, credentials, runtime images and bulk outputs.
3. Record the OS, Docker engine, image IDs, Python versions, source manifest and case snapshot locks. The local review mounted current source read-only over existing images. It did not test a fresh build or a released package. The exact reviewed image IDs are in the local manifest. A different build requires its own evidence.
4. With development dependencies already installed, run the repository checks below. They cover metadata and regressions. The solver and protocol runs are a separate requirement.

```sh
python -B tools/validate.py
python -B -m unittest discover -s tests
git diff --check
```

## Repeat the historical cases offline

Use approved snapshots and the existing Linux images for the corresponding case guides. The example assumes PowerShell 7 on Windows and a local Docker Desktop Linux engine. Supply these paths under `.urban-mcp/review-inputs/` or adjust the source mapping to equivalent read-only folders. Keep original asset bytes, attribution and manifests.

| Input location | Required material |
|---|---|
| `inventory/snapshot.zip` | Locked Helsinki archive with [publisher terms](../cases/helsinki-service-inventory/README.md) |
| `walking/inputs/{helsinki,amsterdam}/` | Verified GraphML and feature snapshots, © OpenStreetMap contributors, ODbL-1.0 |
| `vegetation/inputs/{helsinki,amsterdam}/` | ESA WorldCover v200 crops and population and boundary data under their [respective licences](../cases/two-city-vegetation/LICENSE.md) |
| `sumo/inputs/{bologna,ingolstadt}/` | Publisher networks, demand and control definitions under the [model terms](../cases/two-city-sumo/LICENSE.md) |
| `swmm/sources/{odense,utrecht}/` | Publisher models, DMI or KNMI rainfall and [rights records](../cases/two-city-swmm/LICENSE.md) |

Braces indicate two separate city directories. Use a new output root on every attempt. The example runs the city suites sequentially. The Ingolstadt setting extends wall-clock budgets to 600 s per native batch and 720 s per scenario call. The default 300 s batch limit interrupted earlier attempts on this machine. The simulated clock, seed and demand stay fixed. Keep the SWMM runtime at two workers.

<details>
<summary>PowerShell commands for the nine native and stdio suites</summary>

```powershell
$ErrorActionPreference = 'Stop'
$repo = (Get-Location).Path
$inputs = Join-Path $repo '.urban-mcp/review-inputs'
$out = Join-Path $repo ('.urban-mcp/review-' + [guid]::NewGuid().ToString('N'))
$context = 'desktop-linux'
$endpoint = docker context inspect $context --format '{{(index .Endpoints "docker").Host}}'
if ($LASTEXITCODE -or $endpoint -notmatch '^npipe:') { throw 'Select a local Linux engine on Docker Desktop' }
New-Item -ItemType Directory -Path $out | Out-Null
Write-Output $out
foreach ($profile in 'inventory','walking','vegetation','sumo','swmm') {
    $image = "urban-mcp-${profile}:dev"
    $id = docker --context $context image inspect $image --format '{{.Id}}'
    if ($LASTEXITCODE -or $id -notmatch '^sha256:[a-f0-9]{64}$') { throw "Missing image $image" }
    $module = if ($profile -eq 'inventory') { 'urban_mcp_case' } else { "urban_mcp_$profile" }
    $case = if ($profile -eq 'inventory') { 'cases/helsinki-service-inventory' } else { "cases/two-city-$profile" }
    $asset = switch ($profile) { inventory {'snapshot.zip'} swmm {'sources'} default {'inputs'} }
    $source = Join-Path $inputs "$profile/$asset"
    $locks = Get-Content -Raw -Encoding utf8 "$case/snapshot.lock.json" | ConvertFrom-Json
    if ($profile -eq 'swmm') { $locks = $locks.cities }
    $cities = switch ($profile) {
        inventory { 'helsinki' }
        sumo { 'bologna','ingolstadt' }
        swmm { 'odense','utrecht' }
        default { 'helsinki','amsterdam' }
    }
    $dir = Join-Path $out $profile
    New-Item -ItemType Directory -Path $dir | Out-Null
    $id | Set-Content -LiteralPath "$dir/image.txt"
    foreach ($city in $cities) {
        $manifest = if ($profile -eq 'inventory') { $source } else { "$source/$city/manifest.json" }
        $expected = if ($profile -eq 'inventory') { $locks.sha256 } else { $locks.$city.manifest_sha256 }
        if ((Get-FileHash -LiteralPath $manifest).Hash -ne $expected) { throw "Input mismatch in $profile $city" }
        $cmd = @('--context',$context,'run','--rm','--init','--pull=never','--network=none',
            '--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--cpus=2',
            '--memory=3g','--pids-limit=128','--tmpfs','/tmp:rw,noexec,nosuid,size=128m',
            '--tmpfs','/.config:rw,noexec,nosuid,size=1m,mode=1777','-e','MPLCONFIGDIR=/tmp/mpl',
            '-e','PYTHONDONTWRITEBYTECODE=1','--entrypoint','python',
            '--mount',"type=bind,source=$repo/$module,target=/opt/urban-mcp/$module,readonly",
            '--mount',"type=bind,source=$repo/$case,target=/opt/urban-mcp/$case,readonly",
            '--mount',"type=bind,source=$dir,target=/data",
            '--mount',"type=bind,source=$source,target=/data/$asset,readonly")
        if ($city -eq 'ingolstadt') { $cmd += @('-e','URBAN_MCP_SUMO_EXTENDED_REPLAY=1') }
        $test = @($id,'-B','-m',$module,'test')
        if ($profile -ne 'inventory') { $test += @('--city',$city) }
        docker @cmd @test > "$dir/$city.log" 2> "$dir/$city.err"
        if ($LASTEXITCODE) { throw "Keep $dir and review $city.err" }
        Get-Content -Tail 6 -Encoding utf8 "$dir/$city.log"
    }
}
```

</details>

Inspect exit codes, stored JSON and the error logs. An expected rejection must be followed by a successful check. Preserve failures and start a new directory for retries. Use these paths under the profile output directory.

| Profile | Receipt and comparison |
|---|---|
| Inventory | `evidence/mcp-check.json` and all six district tables in `results/`. Compare the three native selections with their protocol counterparts. |
| Walking and vegetation | `evidence/<city>/mcp.json` identifies both pairs of runs. Compare complete CSVs, geographic exports and reports. Review origin IDs, land denominators, unknown values and threshold signs. |
| SUMO | `evidence/<city>/latest.json` must identify a full run. Compare vehicle and cohort CSVs, the paired table, maps and warnings against the [reference hashes](../cases/two-city-sumo/evidence/local-replay-20261216.json). |
| SWMM | Follow the path in `evidence/<city>/latest.json` from the container's `/data` to the profile directory. Compare both node and outfall tables, rainfall, paired results and binary output hashes with the [reference hashes](../cases/two-city-swmm/evidence/local-replay-20261216.json). |

For the additional checks, run the case guides' tests in their matching images with these same source mounts. The local record includes 52 walking tests, 14 vegetation contracts, 12 SUMO contracts, 15 SWMM contracts, the original GDAL suite in each applicable image and the original PySWMM MCP suite. The isolated upstream probes used hash-verified local copies. Some acquisition examples in the individual guides require a network connection. Keep acquisition separate from an offline replay.

## Try a new walking study

1. First reproduce the five-node synthetic grid in separate CLI and stdio output directories. Check all three schools. Removing link 2–3 leaves three routes and one school within range. Removing 1–2 instead leaves two routes and two schools within range. Only the second experiment disconnects a school. Neither is a municipal observation.
2. Assemble an independent `local-case/` with `network.graphml`, `features.geojson`, `recipe.json`, `manifest.json` and `case.lock.json`. Record the source, rights, dates, boundary, metric projection and connector policy. Check access and actual school and library entrances. A matching hash does not verify those facts.
3. Use `verify-local` for integrity and `preflight-local` for readiness. A successful MCP response may still contain blockers. Inspect `input_checks_passed` and resolve every blocker. The read-only `serve-local` profile offers one check. The separate `serve-study` profile offers four tools for preflight, analysis, comparison and artifact reading. Neither acquires data.
4. Compare matching fresh run IDs in separate output folders. Reassemble the 12 files across baseline and both closures using the returned cursors. Check the hashes, distances, changed destinations and disconnected schools. The full historical interface retains map production, resource and prompt families. The local study profile exports CSV, GeoJSON, Markdown and JSON.
5. A new inventory, vegetation, traffic or drainage study needs its own data and model binding, permissions, methods and validation. Renaming an existing snapshot cannot establish transfer.

## Independent acceptance

All five historical stdio profiles retained the discovery contracts observed at the base commit. Tool discovery alone cannot establish correct results. This review also exercises the tools on the historical data. No new Codex or Hermes observations were collected.

Keep archived numerical results, task execution and narrative review separate. The [inventory comparison](../cases/helsinki-service-inventory/evidence/agents.json) covers both service selections. The [walking diagnostics](../cases/two-city-walking/evidence/issue-39/narrative-review.json) retain qualifications on broader Hermes prose. The [vegetation review](../cases/two-city-vegetation/evidence/narrative-review.json) records the Amsterdam Codex length issue and both Hermes failures. [Traffic](../cases/two-city-sumo/evidence/narrative-review.json) and [drainage](../cases/two-city-swmm/evidence/narrative-review.json) retain the failed Hermes briefs. Supplementary live drainage observations do not repair the original task omissions.

The next independent reviewer needs a distributable pinned candidate, a different municipality with its own permitted inputs, full native and MCP evidence and separate blind observations through both hosts. Retain errors, corrections and limitations. A maintainer other than the reproducer must review the public evidence. The [qualification register](../registry/product-qualification.json) stays pending until that process is complete. Field validation and calibration require additional evidence specific to the municipal question.
