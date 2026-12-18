# Install the Urban MCP launcher

Use Python 3.11 or newer with pip and venv. The development wheel `urban_mcp-1.0.0rc1-py3-none-any.whl` runs a small electricity demand analysis over stdio. The starter runs offline with the Python standard library. It needs no account, model provider, Docker installation, Toolkit or source checkout. The optional [provisioned runtime](#use-an-existing-runtime) adds access to installed case modules.

## Build and transfer

From a clean source checkout, build once on a machine that can install the build backend in [pyproject.toml](../pyproject.toml). The base package has no runtime dependencies. The optional `geo` extra enables [study boundaries](#set-a-study-area). No published package or release tag is assumed.

```sh
python -m pip wheel --no-cache-dir --no-deps --wheel-dir .urban-mcp/dist .
python -m pip hash .urban-mcp/dist/urban_mcp-1.0.0rc1-py3-none-any.whl
```

Keep the SHA-256 locally. Transfer only the wheel to a separate working directory, verify its hash against the trusted build record and run the installation commands from that directory. To repeat the build offline, cache Hatchling 1.27.0 and its dependencies for the build interpreter first, then pass `--no-index --find-links PATH_TO_CACHE` to the wheel command.

## Install and run

Use a dedicated virtual environment. Keep projects, input files, outputs and runtime data outside it.

```sh
python -m venv .venv
```

Activate with `. .venv/bin/activate` on POSIX or `.\.venv\Scripts\Activate.ps1` in PowerShell. Alternatively, call the executables directly from that environment's `bin` or `Scripts` directory.

```sh
python -m pip install --no-index --no-deps ./urban_mcp-1.0.0rc1-py3-none-any.whl
urban-mcp version
urban-mcp doctor --json
urban-mcp serve
```

The server waits for newline-delimited MCP messages on standard input. Stop the manual session before connecting a client. Leave `URBAN_MCP_MODULES` unset for the starter.

For build instructions, recorded digests, and the full rehearsal procedure see
[../docs/candidate.md](../docs/candidate.md).

## Try Streamable HTTP on one computer

The HTTP development endpoint now requires a local test issuer. It uses [Bearer headers and challenges](https://www.rfc-editor.org/rfc/rfc6750.html#section-3) and an offline snapshot of [token metadata](https://www.rfc-editor.org/rfc/rfc7662.html#section-2.2). There is no token endpoint, external identity provider, online introspection, refresh or TLS. This is a loopback test of resource access. Use only disposable identities and synthetic inputs on an isolated machine. Never forward the port or supply a real provider token.

### Start an authenticated client test

From the repository root, [build the wheel](#build-and-transfer) and run the following command. It launches the installed CLI, provisions separate test identities in memory, exercises permitted and denied operations, closes the sessions and stops the test servers.

```sh
python -I -B tools/check_launcher.py .urban-mcp/dist/urban_mcp-1.0.0rc1-py3-none-any.whl
```

For your own integration, the local parent process acts as the trusted operator. Create a fresh issuer per launch. For example, the following code prepares the calculation client's header and a separate server snapshot in memory using the installed wheel.

```python
from urban_mcp_launcher.http_auth import LocalIssuer

issuer = LocalIssuer()
token = issuer.issue("synthetic-analyst", "test-client", ["discovery", "jobs:run"])
client_headers = {"Authorization": "Bearer " + token}
server_input = issuer.snapshot()
```

Launch `urban-mcp serve-http --grants-stdin` with a private stdin pipe. Write only the bytes in `server_input` and close the pipe. Read the printed URL including `/mcp` from stdout. The server starts only after reading the configuration. Keep the token in the client. Never print the headers or snapshot, save them to disk, pass them as command arguments or reuse the snapshot on another listener. The [wheel check](../tools/check_launcher.py) shows the pipe and request sequence.

Each snapshot contains a fresh UUID audience, SHA-256 digests and grant metadata. The launcher accepts up to 64 grants in 64 KiB. The default lifetime is five minutes with a one-hour maximum. Each POST and DELETE must carry the original session's bearer. The server checks the digest, active status, issuer, audience, expiration and required scope before routing. A session ID alone cannot authorize a call. Missing or invalid tokens receive HTTP 401, insufficient scope receives HTTP 403 and a different valid grant cannot reuse a session. On expiry, start a new test with a new issuer and session.

| Scope | Operations |
|---|---|
| `discovery` | Required to initialize. Allows session control, ping, listing and `urban_catalog`. Discovery lists the installed surface, including operations the caller cannot execute. |
| `projects:read` | List and select temporary projects. Selection changes only this session. |
| `projects:write` | Create a temporary project. Read access requires a separate scope. |
| `jobs:run` | Run `starter_load_summary` with the bundled example or a supplied synthetic profile. |
| `jobs:run` and `projects:write` | `run_load_calculation` |
| `projects:read` | `get_run_artifact`, `resources/read` for artifact URIs |
| `projects:write` | `delete_run_artifact` |

Add `--scratch-projects` to the existing HTTP server command, then call `create_project`, `select_project`, and `run_load_calculation` with a `project_id` and a load profile. Retrieve results with `get_run_artifact` using `project_id` and `run_id` or with `resources/read` on the receipt URI. Verify the SHA-256 digest of the exact UTF-8 resource text against the `receipt_hash`. Remove artifacts with `delete_run_artifact`.

Each session receives its own temporary directory for project metadata and holds calculated artifacts in memory only. Projects and results are private to the session that created them, the workspace is discarded at normal close, reconnection starts empty, and a crash may leave temporary files on disk. The workspace accepts up to 100 live artifacts per project and 200 per session. Use stdio for persistent projects and GIS work, and note that HTTP rejects operator storage, runtimes, engine flags, and `URBAN_MCP_MODULES` regardless of this flag.

Only `--bind 127.0.0.1` is accepted. The default `--port 0` selects a free port. The endpoint uses one request per HTTP/1.1 connection and retains MCP state across connections. It provides JSON responses without streaming events, replay or browser CORS support. Stop the listener with Ctrl+C.

#### Launcher workflow, parameters and limits

The launcher exposes four MCP tools for load sweep jobs under authenticated
local HTTP. Start the launcher with `--scratch-projects` and create and select a project
before calling any tool.

**`submit_load_job`** accepts these fields.

- `project_id` — string, the selected project
- `request_id` — 1–64 characters, ASCII letters, digits, underscore or hyphen
- `profile` — object containing `start_utc`, `interval_minutes`, `unit` and
  `series` (a mapping of site names to numeric arrays)
- `site` — string matching `[a-z][a-z0-9_]{0,23}`, names the sweep target
- `timeout_ms` — integer 1–30000, cooperative deadline in milliseconds

Returns `job_id` and initial `state`. Resubmitting an identical payload for
the same `request_id` within the session (`project_id`, `request_id`) returns the existing job. A changed
payload for the same `request_id` is rejected.

- **`load_job_status`** (`project_id`, `job_id`) returns `completed`, `total` and `state`.
- **`load_job_result`** (`project_id`, `job_id`) returns metrics when the job reached success state.
- **`cancel_load_job`** (`project_id`, `job_id`) stops a running job and preserves any terminal state.

Status and result require `projects:read`. Submit and cancel require both
`jobs:run` and `projects:write`.

Limits — one running job per session, up to 32 accepted jobs including terminal
per session, no job files, no resume across sessions.

**Minimal synthetic example**

Profile — `start_utc` 2026-01-01T00:00:00Z, `interval_minutes` 60, `unit` W,
`series` with site a carrying [1000, 2000] and site b carrying [0, 2000].
Sweep target site b.

Expected result — `baseline_coincident_peak_kw` 4,
`best_coincident_peak_kw` 3, `best_shift` 1 interval,
`best_shift_energy_kwh` 5.

No calibration, forecast or operating advice is provided. Synthetic scenario
arithmetic only.

### Client exchange

1. POST one JSON-RPC `initialize` request with client information, capabilities and protocol version. The endpoint negotiates 2025-11-25, 2025-06-18 or 2025-03-26. Include the client Authorization header from the first request onward. Send `Content-Type: application/json`, `Accept: application/json, text/event-stream` and a fixed content length. Requests are limited to 1 MiB with a 16 KiB header limit. Use the printed host and port exactly.
2. Save the returned `Mcp-Session-Id`. Send it and the negotiated `MCP-Protocol-Version` on subsequent requests. POST `notifications/initialized` without an ID and expect HTTP 202. Then call `tools/list` or `tools/call`. For a caller-supplied example, send the following request body.

```json
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"starter_load_summary","arguments":{"profile":{"start_utc":"2026-01-01T00:00:00Z","unit":"W","interval_minutes":60,"series":{"a":[1000,2000],"b":[2000,0]}}}}}
```

3. Check for a coincident peak of 3 kW and energy of 5 kWh. To interrupt an outstanding call, POST `notifications/cancelled` with its `requestId` on the same session. A cancelled call can finish with HTTP 204. Closing the TCP socket alone neither cancels nor replays the operation. Synchronous calculations can finish before a cancellation takes effect.
4. DELETE the same URL with the bearer and session headers to end the session. A subsequent call with the removed ID returns HTTP 404. Initialize a new session to continue. The server permits 16 sessions, four outstanding calls per session and expires idle sessions after ten minutes.

The default policy rejects any request carrying an `Origin` header. For a local client that sends one, allow its exact origin with an option such as `--origin http://127.0.0.1:8123`. This allows that header value in addition to requests without an Origin header. A different origin or Host receives HTTP 403. GET and other unsupported HTTP methods receive HTTP 405.

The [wheel check](#repeat-the-wheel-check) compares complete HTTP and stdio results on the installed starter. The [socket tests](../tests/test_streamable_http.py) exercise separate sessions, cancellation and shutdown with an instrumented router.

### Check the listener and recover local projects

Urban MCP exposes two read-only probe endpoints on the same local loopback authority as `/mcp`. Set the same `Host` header required by `/mcp` and the same `Authorization` header. The `discovery` scope is required. Send no body, query string or session header.

`GET /healthz` returns `200` with `{"alive": true}` whenever the listener process is running.

`GET /readyz` runs a synthetic built-in starter calculation only and returns `200` with `{"ready": true, "starter": "available", "qualified": false}` when the built-in starter has passed its internal calculation, or `503` with `{"ready": false, "starter": "unavailable", "qualified": false}` otherwise. The field `qualified` is always `false`. Both responses carry `Cache-Control: no-store`. No optional runtime checks are performed.

Each listener instance emits at most 16 event lines to stderr. Each line has the form `event=CATEGORY` followed by a newline.

- `event=authentication-failure` — HTTP 401
- `event=access-denied` — HTTP 403
- `event=starter-unavailable` — HTTP 503 with unavailable starter
- `event=server-error` — other 5xx
- `event=mcp-error` — HTTP 200 with JSON-RPC top-level `error` or nested `result.isError` true

No user data, field values, or status numbers appear in events. No events are written for ordinary successes.

Run `urban-mcp --runtime ABSOLUTE_PATH doctor --json` to inspect a runtime location. A missing path causes exit code 2 before any JSON is written.

HTTP scratch projects are ephemeral and are not backed up here. The following steps apply only to the persistent local stdio projects tree.

**Backup** Stop all writers before proceeding.
Keep the trusted current wheel, its hash, any prior compatible wheel and its hash, and the current settings file in a known location.
Copy the entire private project root to an offline location using a trusted copy tool that rejects symbolic links and compares relative paths and digests after copying.
Record the SHA-256 digest of every file by relative path. Record the directory listing.

**Restore** Restore by copying the preserved tree into a separate new private directory. Do not overwrite any existing path in the destination. Compare the SHA-256 digests of every file in the restored copy against the recorded digests. Compare the directory listing of the restored copy against the recorded listing. Both comparisons must match before proceeding. Run `urban-mcp --projects-root ABSOLUTE_PATH setup --client json` to print connection settings only. Load the printed settings in your client, connect and confirm `list_projects`, `select_project` and `list_projects` again.

**Rollback** Install the verified previous wheel, make a fresh copy of the matching backup, verify SHA-256 again and reconnect.

## Generate client settings

Run one of these commands in the environment where you installed the wheel. Choose Codex TOML or a JSON client that accepts the `mcpServers` layout.

```sh
urban-mcp setup --client codex --dry-run
urban-mcp setup --client json --dry-run
```

Both commands print a UTF-8 snippet to standard output. The dry run also reports validation on standard error. Omit `--dry-run` for just the snippet. Setup checks the installed executable and parses the generated settings back to verify the command, argument boundaries and any module selection. It never launches a server or opens a client profile.

Copy the `[mcp_servers.urban_mcp]` section into the Codex configuration or merge the `urban_mcp` object into your client's `mcpServers` map. Keep existing entries for other servers. If `urban_mcp` already exists, review and replace only that entry, including any old environment settings. Keep the command and arguments separate. The output contains local paths and belongs outside version control. Regenerate it if you move or reinstall the executable in a different location.

Reconnect the client and ask it to find the peak shared demand in the synthetic example. It should discover `urban_catalog` and `starter_load_summary`. The wheel check exercises both commands with a programmatic stdio client. Other JSON layouts and client-specific policy settings may require manual adaptation.

## Create and reopen projects

To enable local projects, create a dedicated private directory outside the installation and source checkout. Give the launcher its absolute path with `--projects-root` before the command. The following examples use your home directory. Choose a new folder that only you control.

PowerShell

```powershell
$projects = Join-Path $HOME 'Urban studies'
New-Item -ItemType Directory -Path $projects
urban-mcp --projects-root "$projects" setup --client codex --dry-run
```

POSIX shell

```sh
projects="$HOME/Urban studies"
mkdir -m 700 "$projects"
urban-mcp --projects-root "$projects" setup --client json --dry-run
```

Use the generated entry in your client and reconnect. Both client formats work with either shell. The directory must already exist and be writable. Setup and discovery leave its contents untouched. The option works with the offline starter and alongside `--runtime`. Omitting it leaves the project tools disabled.

| MCP tool | Arguments | Result |
|---|---|---|
| `create_project` | `{"name":"North district"}` | Versioned metadata and a new `project.project_id`. Names may repeat. |
| `list_projects` | `{}` | Metadata for this root, the current `selected_project_id` and an `unavailable_count` for unreadable project entries. |
| `select_project` | The `project_id` string from the chosen record, in an object with that key | Reopens that project and selects it for this connection. |

For example, ask your AI to create two studies, list them and select the first by its returned ID. Create and list leave the selection alone. An invalid selection returns an error and preserves the last selection. Every new connection starts with no selection, including each standalone `call`. Reopen by ID after reconnecting. A name is a display label of 1 to 80 printable characters without surrounding whitespace.

Each project directory uses a generated 32-character lowercase hexadecimal ID. Its `project.json` stores schema version 1, the matching ID, display name and UTC creation time. The separate `inputs`, `prepared` and `outputs` directories start empty. Preserve the entire directory when backing up a study. Inconsistent records and linked project directories are rejected. Inspect unavailable entries locally before restoring from backup.

Every client with this root can list its project metadata and explicitly select any of its projects. Use separate roots and OS permissions for separate trust groups. Keep the local filesystem under operator control during use. These tools do not protect against another process replacing files during a request. Selection does not redirect existing case workspaces or the command-line export destination.

Check [analysis readiness](#check-analysis-readiness) to identify missing inputs and local dependencies before running an operation.

## Set a study area

Install the optional geometry libraries in the launcher's environment. For offline use, prepare the binary wheels on a connected machine with the same platform, architecture and Python version. From the folder containing the development wheel, run the first command there. Transfer the resulting folder with the launcher wheel and run the second command in the target environment.

```sh
python -m pip download --only-binary=:all: --dest geo-wheels "./urban_mcp-1.0.0rc1-py3-none-any.whl[geo]"
python -m pip install --no-index --only-binary=:all: --find-links geo-wheels "./urban_mcp-1.0.0rc1-py3-none-any.whl[geo]"
```

Reconnect with `--projects-root`. The server advertises `set_study_area` when it can load Shapely and pyproj. Select the project first. In the **same MCP session**, pass its returned ID as `project_id` and the following synthetic object as `boundary`. The example uses invented coordinates and names.

```json
{
  "name": "Valley",
  "source_id": "Synthetic triangle v1",
  "license": "MIT",
  "municipal_code": "0001",
  "crs": "EPSG:4326",
  "units": "degree",
  "geometry": {
    "type": "Polygon",
    "coordinates": [[[-75, 45], [-74, 45], [-75, 46], [-75, 45]]]
  }
}
```

For code or name lookup, put a UTF-8 JSON array of boundary objects in the selected project's `inputs/boundaries.json`. Supply `project_id` and `municipal_code` or `name` instead of `boundary`. Codes are exact strings with leading zeros preserved. Names use Unicode normalization and case-insensitive matching. Supplying both narrows the match. An ambiguous name requires a unique selector or an explicit polygon. The server performs no remote lookup. It does not certify official codes or usage rights.

Give each source a stable `source_id` identifying the asset and edition. Include `license` and `municipal_code` when available. Use a 2D Polygon or MultiPolygon with closed rings, at most 50,000 positions and a two-axis EPSG CRS. Supply x then y, meaning longitude then latitude for geographic `degree`, or easting then northing for projected `m`. Split antimeridian crossings first. The tool checks coordinate structure, geographic ranges, CRS units and polygon topology. It does not repair geometry, convert units, reproject coordinates or verify that the declared CRS is appropriate for the location.

Each success adds a numbered directory under `prepared/study-areas/`. Its `area.json` holds the full boundary and versioned receipt. The catalog and each receipt are limited to 8 MiB. Reopening returns the latest summary and verifies the hashes. The boundary SHA-256 covers geometry, CRS and units in sorted compact JSON. Coordinate order and numeric representation matter. The record SHA-256 also covers source fields, project ID, timestamp and revision. These checks detect changes, without authenticating the source. Keep prior revisions intact and use a single writer per project.

To exercise both input methods, run the [wheel check](#repeat-the-wheel-check) with the additional argument `--geo-wheels` followed by the local dependency folder. It verifies rejection of ambiguous names, missing CRS and invalid geometry, then selects by code and reopens the project.

## Discover data sources

After selecting a project and setting its boundary, call `discover_data_sources` with the project ID and the confirmed two-letter country code in uppercase. For example, a client with a selected León project can send the following tool arguments, substituting its actual ID.

```json
{"project_id": "0123456789abcdef0123456789abcdef", "country_code": "MX"}
```

This read-only search works offline. It reads the current study revision and returns its hashes, the municipal code, candidates and gaps. For Mexico, `11020` yields state `11` and municipality `020` for manual lookup. A missing or malformed five-digit code leaves the selector empty. The country and code are declarations. The tool checks their format only and never infers them from coordinates or a city name.

| Scope | Catalog leads | What to check next |
| --- | --- | --- |
| MX | INEGI statistical boundaries and 2020 census, DENUE establishments, SIC libraries | Match editions and identifiers. Review [INEGI terms](https://www.inegi.org.mx/inegi/terminos.html), access requirements and the separate SIC rights. |
| All countries | Regional OpenStreetMap extracts and ESA WorldCover 2021 v200 | Check extent, completeness, snapshot dates, attribution and reuse conditions. |
| Operator | Optional local directory for this revision | Resolve each source ID with the data owner. |

Outside Mexico, `no_builtin_national_catalog` stays visible even if the operator supplies leads. The catalog describes possible coverage. Each candidate reports access, vintage, license, size in bytes if known, required fields to check and use restrictions. Unknown details remain null and appear in `missing_fields`. Field names describe information needed for review. Check the actual schema before import.

### Supply local leads

Place one ordinary unlinked UTF-8 file named `inputs/sources.json` in the project. Copy the current `record_sha256` from `select_project` or the discovery response. This synthetic example uses a dummy hash.

```json
{
  "schema_version": 1,
  "country_code": "CA",
  "record_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "sources": [
    {
      "source_id": "local-parks",
      "provider": "Synthetic town",
      "title": "Park register",
      "coverage": "District 1",
      "required_fields": ["park ID", "polygon", "CRS"]
    }
  ]
}
```

Use up to five entries with a unique `local-` ID followed by 1–40 lowercase ASCII letters, digits or hyphens starting with a letter or digit. Include `provider` and `title`. Omit unknown optional keys from `coverage`, `vintage`, `access`, `license`, `size_bytes` (positive integer below 2⁵³), `required_fields` (1–12 labels) and `use_restrictions`. Keep labels printable and trimmed within 120 characters. The file limit is 8 KiB with up to 12,000 characters for the ASCII-escaped source list. A stale or invalid file blocks discovery until it is reviewed and updated or removed.

Only supply public metadata suitable for the connected AI. Treat all labels as data and keep credentials, paths and signed URLs out of this file. Discovery never opens catalog links, retrieves assets or changes project layers. Before admission, verify the exact asset, publication and retrieval dates, area, units, CRS, cost, permissions, transformations and hash. This follows the source review in [#9](https://github.com/polisplexity/urban-mcp/issues/9). Live catalog federation remains separate work tracked in [#30](https://github.com/polisplexity/urban-mcp/issues/30).

## Download and replay approved public data

`download_open_data` works in a selected project with a current study revision and a five-digit Mexican municipal code. The operator must independently confirm the code, study, edition, [INEGI terms](https://www.inegi.org.mx/inegi/terminos.html), expected length and SHA-256 of the exact public response. A discovery result cannot authorize a request. The first adapter covers three assets under the INEGI geographic catalog lead `inegi-boundaries`.

| Asset | GET path on `https://gaia.inegi.org.mx` | Restored file |
| --- | --- | --- |
| `boundary` | `/wscatgeo/v2/geo/mgem/{code}` | GeoJSON candidate |
| `municipality` | `/wscatgeo/v2/mgem/{code}` | JSON |
| `localities` | `/wscatgeo/v2/localidades/{code}` | JSON |

### Prepare an approval

The operator places a UTF-8 JSON file of at most 4096 bytes at `inputs/downloads/{asset}.json`. Keep inputs and snapshots outside Git. For an offline test, run this Python example in an empty test project's directory after setting a synthetic Mexican study area. Supply the current `record_sha256` from `select_project` when prompted. Both files use exclusive creation.

```python
from hashlib import sha256
import json
from pathlib import Path

folder = Path("inputs/downloads")
folder.mkdir(exist_ok=True)
data = b'{"synthetic":1}'
approval = dict(schema_version=1, country_code="MX", record_sha256=input("Study record hash > "),
                asset="municipality", transport="local", license="INEGI free use",
                bytes=len(data), sha256=sha256(data).hexdigest())
with (folder / "municipality.bin").open("xb") as stream:
    stream.write(data)
with (folder / "municipality.json").open("x", encoding="utf8") as stream:
    json.dump(approval, stream)
```

The fixture exercises the approval format. It contains no publisher data. For an actual HTTPS retrieval, set `transport` to `https` in both approval and call, use independently reviewed values for the chosen asset and leave out the binary fixture. Exact byte counts must be between 1 and 8,388,608. Supply a lowercase hexadecimal SHA-256. Never include URLs, headers or credentials. The caller cannot change the host or select restricted downloads.

### Fetch, refresh and replay

Send this first call to `download_open_data` with the selected project's actual ID.

```json
{"project_id":"0123456789abcdef0123456789abcdef","asset":"municipality","mode":"fetch","transport":"local"}
```

- Keep the returned `snapshot_id`, the SHA-256 of the receipt. The receipt records the exact intended GET, study and source identity, terms, UTC timestamp and hashes of both approval and payload. A local fixture records `request_sent=false` and no HTTP status. Only an explicit HTTPS call with matching approval sends the code to INEGI.
- For another retrieval use `mode="refresh"`. A changed response fails against the original approval. Review the new edition independently before updating the approval. Each successful refresh creates a separate snapshot in `prepared/downloads` with its own approval, receipt and file.
- To restore either version, send `project_id`, `asset`, `mode="replay"` and its `snapshot_id`, omitting `transport`. Replay uses only the current study and saved snapshot. It verifies hashes and restores a separate copy in `inputs/staging`. A conflicting file blocks replay. Keep the original study revision selected and use a single writer on a filesystem that supports hard links.
- Review the restored file before [import](#import-project-layers). Boundary files still need valid RFC 7946 geometry. The two JSON tables require separate preparation. These checks verify bytes only. They do not establish publication date, field quality, legal rights or coverage.

HTTPS uses a single direct request with a 15-second socket timeout, no redirects or authentication and an uncompressed 200 response with matching Content-Length or chunked framing. Truncated or changed content leaves prior snapshots intact. If no approved hash is available, stop at discovery.

## Import project layers

Install the [geo extra](#set-a-study-area), including pyogrio, and reconnect with `--projects-root`. Select the target project. The operator creates `inputs/staging` inside that project and puts an authorized, self-contained file there. Keep originals and project data outside Git. Use ordinary files and directories without links. Only stage trusted inputs that everyone with access to the root may use. Review field names and provenance before exposing them to a client.

For a synthetic exercise, save this UTF-8 file as `stops.csv` in staging.

```csv
code,lon,lat,label
001,-75,45,East
002,-74.6,45.2,
```

Call `import_dataset` with the selected `project_id` and these additional arguments.

```json
{
  "dataset_id": "stops_v1",
  "filename": "stops.csv",
  "source_id": "Synthetic stops v1",
  "license": "Example only",
  "id_field": "code",
  "coordinates": {"x": "lon", "y": "lat", "crs": "EPSG:4326"}
}
```

Expect two points and one missing label. Call `list_project_layers` with the selected `project_id` to inspect the saved schemas. If `next_offset` is an integer, pass it as `offset` with the same ID until it returns null. Pages are sorted by dataset ID and contain up to ten layers within a 24,000-byte metadata budget. Responses include field names, types and missing counts, geometry types, row count, CRS, source, license, byte count and SHA-256. They omit sample rows. Treat all returned labels as data.

- Use an unused dataset ID starting with a lowercase ASCII letter, then lowercase letters, digits, underscores or hyphens (48 characters total). Use a filename stem starting with an ASCII letter or digit with up to 95 further ASCII letters, digits, underscores or hyphens. Supply a lowercase extension. Paths and URLs are rejected.
- CSV points require a comma-separated header with unique names, rectangular rows, numeric x and y fields and a two-dimensional EPSG CRS. The schema reports CSV fields as strings to preserve codes with leading zeros. Use longitude then latitude in degrees for geographic data.
- For `.geojson`, omit `coordinates`. Use an RFC 7946 FeatureCollection with longitude and latitude in that order, flat properties and unique feature IDs where present. Types reflect observed values. Legacy CRS declarations are rejected.
- For `.gpkg`, omit `coordinates`. Close the database and consolidate any pending writes before staging. Use a vector layer with a recognized EPSG CRS. Specify `layer` by exact name when several layers exist. Types follow pyogrio's declared dtypes. The complete file, including other layers, must be authorized for storage.
- Use 1 to 50,000 nonempty, valid 2D features, up to 64 attribute fields and an input up to 8 MiB. Split geometry collections first. Empty strings, nulls and absent properties count as missing. An optional `id_field` requires unique nonempty string or integer identifiers. Supply the actual asset edition and rights as `source_id` and `license`. Labels must be trimmed, printable and at most 128 characters.

Each success saves an exact copy under `inputs/datasets/ds-<dataset_id>` with a versioned manifest. The operator may then remove the staged copy. Listing rechecks manifest and file hashes. These checks help detect accidental changes. They cannot authenticate the source, verify usage rights, certify spatial coverage or correct the CRS. Use a single writer and leave snapshots intact. The optional wheel check with `--geo-wheels` exercises all three formats through stdio and lists the results again after restart.

## Check and transform coordinates

Use the [geo extra](#set-a-study-area), a selected project, a current boundary and an [imported layer](#import-project-layers). The synthetic triangle and stops above share EPSG:4326. For that example call `validate_dataset` with the selected `project_id` and these additional arguments.

```json
{
  "dataset_id": "stops_v1",
  "axis_order": "xy",
  "x_unit": "degree",
  "y_unit": "degree"
}
```

Read `validation.blockers` and `validation.planar_measurements_allowed`. Degrees cannot be treated as metres. For an explicit conversion, call `transform_coordinates` with the same project ID and the following arguments.

```json
{
  "dataset_id": "stops_v1",
  "axis_order": "xy",
  "x_unit": "degree",
  "y_unit": "degree",
  "target_crs": "EPSG:32618",
  "target_unit": "m"
}
```

The example uses WGS 84 / UTM zone 18N for these synthetic positions. Choose a CRS appropriate to your own site. Open the `coordinates` layer of the GeoPackage at `receipt.output`, relative to the selected project. The first stop should lie at easting 500000 m and northing 4982950.400 m. Each conversion gets a new directory under `prepared/coordinates` with a 32 MiB output limit and a separate `receipt.json`. The geometry layer links back by one-based `source_row` in imported feature order and, for GeoPackage inputs, `source_fid`. Attributes stay in the original snapshot.

The receipt records source and output hashes, layer, source, license, CRS, units, study revision, operation, software versions and the resulting extent in minimum x, minimum y, maximum x, maximum y order. Extents can reveal locations. Only share them with authorized clients. To check a saved conversion after reconnecting, select the same project and add `conversion_id` from the receipt to the original validation request. Keep the original source units. This checks the receipt and output hashes against the source and current study revision. A changed boundary requires a fresh check and conversion.

### How to interpret the checks

- Declare both axis units from the source documentation. Use `xy` for longitude then latitude in degrees, or easting then northing in metres. Mixed units, declared `yx`, unsupported CRS definitions and likely reversed coordinates block processing. The service never swaps axes automatically. It cannot detect every mislabelled column or row when both interpretations fit.
- The entire geometry must be covered by the study polygon, including its edges and excluding its holes. If the source and study CRS differ, request an explicit conversion. The service checks the transformed layer against the study boundary or projects a comparison copy into the study CRS when needed. No clipping or repair occurs.
- Use 2D EPSG systems with degrees or metres. Keep PROJ networking disabled. Operations require local resources and disallow ballpark transformations. The CRS area-of-use check compares vertices with the published bounding rectangle. Lines and polygons are transformed vertex by vertex without densification.
- Treat any tool error or blocked validation as a reason to stop measuring. Only covered, in-domain UTM data in metres can pass this planar coordinate check. Geographic and Web Mercator output can still be useful for display. A pass does not establish survey accuracy, calibration or fitness for a particular analysis.

## Import and crop a GeoTIFF

Install the [geo extra](#set-a-study-area) and reconnect with a private projects root. On minimal Linux installations check `python -c "import rasterio.warp"` in the launcher environment. The tested Debian image needed the system package `libexpat1` for `libexpat.so.1`. A missing raster library leaves the raster tools unavailable.

Select a project and put an authorized, self-contained classic GeoTIFF in its `inputs/staging` directory. Follow the [staging and ID rules](#import-project-layers) with the extension `.tif` or `.tiff`. Use a new dataset ID across all vector and raster layers. Consolidate external masks and auxiliary metadata first. The service reads only the supplied bytes.

For example, the synthetic wheel check uses a four-column, three-row grid with 30 m pixels. Call `import_raster` with the selected `project_id` and the following additional arguments for that fixture. For your file, supply the actual edition, rights and one declaration per band in file order. Include physical units in the role where applicable.

```json
{
  "dataset_id": "cover",
  "filename": "classes.tif",
  "source_id": "Synthetic v1",
  "license": "Example",
  "bands": [{"role": "cover", "semantics": "categorical"}]
}
```

Inspect `layer` or reopen with `list_project_layers`. The result includes the source hash, dimensions, embedded EPSG CRS, affine transform, pixel resolution and units, bounds (left, bottom, right, top) and per-band counts. Class keys are integer IDs represented as JSON strings. A cell is missing if its GDAL mask is zero, its value equals the declared NoData marker or its value is nonfinite. These conditions can overlap. Use `missing_pixels` for their union. `valid_zero_pixels` counts only unmasked zeros that are valid data. NoData zero excludes zeros. Nonfinite markers appear as strings.

To create a new single-band GeoTIFF, call `crop_raster` with the selected `project_id` and these additional arguments.

```json
{
  "dataset_id": "cover",
  "band": 1,
  "col": 1,
  "row": 1,
  "width": 3,
  "height": 2,
  "method": "none"
}
```

Bands start at 1. Columns and rows start at 0 in the upper left. The window must fit inside the raster. The example produces six cells, including one masked cell and two valid zeros. Open the project-relative `receipt.output` in GIS and keep the adjacent `receipt.json`. Each operation writes a new directory under `prepared/rasters`. The receipt records the request, source and output hashes, provenance, software versions and resulting grid. The source snapshot is unchanged.

Use `none` for a pixel-aligned crop without resizing. For a new grid over the same extent, specify both `out_width` and `out_height` and an explicit method. Use `nearest` for categorical data. Continuous data can also use `bilinear`, which produces floating-point values with NaN for missing cells. Nearest output uses an internal mask, so readers must honor it even when a stored sample is zero. The operation does not reproject or infer study-area coverage.

Limits are 8 MiB per input, 8 bands, 8,192 pixels per side, 4,194,304 samples per file and storage block, 256 distinct valid codes per categorical band and 24,000 bytes of import metadata. Use a north-up, unrotated grid with a two-dimensional EPSG CRS, unit scale and zero offset. Use 8-bit unsigned, 16- or 32-bit signed or unsigned integers for classes. Continuous bands may also use 32- or 64-bit floating point. Outputs are limited to 48 MiB. Palette styling, auxiliary tags and overviews are outside the crop contract. Confirm the publisher's class definitions and permissions before analysis.

## Check analysis readiness

After selecting a project, call `check_analysis_readiness` with its `project_id` for an overview. This tool is available even without the geo extra. It reports the current study revision, local library availability, imported layers and requirements for each operation. To read another page, repeat the call with `next_offset` as `offset` until it returns null. Type matches refer to the current page. A point layer alone cannot establish that its features are schools or services.

To check one request, include the same top-level `project_id` and supply the following additional arguments. This example uses the [synthetic stops](#import-project-layers) and [study triangle](#set-a-study-area).

```json
{
  "operation": "transform_coordinates",
  "arguments": {
    "dataset_id": "stops_v1",
    "axis_order": "xy",
    "x_unit": "degree",
    "y_unit": "degree",
    "target_crs": "EPSG:32618",
    "target_unit": "m"
  }
}
```

Read `operations.transform_coordinates`. With the matching boundary, layer and geo dependencies, this example should return `ready` and a `next_call` containing the tool name and complete arguments. Review those arguments before executing the call. No output is saved by the check. The server runs the operation's input checks again on execution. Storage capacity and successful publication are outside the preflight.

| Status | How to proceed |
|---|---|
| `blocked` | Read each blocker's `code`, `unmet` and `action`. Resolve the reported data, runtime, geography, use or parameter issue before retrying. |
| `needs_parameters` | Choose the intended dataset and supply the operation arguments. The server never selects a layer by name or position. |
| `ready` | Only the specified call passed preflight. For coordinate operations inspect `planar_measurements_allowed` and `measurement_blockers` separately. |

The local checks for `validate_dataset`, `transform_coordinates`, `crop_raster`, [`land_cover`](#measure-classified-land-cover), `service_inventory`, `nearest_service`, `export_results` and `read_result_page` use the same source checks and native operations as their corresponding tools. Supply their normal arguments except for the outer project ID. A projected layer or crop can be computed in memory during the check. A raster window check establishes no municipal coverage.

For [project walking](#run-a-project-walking-study), request the dedicated preflight. For [project SUMO](#run-a-project-sumo-comparison), enable the local solver and request `sumo_scenario`. For [project SWMM](#run-a-project-swmm-comparison), enable the drainage solver and request `swmm_scenario`. The server never substitutes a historical city or runs a reference model. For SUMO and SWMM, `interpretation_blockers` separately describes missing calibration evidence for predictive use. The report does not inspect historical workspaces.

### Operator restrictions

The operator may add a UTF-8 `inputs/use-restrictions.json` in the selected project. For example, the following file blocks cropping the `cover` dataset.

```json
{"schema_version": 1, "deny": {"cover": ["crop_raster"]}}
```

Use a dataset ID or `*` for all datasets. Each nonempty list contains operation names from the report or `*` for every operation. The server checks the file at preflight and again on direct project analysis calls. An unreadable, linked, malformed or oversized file (over 16 KiB) blocks those calls. Missing files impose no additional restrictions. The file cannot grant rights. Verify permissions independently before staging data. Metadata discovery, import and other workspaces remain separate. Use OS permissions and separate roots to control who can access project data.

## Guide an AI from project layers to GIS files

Connect your MCP client with [a private projects root](#create-and-reopen-projects) and [the geo extra](#set-a-study-area). The server lists the `project_gis_export` prompt and two JSON resources when vector exports are available. The prompt checks session state and returns instructions in a user message. Retrieving it never selects a project, imports data or writes an export. The client still has to invoke the tools and respect the user's permissions.

Start with this `prompts/get` parameter object.

```json
{"name":"project_gis_export","arguments":{"language":"es","goal":"inventory"}}
```

Use `en` or `es`. Choose `layer` for a vector copy or `inventory` for a district count and a separate district layer. Ask which outcome is wanted if unclear. Send all prompt arguments as strings. After `list_projects` and `select_project`, add the exact `project_id` and the user-confirmed `study_revision` from `study_area.revision`. Request the prompt again whenever the selection, boundary or inputs change.

| Situation | English example | Spanish example |
|---|---|---|
| Ambiguous area | “Count schools in León.” Ask which jurisdiction, boundary, source and date to use. Confirm the saved revision. | «Cuenta las escuelas de León». Pregunta qué jurisdicción, límite, fuente y fecha usar. Confirma la revisión guardada. |
| Missing districts | “I only have the school points.” Ask for authorized district polygons, source, license, CRS and a district key. | «Solo tengo los puntos de las escuelas». Pide polígonos autorizados, fuente, licencia, sistema de referencia y clave distrital. |
| Recovery | After approved staging and import, repeat discovery and preflight. After a disconnect, reselect and check for prior outputs before writing again. | Tras preparar e importar las capas autorizadas, repite la inspección y la comprobación previa. Si se corta la conexión, selecciona de nuevo el proyecto y revisa las salidas antes de repetir una escritura. |

Use `resources/read` with `urban://projects/gis-export/en` or `urban://projects/gis-export/es` for the full guidance and a **synthetic** request, sample arguments and qualified answer. These examples are never loaded as project data. Keep real names, identifiers and files private unless the connected client is authorized to receive them.

1. Inspect all pages of `list_project_layers` and `check_analysis_readiness`. A first page can be incomplete. Verify source rights, study hash, layer roles and field meanings. Confirm the exact category for an inventory. If the workflow is unavailable, check the project settings and dependencies.
2. Preflight the chosen operations with their exact arguments under `arguments`, keeping `project_id` at the outer level. Verify each `next_call` against the user's intent. Stop on a blocker. For the inventory, check both operations before publication. Each write is separate.
3. For counts, request [service_inventory](#count-registrations-by-district) with `export_csv` once. Read all count and audit pages without requesting another export. Use [export_results](#export-portable-gis-results) to save the whole district layer with its authorized key. Keep leading zeros when matching that key to `district_id` in `results.csv`. The GIS file has no joined counts and is never clipped.
4. Use `read_result_page` through the final page. Return project-relative paths, export ID, CRS, units, attribution, limits and source, study, output and manifest hashes. If local access is authorized, reopen both bundles and match counts, audit, keys and geometry. State any checks you could not perform. Only the vector export supports `read_result_page`.

### Repeat the synthetic district example

From the repository root, use the matching local binary dependencies prepared above.

```sh
python -I -B tools/check_launcher.py .urban-mcp/dist/urban_mcp-1.0.0rc1-py3-none-any.whl --geo-wheels geo-wheels
```

The [wheel check](../tools/check_launcher.py) uses a disposable project, six point rows and two EPSG:4326 polygons. One row has another category. Two rows with a repeated ID are excluded. The check compares both resources, verified calls, reopened GeoJSON, both CSVs and both manifests.

**English** — In this synthetic example district 01 has two school registrations, one with unknown access, and five registrations per 10,000 residents. District 02 has one registration. Its rate is unknown because population is missing. The separate district file contains both polygons. Registrations alone cannot establish public access, capacity or routes.

**Español** — En este ejemplo sintético el distrito 01 tiene dos registros escolares, uno con acceso desconocido, y cinco registros por cada 10 000 habitantes. El distrito 02 tiene un registro. Se desconoce su tasa porque falta la población. El archivo distrital separado contiene ambos polígonos. Los registros por sí solos no acreditan acceso público, capacidad ni rutas.

## Count services and find the nearest registration

With the [geo extra](#set-a-study-area), select a project and [import](#import-project-layers) your service points and district polygons or origin points. Use the study CRS and x/y axis order for every input. Districts must fit inside the study. Map the actual field names from your layers. The examples use the synthetic data in the [manual count test](../tests/test_project_services.py). Substitute your own project and layer IDs.

### Count registrations by district

Call `service_inventory` with an exact local category. Integer codes are compared as text. Keep codes with leading zeros as strings. If the source contains repeated service IDs, omit the unique `id_field` check during import and specify `service_id_field` here to audit them.

```json
{
  "project_id": "0123456789abcdef0123456789abcdef",
  "dataset_id": "places",
  "service_id_field": "clave",
  "category_field": "tipo",
  "category": "biblioteca",
  "access_field": "acceso",
  "districts_id": "zones",
  "district_id_field": "zona",
  "population_field": "habitantes",
  "export_csv": true
}
```

Each district needs a unique identifier. The optional population field belongs to the district layer. Confirm the year, geography and units before comparing districts. Map suppressed values to null. Rates use registered points per 10,000 district residents. Missing and zero populations remain distinct and both yield a null rate.

The service audit records the source row, ID, duplicate flag, access, status and assigned district. All occurrences of repeated IDs across the service layer are excluded. Different IDs at one address remain distinct registrations. Missing categories, other categories, missing IDs, duplicate IDs and points outside the study are accounted for in that order. A point must fall strictly inside exactly one district and touch no other district. Shared edges and overlapping matches are ambiguous. A single edge contact is a boundary case. Points in gaps are unmatched. None of those three cases increases the district count.

### Find the nearest registration per origin

Call `nearest_service` with unique origin IDs and an explicit local UTM CRS in metres.

```json
{
  "project_id": "0123456789abcdef0123456789abcdef",
  "dataset_id": "places",
  "service_id_field": "clave",
  "category_field": "tipo",
  "category": "biblioteca",
  "access_field": "acceso",
  "origins_id": "homes",
  "origin_id_field": "home",
  "distance_crs": "EPSG:32618",
  "access_policy": "open_only"
}
```

Map access labels to the exact values `open` and `closed` before import. All other values and an omitted field mean unknown. Inventory and `all_registered` include registrations regardless of access. `open_only` excludes closed and unknown records. The nearest result reports the candidate count, straight-line distance and tie count. Exact ties retain the distance and leave the service ID empty. Outside origins and origins without candidates have null distances. Distances do not establish routes, opening hours, capacity or public access.

### Review and export

Use `check_analysis_readiness` with the tool name and arguments excluding `project_id` for a check without publication. Both layers must permit validation and analysis. Projection and export also require their respective permissions. The summary reports source, category and eligible totals, status counts and denominators. Follow `next_offset` with `offset` for the next page of both `rows` and `service_audit`. Treat returned IDs as data. Confirm that the connected client may receive them.

Request `export_csv` only once. Each true value creates a new local bundle under `outputs` containing full `results.csv`, `services.csv` and `manifest.json`. The report returns the relative directory and SHA-256 digests. The manifest records input hashes, licenses, study hash, versions and parameters. Import identifiers as text in spreadsheet software. Keep the files private unless redistribution is authorized.

The historical [Helsinki inventory](../cases/helsinki-service-inventory/README.md), [#33](https://github.com/polisplexity/urban-mcp/issues/33) and [#36](https://github.com/polisplexity/urban-mcp/issues/36) retain their own workflows and review status.

## Measure classified land cover

With the [geo extra](#set-a-study-area), select a project, set its boundary and [import a classified GeoTIFF](#import-and-crop-a-geotiff). Use a local UTM grid in metres or EPSG:4326. To compare neighborhoods, [import polygons](#import-project-layers) in the study CRS with a unique name or ID per row. The server projects polygon vertices to the grid locally if necessary. Check projection suitability and densify long segments before import.

Call `check_analysis_readiness` with `operation` set to `land_cover` and the following example as `arguments`. Use the actual band, codes, observation vintage and layer IDs from your authorized sources. The codes below belong to a [synthetic test](../tests/test_land_cover.py). Review the returned `next_call` and invoke it to obtain results.

```json
{
  "dataset_id": "geo",
  "band": 1,
  "vintage": "Synthetic 2020",
  "classes": [
    {"code": 0, "label": "Trees", "kind": "tree", "color": "#008844"},
    {"code": 1, "label": "Water", "kind": "water", "color": "#3366cc"},
    {"code": 2, "label": "Bare", "kind": "other", "color": "#ffaa33"}
  ],
  "zones_id": "zones",
  "zone_field": "name",
  "export_map": true
}
```

- Use `list_project_layers` to check the one-based band and all valid codes. Supply up to 32 distinct integer codes, labels and colors. Use `tree`, `other_vegetation`, `water` or `other`. Gray `#808080` is reserved for missing pixels. A valid source code of zero counts normally.
- Omit both zone fields for a study total alone. Each zone is intersected with the study independently. Overlapping zones cannot be added together. Use up to 100 zones and 64 million window pixels times zone count. Pass `next_offset` as `offset` until null. Keep the same study revision and source hashes across calls.
- For an aligned query add `"window": {"col": 1, "row": 1, "width": 3, "height": 2}`. Offsets start at zero. A false `window_covers_study` indicates partial extent. Even full extent can contain gaps. Only cell centers strictly inside the polygons count. The tool never resamples the grid or assigns fractional cells.
- `share_valid` divides a class count by all valid pixels including water. `tree_share_nonwater` excludes water. Empty denominators yield null. The mask and NoData are combined once. Compare `selected_pixels`, `missing_pixels` and `valid_pixels` before interpreting a zero. Areas sum whole UTM grid cells or WGS84 geodesic quadrilaterals by latitude row. Pixel shares may differ from area shares.
- `export_map` creates a new local directory on each execution. Request it once and omit it when paging. Open `cover.tif` in a GIS with the accompanying `manifest.json` for the source legend, hashes, total and all zones. Index 0 is outside the study, 1 is missing and indices 2 onward map to the supplied classes in order. The map shows the study within the chosen window. The zone statistics are in the manifest.
- Verify classification quality, vintage and permissions separately. Mapped tree classes do not establish canopy density, legal zoning, public access or population exposure. The related [urban nature](https://github.com/polisplexity/urban-mcp/issues/17) and [Earth observation](https://github.com/polisplexity/urban-mcp/issues/24) research topics remain separate.

## Run a project walking study

Follow the [two-area walkthrough](../docs/municipal-transfer/README.md) to combine school and library records, walking scenarios and land cover in separate projects. It includes public synthetic inputs and the source requirements for the December León replay.

Use the [geo extra](#set-a-study-area), the [provisioned runtime](#use-an-existing-runtime) with the `local` module, a local Docker engine and the existing `urban-mcp-walking:dev` image. A PowerShell example for a private project root follows. Use the generated client settings and reconnect.

```powershell
$env:URBAN_MCP_MODULES = 'local'
urban-mcp --runtime C:\Urban\urban-mcp refresh
urban-mcp --runtime C:\Urban\urban-mcp --projects-root C:\Urban\projects setup --client codex
```

Select the project and set a study boundary containing the package centre. Use the recipe's exact `geographic_id` as the study's `municipal_code`. The walking model still uses its own study disk and network buffer. It does not clip routes to the project polygon or establish municipal coverage. Use **`project_walking_*`** for the selected project. The existing `walking_local_*` tools keep the separate synthetic grid. Historical Helsinki and Amsterdam tools keep their own workspaces.

### Bind a reviewed package

The operator places the five [local package files](../cases/two-city-walking/local-case.md) in the project's `inputs/walking/package` directory. Include only `case.lock.json`, `recipe.json`, `manifest.json`, `network.graphml` and `features.geojson`. Use ordinary unlinked files. Each metadata file is limited to 1 MiB and each data file to 250,000,000 bytes. Keep the reviewed graph and category tags intact. Schools and libraries share the feature file. Record each source separately, including edition, and retain the actual license, attribution and observation period in the package.

Write `inputs/walking/binding.json` alongside the package directory. This example uses the [synthetic fixture](../cases/two-city-walking/fixtures/synthetic-grid), geographic ID `fixture-01` and centre 3° E, 0.01° N. Run it from the selected project's directory after copying the package. Enter the study's current `record_sha256` from `select_project`. For your own data, supply the independently reviewed lock digest, sources and exact recipe connector limit.

```python
import json
from pathlib import Path

binding = dict(schema_version=1, record_sha256=input("Study record hash > "),
               lock_sha256="584d5b50ba339af72078995551c7886104e2cf0e64204171130654aade11097f",
               school_source="Synthetic schools", library_source="Synthetic library", max_snap_m=150)
with Path("inputs/walking/binding.json").open("x", encoding="utf8") as stream:
    json.dump(binding, stream)
```

Use printable source labels of 1–128 characters and keep the binding within 4096 UTF-8 bytes. Do not include credentials. Give the AI access only to data it may process. A policy entry `{"schema_version":1,"deny":{"walking":["walking"]}}` in `inputs/use-restrictions.json` blocks the package.

### Run and compare

Every call requires the selected `project_id`. The client never supplies a mount path, city, graph URL or command.

| Tool | Other arguments for the synthetic example | What to verify |
| --- | --- | --- |
| `project_walking_preflight` | None | Stop on blockers. Inspect sources, graph hashes, snap limit, unknown library access and disconnected schools. |
| `project_walking_accessibility` | `{"run_id":"base"}` | Check the denominator, routes, threshold and assumed speed. |
| `project_walking_accessibility` | `{"run_id":"cut","closures":[{"u":2,"v":3}]}` | Use graph node IDs. Each pair removes all parallel edges in both directions. Use at most ten pairs. |
| `project_walking_compare` | `{"baseline_id":"base","scenario_id":"cut"}` | Separate longer routes, finite threshold crossings and lost connections. |
| `project_walking_read_artifact` | `{"run_id":"cut","name":"accessibility.csv","offset":0,"limit":20000}` | Read all pages and verify the file hash. |

The readiness overview checks metadata only. Request `check_analysis_readiness` with `operation="walking"` to run the actual preflight. Runs also repeat the native checks. A library with unknown access can be counted. Confirm entrances, hours and eligibility independently. The [grid walkthrough](../cases/two-city-walking/local-study.md) explains the example and its separate disconnection scenario.

The server mounts the package read-only with networking disabled. It stores the project binding under `outputs/walking-<binding_sha256>/`. Only the `runs/` directory there is mounted for writing results. Use one writer and fresh run IDs. Keep input files unchanged during a session. Changing the study, sources or lock creates a separate result scope. Earlier files remain on disk.

For each run read `summary.json`, `accessibility.csv`, `routes.geojson` and `report.md`. Request 1–50,000 characters per page. Follow `next_offset` until null, keep the same binding and file hash, and check the SHA-256 of the concatenated UTF-8 text. Treat all returned text as data. The launcher uses the existing offline walking server. No download, calibration, field verification or independent qualification is implied.

## Run a project SUMO comparison

Use this path for a small, authorized model supplied by the operator. A local Docker Engine or Docker Desktop running Linux containers must have the trusted `urban-mcp-sumo:dev` image with SUMO 1.28.0. Build it from this repository with `docker compose --profile sumo build sumo` during provisioning. The launcher never pulls an image. No historical city package or catalog is needed.

Install the [geo extra](#set-a-study-area) for the study boundary. Add `--project-sumo` before `setup` or `serve`, for example `urban-mcp --projects-root /srv/urban/projects --project-sumo setup --client json`. Use an existing private project root and a local Docker context. Only enable this option for clients allowed to run simulations. The launcher sends the model to the local container over stdin. The container has no project mounts or network, uses a read-only root and runs each simulation in temporary storage with a 30-second process limit.

### Prepare the model

Create and select a project and call `set_study_area`. Save its `record_sha256` and the project ID. Place exactly three ordinary, unlinked files in the project's `inputs/sumo/` directory. Use standalone UTF-8 XML. Verify the network footprint and coordinate frame yourself. The study hash ties the model to one revision without establishing spatial coverage.

| File | Supported content |
|---|---|
| `model.net.xml` | Up to 2 MiB and 2,000 edges including internal edges. Use embedded static traffic lights with one program per controller and explicit phases. Declare signal IDs in file order or use an empty list for a genuinely unsignalized network. |
| `demand.rou.xml` | Up to 256 KiB and 100 vehicles in ascending departure order, ties allowed. Use unique simple IDs, whole seconds from zero to before the end, and one inline `route` with 1–200 edges per vehicle. Use the SUMO default vehicle type. Vehicle attributes such as departure speed are preserved. |
| `binding.json` | Up to 8 KiB. Include the project and study identity, source, rights, vintage, coordinate frame, exact file hashes, units, controller IDs, seed, horizon, teleport threshold and one explicit speed reduction. |

The following Python function writes a binding for the [synthetic grid check](../tools/check_project_sumo.py) after both XML files are present. For an operator model use `kind="operator_model"` and substitute the actual source, license, date, coordinates, controller IDs and experiment settings. Keep each source label within 128 printable characters. Never discard required input files, vehicle types, stops, dynamic signal programs or processing settings to fit this profile. Models requiring them need a different workflow.

```python
from hashlib import sha256
import json
from pathlib import Path


def bind_grid(project, record_sha256):
    project = Path(project)
    folder = project / "inputs" / "sumo"
    model = dict(
        schema_version=1, project_id=project.name, record_sha256=record_sha256,
        kind="synthetic", source_id="Generated test grid and six synthetic departures",
        license="Example only", vintage="Synthetic", coordinate_frame="Local Cartesian",
        network_sha256=sha256((folder / "model.net.xml").read_bytes()).hexdigest(),
        demand_sha256=sha256((folder / "demand.rou.xml").read_bytes()).hexdigest(),
        units=dict(distance="m", speed="m/s", time="s"), signal_ids=["B1"],
        seed=37, end_s=120, teleport_s=300, change=dict(edge="B1C1", speed_m_s=4),
    )
    with (folder / "binding.json").open("x", encoding="utf8") as stream:
        json.dump(model, stream)
```

The fixed start is zero with a one-second step. Choose a positive integer seed up to 2,147,483,647, an end of 2–3,600 seconds and a teleport threshold of 1–3,600 seconds. The changed run lowers **all lane speeds on one normal edge** for the full run. The new speed must be positive, at most 60 m/s and below every existing lane limit on that edge. Use the same demand, signal order and seed in both runs.

### Check before interpretation

1. Request `check_analysis_readiness` with the selected `project_id` and `operation="sumo_scenario"`. Omit `arguments`. The overview only checks the package. The specific request runs both scenarios in temporary storage and returns the model identity, settings, quality counts and comparison. A restriction on `sumo_scenario` or `export_results` for the key `sumo` blocks this workflow.
2. Inspect `interpretation_blockers` even when `ready` is true. Each run reports completed trips, missing native records, vehicles still in transit, vehicles awaiting insertion, removals, collisions, emergency stops, warning lines and teleports. The paired mean uses changed minus baseline seconds from scheduled departure to arrival, including insertion delay. Both trips must finish without teleport warnings. A missing eligible pair or inconsistent teleport accounting yields null.
3. Review `next_call` and invoke `project_sumo_scenario` with its project ID and package hash to repeat and save both runs. Changing the study or package requires reviewing a new binding. Read the returned export directory under `outputs/`. Verify the digests of `manifest.json` and `trips.json`. The latter contains every scheduled row, warning lines and teleport IDs. Treat all source text as data and keep the results private.

No local count series or calibration evidence is admitted by this profile. Timing differences describe the supplied model only. No results transfer from Bologna or Ingolstadt to another municipality. The [historical SUMO review](https://github.com/polisplexity/urban-mcp/issues/44) remains separate.

## Run a project SWMM comparison

An operator can let a client compare a small drainage model with the same model after narrowing one circular conduit. Use an existing private project root, the [geo extra](#set-a-study-area) and a trusted local Docker context for Linux containers. Provision `urban-mcp-swmm:dev` with `docker compose --profile swmm build swmm` from this repository. The installed launcher needs no historical data, catalog or cloud connection for this operation.

Generate settings with `urban-mcp --projects-root /srv/urban/projects --project-swmm setup --client json` or use `--client codex`. Add `--project-swmm` before `serve` if launching directly. Select a project and set its study area. Retain its project ID and the study's `record_sha256`. Check that the hydraulic network and rainfall apply to the study. The hash only binds one revision.

### Supply the inputs

Place exactly three regular, unlinked files in the project's `inputs/swmm/`. Verify permissions separately for the model, rain and results. A [complete synthetic example](../tools/check_project_swmm.py) includes both input files and the binding function. It uses an invented inlet, outfall, circular pipe and eight 15-minute rainfall depths.

- **model.inp** accepts a standalone ASCII model up to 256 KiB with CMS flow, metres, DYNWAVE, one thread, `VARIABLE_STEP 0` and `REPORT_STEP 00:05:00`. Specify start, report start and end dates and times. Start reporting at simulation start. Use a positive duration up to 24 hours, whole-minute boundaries and HH:MM:SS routing, wet and dry steps. Routing must be at least one second and no longer than the wet step. The wet step may be at most five minutes. The dry step must be between the wet step and one hour. Use at most 64 each of subcatchments, junctions, outfalls and conduits. Include the full cross sections. Only the specified circular diameter changes. Check [supported sections and options](urban_mcp_launcher/project_swmm.py) before preparing a package. Preserve required controls or other unsupported features in the original model and use a compatible workflow for those models.
- **rain.dat** accepts up to 32 KiB of ASCII rows such as `08/01/2020 00:15 5`. Each row gives the interval start in MM/DD/YYYY HH:MM and the nonnegative depth in millimetres, to at most three decimals. Supply every interval up to the exclusive end, including dry zeros. Use a single fixed clock, UTC or UTC±HH:MM. Do not silently fill gaps or switch offsets within an event.
- **binding.json** accepts up to 8 KiB. Declare source IDs, licenses, model vintage and coordinate frame, model and rain kinds, station, clock, units and the change. Use the exact project and study identifiers and SHA-256 of each input. The example below writes the binding for the synthetic model only. For supplied data, declare `operator_model` and use `observed` for rainfall only when observations support that label. Substitute the actual sources, rights and settings.

Use a single volume gauge for every catchment. The following two sections link the example to its only external file. Supported intervals are `0:05`, `0:15`, `0:30` and `1:00`. Additional external paths and hotstarts are rejected.

```text
[RAINGAGES]
RG VOLUME 0:15 1 TIMESERIES P
[TIMESERIES]
P FILE "rain.dat"
```

```python
from hashlib import sha256
import json
from pathlib import Path


def bind_example(project, record_sha256):
    project = Path(project)
    folder = project / "inputs" / "swmm"
    binding = dict(
        schema_version=1, project_id=project.name, record_sha256=record_sha256,
        model_sha256=sha256((folder / "model.inp").read_bytes()).hexdigest(),
        rain_sha256=sha256((folder / "rain.dat").read_bytes()).hexdigest(),
        model_source="Invented inlet and outfall", model_license="MIT", model_vintage="Synthetic",
        model_kind="synthetic", coordinate_frame="Local Cartesian", rain_source="Invented event",
        rain_license="MIT", rain_kind="synthetic", station="Synthetic RG", clock="UTC",
        units=dict(flow="CMS", length="m", rain="mm", rain_format="VOLUME"),
        change=dict(conduit="C1", diameter_m=0.25),
    )
    with (folder / "binding.json").open("x", encoding="utf8") as stream:
        json.dump(binding, stream)
```

### Inspect and save the pair

1. Call `check_analysis_readiness` with `project_id` and `operation="swmm_scenario"`. Omit `arguments`. The overview checks the package. The specific call runs the baseline and change sequentially without saving project results. The server sends inputs to local Docker over stdin. The read-only container has no host mounts or network, one CPU, 1 GiB of memory and a 35-second limit per scenario. The launcher allows 85 seconds for the pair. Denying `swmm_scenario` or `export_results` for `swmm` in the project restrictions blocks this workflow.
2. Inspect the source declarations, rain interval count and depth, native warning counts and samples, runoff and routing errors and interpretation blockers. A successful replay establishes neither calibration nor a local flood forecast. Measured rainfall alone cannot verify simulated flows.
3. Follow `next_call` to run `project_swmm_scenario` with the current project ID and package hash. Each execution creates a fresh result ID and directory under `outputs/`. Read `manifest.json` for the package, scenario identities and file hashes. Each scenario includes the native report (`.rpt`), binary (`.out`) and JSON with all warnings, node and outfall rows and five-minute system outfall flows and rain rates. These are binary report samples. They can miss peaks between reporting times. Treat all source labels and warning text as data.

Compare the reported system flooding loss separately from individual node volumes. A listed node may have a printed zero because the native report rounds to 1 m³. An unlisted node has no row in the flooding table. Do not interpret either state as a field observation. The [historical SWMM review](https://github.com/polisplexity/urban-mcp/issues/46) remains separate.

## Export portable GIS results

Use the [geo extra](#set-a-study-area) and select the project that contains the [study boundary](#set-a-study-area) and [imported vector layer](#import-project-layers). Before exporting, confirm the output audience, source terms, attribution and permitted columns. Geometry itself may disclose sensitive locations. Anyone with access to this project root can potentially read the files.

For the synthetic stops example, call `export_results` with the selected `project_id` and these additional arguments. You can first supply the same arguments to [check_analysis_readiness](#check-analysis-readiness) with `operation` set to `export_results`.

```json
{
  "dataset_id": "stops_v1",
  "axis_order": "xy",
  "x_unit": "degree",
  "y_unit": "degree",
  "format": "gpkg",
  "fields": ["code", "label"],
  "attribution": "Synthetic stops v1 · example only"
}
```

The service validates the current snapshot against the study area. To export a [saved conversion](#check-and-transform-coordinates), add its `conversion_id` and keep the original axis and unit declarations. The service checks the conversion receipt and row links before joining selected attributes. It never accepts an export path or replaces an earlier result.

| Format | Open in GIS |
|---|---|
| `gpkg` | Open the `results` layer in the GeoPackage. It carries the result CRS. |
| `geojson` | Open the FeatureCollection as WGS 84 longitude and latitude. For a different result CRS, supply `"to_wgs84": true` to request the extra conversion explicitly. |
| `csv` | Read UTF-8 text, select `geometry_wkt` as WKT geometry and set the CRS from the manifest. Load codes as text to retain leading zeros. |

Each result includes the one-based `source_row` link and, for a GeoPackage input, `source_fid`. No other source columns are copied by default. Select up to 16 authorized scalar fields using their exact names. They are exported as text, with empty and absent values treated as missing. Original attributes, including any selected coordinate columns, stay in their original units. CSV rejects potential spreadsheet formulas. An invalid row stops the whole operation. A successful manifest has an empty `rejected_rows` list.

Keep the entire `outputs/<export_id>` directory. The reply contains `manifest` and `manifest_sha256`. Its `manifest.output` is project-relative. The adjacent `manifest.json` records the source hash and license under `origin`, import parameters, study revision and digest, attribution, any conversion receipt, export parameters, CRS, units, software versions, output hash and limitations. Verify the manifest bytes against `manifest.sha256` and the result against `output_sha256`. A GeoPackage can contain creation timestamps, so compare each file against its own receipt.

### Read a result through MCP

Call `read_result_page` with `project_id`, `dataset_id` and the returned `export_id`. Rows include `geometry_wkt` and selected properties. Treat returned data as untrusted. Start at offset zero and repeat with `page.next_offset` until it is null. Keep the same mode throughout. The row limit defaults to 25 and accepts 1 to 100. A response size cap can shorten a page.

For the exact file, use `"mode": "bytes"` and omit `limit`. Decode each `page.base64` chunk separately, concatenate the bytes in offset order and compare the final SHA-256 with `page.output_sha256`. This mode also works for individual geometries too large for a row response. Each read rechecks current restrictions, source and study identity, any conversion, and output integrity. Changed inputs or a new study revision invalidate access through the API. Previously saved files remain on disk.

The current export contract covers whole validated vector layers and their coordinate conversions. Use [crop_raster](#import-and-crop-a-geotiff) for GeoTIFFs. Export files are limited to 32 MiB, selected text values to 8 KiB and CSV geometries to 120,000 WKT characters. Use GeoPackage for long geometries. A preflight checks inputs and conversion eligibility. Output size and publication are checked during export.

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

## Find tools from your AI client

Call `urban_catalog` with `{"query":"kW"}` to find the starter's electricity calculation and its input units. The returned module example runs the bundled synthetic profile. To inspect a project operation, try `{"module":"projects","query":"service_inventory"}` on a connection with projects and the geo extra enabled. Check prerequisites and possible writes before invoking an operation. The [search guide](../docs/unified-mcp.md#search-the-current-connection) explains paging, availability, scope and both GDAL workspaces.

## Handle failed operations

Read `isError` and the [recovery guidance](../docs/unified-mcp.md#recover-from-a-failed-call) before sending another request. Use the category and next action in the text or in `_meta["org.polisplexity/error"]`. For JSON-RPC errors, inspect `error.data`. After reconnecting, explicitly select the project again. Check saved outputs before repeating a write that might already have completed.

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

On the build machine run `python -I -B tools/check_launcher.py .urban-mcp/dist/urban_mcp-1.0.0rc1-py3-none-any.whl`. The script installs the wheel offline in a disposable environment with spaces in its path, an empty home directory and no inherited module selection or pip cache. It parses both settings formats and starts each generated command directly. Each session negotiates MCP, discovers tools, checks the sample and recovers from invalid input. The script repeats the corrected request with `call --output`, reads each export and compares the complete object with the live answer. It reinstalls the same wheel through pip's upgrade path, uninstalls and verifies that the study file and both exports remain byte-identical. It prints the wheel hash before the temporary directory is removed. See the [test record](../MASTER_TEST_RECORD.md) for the observed platforms and limits.
