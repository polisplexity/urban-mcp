# Install the Urban MCP launcher

Use Python 3.11 or newer with pip and venv. The development wheel `urban_mcp-0.5.0.dev6-py3-none-any.whl` runs a small electricity demand analysis over stdio. The starter runs offline with the Python standard library. It needs no account, model provider, Docker installation, Toolkit or source checkout. The optional [provisioned runtime](#use-an-existing-runtime) adds access to installed case modules.

## Build and transfer

From a clean source checkout, build once on a machine that can install the build backend in [pyproject.toml](../pyproject.toml). The package has no runtime dependencies. No published package or release tag is assumed.

```sh
python -m pip wheel --no-cache-dir --no-deps --wheel-dir .urban-mcp/dist .
python -m pip hash .urban-mcp/dist/urban_mcp-0.5.0.dev6-py3-none-any.whl
```

Keep the SHA-256 locally. Transfer only the wheel to a separate working directory, verify its hash against the trusted build record and run the installation commands from that directory. To repeat the build offline, cache Hatchling 1.27.0 and its dependencies for the build interpreter first, then pass `--no-index --find-links PATH_TO_CACHE` to the wheel command.

## Install and run

Use a dedicated virtual environment. Keep projects, input files, outputs and runtime data outside it.

```sh
python -m venv .venv
```

Activate with `. .venv/bin/activate` on POSIX or `.\.venv\Scripts\Activate.ps1` in PowerShell. Alternatively, call the executables directly from that environment's `bin` or `Scripts` directory.

```sh
python -m pip install --no-index --no-deps ./urban_mcp-0.5.0.dev6-py3-none-any.whl
urban-mcp version
urban-mcp doctor --json
urban-mcp serve
```

The server waits for newline-delimited MCP messages on standard input. Stop the manual session before connecting a client. Leave `URBAN_MCP_MODULES` unset for the starter.

## Generate client settings

Run one of these commands in the environment where you installed the wheel. Choose Codex TOML or a JSON client that accepts the `mcpServers` layout.

```sh
urban-mcp setup --client codex --dry-run
urban-mcp setup --client json --dry-run
```

Both commands print a UTF-8 snippet to standard output. The dry run also reports validation on standard error. Omit `--dry-run` for just the snippet. Setup checks the installed executable and parses the generated settings back to verify the command, argument boundaries and any module selection. It never launches a server or opens a client profile.

Copy the `[mcp_servers.urban_mcp]` section into the Codex configuration or merge the `urban_mcp` object into your client's `mcpServers` map. Keep existing entries for other servers. If `urban_mcp` already exists, review and replace only that entry, including any old environment settings. Keep the command and arguments separate. The output contains local paths and belongs outside version control. Regenerate it if you move or reinstall the executable in a different location.

Reconnect the client and ask it to find the peak shared demand in the synthetic example. It should discover `urban_catalog` and `starter_load_summary`. The wheel check exercises both commands with a programmatic stdio client. Other JSON layouts and client-specific policy settings may require manual adaptation.

## Calculate and export

In PowerShell or a POSIX shell, start in a private working directory outside the environment. The one-shot command prints the full MCP result and saves its `structuredContent` object as UTF-8 JSON. Only the local caller chooses the filename. The stdio server accepts no export path for this tool.

```sh
echo '{"name":"starter_load_summary","arguments":{}}' | urban-mcp call --output example.json
```

[The fixture](urban_mcp_launcher/example.json) contains four invented 15-minute mean imports per building. School and library demand together peak at **8 kW** at 08:30 UTC on 1 January 2026. The hour totals **6.5 kWh**. Polisplexity distributes this synthetic fixture under the repository's [MIT license](../LICENSE). Doctor checks its SHA-256 and the two expected results.

To check rejection and recovery, run the following two commands individually. The first has an incomplete profile. It returns an error with exit code 1 and creates no file. The second supplies two aligned hourly series. Open `demand.json` and check `energy_kwh` (1.6), `coincident_peak_kw` (0.9) and `peak_utc` (2026-01-01T01:00:00Z).

```sh
echo '{"name":"starter_load_summary","arguments":{"profile":{}}}' | urban-mcp call --output demand.json
```

```sh
echo '{"name":"starter_load_summary","arguments":{"profile":{"start_utc":"2026-01-01T00:00:00Z","interval_minutes":60,"unit":"W","series":{"a":[300,150],"b":[400,750]}}}}' | urban-mcp call --output demand.json
```

Choose a new filename in an existing directory for each successful export. An existing file is never replaced. If an operation completes but the export fails, check standard output before repeating it. Keep sensitive results and site IDs outside Git.

Use 2 to 12 lowercase site IDs and equal series lengths of at least two intervals, up to seven days. Use aligned UTC starts, 15 or 60 minutes, and nonnegative average W, kW or MW at whole-watt precision up to 1 GW per site. Missing or malformed profile fields return an error. Correct the input and call again in the same session. The launcher reads the packaged fixture or request in memory. A connected host may retain its own logs.

The starter reuses [the load case's interval calculations](../urban_mcp_load/profiles.py). It omits the historical dataset and the OpenDSS and pandapower checks of the [full case](../cases/electric-load/README.md). The results cannot determine feeder capacity, calibration or future demand.

## Use an existing runtime

To use case modules, pass `--runtime` **before** the command with an absolute path to a trusted, compatible runtime. The directory contains `cases/`, the selected module's adapters and Compose files, plus prepared inputs and catalogs in `.urban-mcp/`. Keep it separate from the virtual environment. Image builds, datasets and Toolkit remain operator-managed. The [gateway guide](../docs/unified-mcp.md) lists prerequisites and module names. With the BIM image built, a PowerShell example follows.

```powershell
$env:URBAN_MCP_MODULES = 'bim'
urban-mcp --runtime C:\Urban\urban-mcp refresh
urban-mcp --runtime C:\Urban\urban-mcp doctor --json
urban-mcp --runtime C:\Urban\urban-mcp setup --client codex --dry-run
urban-mcp --runtime C:\Urban\urban-mcp serve
```

Setup includes the runtime path and the selected module names. It omits all other environment settings. If you need a specific Docker context, set it separately in the client environment. Use `doctor` to check prerequisites. With a runtime and no selection, the strict full profile applies. To return to the starter, omit `--runtime` and remove the module selection from the client or shell.

## Platform coverage

The offline starter has been exercised on Windows with Python 3.11 and Linux with Python 3.12. Use a CPython installation with pip and venv. The Linux wheel check can run without network access once the wheel is built. macOS, Windows on ARM and other Python versions have no recorded clean-install result for this build. Case-specific dependencies and AI host behavior need separate checks.

## Upgrade, roll back or remove

Stop the client. Keep the previously working wheel, its trusted hash and your existing client settings. To upgrade, install the next trusted wheel in the same environment with `python -m pip install --no-index --no-deps --upgrade` followed by its path. Check `urban-mcp version` and `urban-mcp doctor` before reconnecting.

To roll back, verify the previous wheel with `python -m pip hash` against the saved hash. For example, if you retained the 0.5.0.dev5 wheel, run these commands from its directory with the same environment active.

```sh
python -m pip install --no-index --no-deps --force-reinstall ./urban_mcp-0.5.0.dev5-py3-none-any.whl
urban-mcp version
urban-mcp doctor --json
```

Confirm the previous version and restore its client entry if it changed. Version 0.5.0.dev5 can still run `urban-mcp call` without the new export option. Keep existing JSON exports. If no trusted previous wheel is available, disconnect the entry and rebuild from the last known good source revision before reconnecting.

To remove the launcher, run `python -m pip uninstall urban-mcp`. These operations manage the environment's package and console entry point. They leave external workspaces, images and catalogs in place.

## Repeat the wheel check

On the build machine run `python -I -B tools/check_launcher.py .urban-mcp/dist/urban_mcp-0.5.0.dev6-py3-none-any.whl`. The script installs the wheel offline in a disposable environment with spaces in its path, an empty home directory and no inherited module selection or pip cache. It parses both settings formats and starts each generated command directly. Each session negotiates MCP, discovers tools, checks the sample and recovers from invalid input. The script repeats the corrected request with `call --output`, reads each export and compares the complete object with the live answer. It reinstalls the same wheel through pip's upgrade path, uninstalls and verifies that the study file and both exports remain byte-identical. It prints the wheel hash before the temporary directory is removed. See the [test record](../MASTER_TEST_RECORD.md) for the observed platforms and limits.
