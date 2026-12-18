# Candidate Wheel Build Guide

## Purpose

This guide describes how to produce `urban_mcp-1.0.0rc1-py3-none-any.whl` and
`urban_mcp-0.9.0.dev5-py3-none-any.whl` from source in a controlled offline
environment and how to verify and operate them.

## Build environment

Python 3.11.9 on Windows.
pip 24.0, Hatchling 1.27.0, packaging 26.4, pathspec 1.1.1, pluggy 1.7.0,
trove-classifiers 2026.9.21.13.

## Source

Candidate `1.0.0rc1` — [launcher/urban_mcp_launcher/__init__.py](../launcher/urban_mcp_launcher/__init__.py).
Baseline `0.9.0.dev5` — commit `3f352c9dfd8d09eaa8e6ae0bcc6c194e7bba4430`.
Build both separately using the same procedure.

## Offline cache preparation

Populate a local directory `CACHE` with all required build-backend wheels
while online. Use only that directory during the build. Direct no network
traffic during the build step.

## Producing the wheel

Work from the repository root. Ensure sources use clean LF line endings.
Place output outside the checkout in `OUT`.

```
python -m pip wheel --isolated --no-index --no-deps --no-cache-dir --find-links CACHE --wheel-dir OUT .
```

Record the hash immediately.

```
python -m pip hash --algorithm sha256 OUT/urban_mcp-1.0.0rc1-py3-none-any.whl
```

Repeat the full build in a fresh temporary directory and compare both hashes.
ZIP metadata makes independent builds on other operating systems produce
different digests. Reproducibility is not claimed across different builder
environments. The Windows-built files are used unchanged on Linux for
verification. Hashes for both wheels are stored in [docs/candidate.sha256](candidate.sha256).

## Operator backup before upgrade

Stop all writers. Confirm no process holds the project storage open. Copy the
entire project storage directory to a separate location before proceeding.
Never overwrite the only copy of a project.

## Offline installation

Create a fresh virtual environment outside the checkout.

```
python -m venv rehearsal-env
rehearsal-env\Scripts\python -m pip install --no-deps --no-index OUT\urban_mcp-1.0.0rc1-py3-none-any.whl
```

Activate the environment.

## Operation sequence

Run `urban-mcp --projects-root ABSOLUTE_PATH setup --client json` to print connection settings only. Load the printed settings in your client, connect and confirm `list_projects`, `select_project` and `list_projects` again.

Upgrade to 1.0.0rc1 by
reinstalling the candidate wheel offline. Roll back to 0.9.0.dev5 by
reinstalling the baseline wheel offline. After each installation verify
`urban-mcp --version` and `urban-mcp doctor`. After reconnect verify project
list and select each project. Stop all writers before any installation step.

## Rehearsal command

`PRIVATE_PARENT` — work parent must be an existing directory outside the checkout.

```
python -I -B tools/check_candidate.py OUT/urban_mcp-0.9.0.dev5-py3-none-any.whl OUT/urban_mcp-1.0.0rc1-py3-none-any.whl --sha256 128e3ac476048cb8fedcc66684d1165b30e73d57ad9880528b3b8d8c3af752d1 --work PRIVATE_PARENT
```

## Automated checks in rehearsal

Two synthetic projects are created once on the baseline
installation. Contract checks open both existing projects, select each, and
compute 8 kW and 6.5 kWh loads. Metadata returned must match across all three
stages. Storage snapshots are compared before and after each contract check and
the post-rollback snapshot is compared against the post-baseline snapshot.

## Compatibility

Python >= 3.11, `py3-none-any`. No base runtime dependencies. Verified on
Windows and isolated offline Linux x86_64. No macOS claim is made.

## Geo extra

`geo` — shapely 2.1.2,
pyproj 3.7.2, pyogrio 0.11.1, rasterio 1.4.3, affine 2.4.0. These are
optional, carry separate terms, and are not vendored.

## Licence

MIT, Copyright (c) 2026 Polisplexity. Licence text is included in the wheel.
No third-party datasets or runtime assets are bundled. Runtime engines, data
licences, and permissions are managed separately.

This is a prerelease. No stable release, publication, or independent
qualification has occurred.
