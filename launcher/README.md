# Install the Urban MCP launcher

Use Python 3.11 or newer with pip and venv. The development wheel `urban_mcp-0.5.0.dev4-py3-none-any.whl` runs a small electricity demand analysis over stdio. The starter runs offline with the Python standard library. It needs no account, model provider, Docker installation, Toolkit or source checkout. The optional [provisioned runtime](#use-an-existing-runtime) adds access to installed case modules.

## Build and transfer

From a clean source checkout, build once on a machine that can install the build backend in [pyproject.toml](../pyproject.toml). The package has no runtime dependencies. No published package or release tag is assumed.

```sh
python -m pip wheel --no-deps --wheel-dir .urban-mcp/dist .
python -m pip hash .urban-mcp/dist/urban_mcp-0.5.0.dev4-py3-none-any.whl
```

Keep the SHA-256 locally. Transfer only the wheel to a separate working directory, verify its hash against the trusted build record and run the installation commands from that directory. To repeat the build offline, cache Hatchling 1.27.0 and its dependencies for the build interpreter first, then pass `--no-index --find-links PATH_TO_CACHE` to the wheel command.

## Install and run

Use a dedicated virtual environment. Keep projects, input files, outputs and runtime data outside it.

```sh
python -m venv .venv
```

Activate with `. .venv/bin/activate` on POSIX or `.\.venv\Scripts\Activate.ps1` in PowerShell. Alternatively, call the executables directly from that environment's `bin` or `Scripts` directory.

```sh
python -m pip install --no-index --no-deps ./urban_mcp-0.5.0.dev4-py3-none-any.whl
urban-mcp version
urban-mcp doctor --json
urban-mcp serve
```

The server waits for newline-delimited MCP messages on standard input. Stop the manual session before connecting a client. Set its stdio command to the installed executable's absolute path (`.venv/bin/urban-mcp` or `.venv\Scripts\urban-mcp.exe` under your installation directory) with one argument, `serve`. Leave `URBAN_MCP_MODULES` unset. The client can discover `urban_catalog` and `starter_load_summary`. Ask it to find the peak shared demand in the synthetic example.

To run the same calculation without an AI client in PowerShell or a POSIX shell, use the one-shot interface.

```sh
echo '{"name":"starter_load_summary","arguments":{}}' | urban-mcp call
```

[The fixture](urban_mcp_launcher/example.json) contains four invented 15-minute mean imports per building. School and library demand together peak at **8 kW** at 08:30 UTC on 1 January 2026. The hour totals **6.5 kWh**. Polisplexity distributes this synthetic fixture under the repository's [MIT license](../LICENSE). Doctor checks its SHA-256 and the two expected results.

To supply your own anonymous values, pass one complete profile. Here the two hourly means total 1.6 kWh and peak together at 0.9 kW.

```sh
echo '{"name":"starter_load_summary","arguments":{"profile":{"start_utc":"2026-01-01T00:00:00Z","interval_minutes":60,"unit":"W","series":{"a":[300,150],"b":[400,750]}}}}' | urban-mcp call
```

Use 2 to 12 lowercase site IDs and equal series lengths of at least two intervals, up to seven days. Use aligned UTC starts, 15 or 60 minutes, and nonnegative average W, kW or MW at whole-watt precision up to 1 GW per site. Missing or malformed profile fields return an error. Correct the input and call again in the same session. The launcher reads the packaged fixture or request in memory. A connected host may retain its own logs.

The starter reuses [the load case's interval calculations](../urban_mcp_load/profiles.py). It omits the historical dataset and the OpenDSS and pandapower checks of the [full case](../cases/electric-load/README.md). The results cannot determine feeder capacity, calibration or future demand.

## Use an existing runtime

To use case modules, pass `--runtime` **before** the command with an absolute path to a trusted, compatible runtime. The directory contains `cases/`, the selected module's adapters and Compose files, plus prepared inputs and catalogs in `.urban-mcp/`. Keep it separate from the virtual environment. Image builds, datasets and Toolkit remain operator-managed. The [gateway guide](../docs/unified-mcp.md) lists prerequisites and module names. With the BIM image built, a PowerShell example follows.

```powershell
$env:URBAN_MCP_MODULES = 'bim'
urban-mcp --runtime C:\Urban\urban-mcp refresh
urban-mcp --runtime C:\Urban\urban-mcp doctor --json
urban-mcp --runtime C:\Urban\urban-mcp serve
```

For a client, pass the same runtime argument and environment. With a runtime and no selection, the strict full profile applies. To return to the starter, omit `--runtime` and remove the module selection from the client or shell.

## Upgrade or remove

Stop the client. To upgrade, install the next trusted wheel in the same environment with `python -m pip install --no-index --no-deps --upgrade` followed by its path. Check `urban-mcp version` and `urban-mcp doctor` before reconnecting. To remove the launcher, run `python -m pip uninstall urban-mcp`. These operations manage the environment's package and console entry point. They leave external workspaces, images and catalogs in place.

## Repeat the wheel check

On the build machine run `python -I -B tools/check_launcher.py .urban-mcp/dist/urban_mcp-0.5.0.dev4-py3-none-any.whl`. The script creates a disposable environment, installs the wheel offline, negotiates MCP, discovers tools, checks the sample and error recovery with supplied values, reinstalls the same wheel through pip's upgrade path, uninstalls and checks an external study file. It prints the wheel hash. See the [test record](../MASTER_TEST_RECORD.md) for the observed platforms and limits.
