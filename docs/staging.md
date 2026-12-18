# Urban MCP Staging

A single-machine, in-process rehearsal over TLS IPv4 loopback.
No public hosting, no OS trust changes, no persistent export.

## Requirements

Python 3.11 or later and an OpenSSL 3 executable on PATH.
One trusted local wheel file for urban-mcp 0.9.0.dev5.

## Verify the wheel

    python -m pip hash /path/to/urban_mcp-0.9.0.dev5-py3-none-any.whl

Record the printed sha256 digest and confirm it matches the value
distributed alongside the wheel through your internal channel.

## Prepare an isolated environment

Work from an empty private directory outside any Git repository.

    python -m venv .venv

Activate the environment.

On Windows

    .\.venv\Scripts\activate

On macOS or Linux

    source .venv/bin/activate

Install the wheel offline without fetching dependencies.

    python -m pip install --no-index --no-deps /path/to/urban_mcp-0.9.0.dev5-py3-none-any.whl

## Configuration checklist

`docs/staging.toml`

The script reads a fixed configuration.
All values are listed here using symbolic references for secrets.

    [staging]
    description = "Urban MCP local loopback HTTPS staging rehearsal"
    version = "1.0"

    [tls]
    floor_version = "TLSv1.2"
    cert_ref = "ephemeral:cert"
    key_ref = "ephemeral:key"

    [server]
    bind = "127.0.0.1"
    port = 0
    path = "/mcp"
    backlog = 32
    limit = 16384

    [grants]
    source = "in-memory"

The staging script resolves `ephemeral:cert` and `ephemeral:key` at runtime by calling `openssl req
-x509 -newkey rsa:2048 -nodes -days 1` inside a private `TemporaryDirectory`.
The client verifies the cert including the IP SAN.
Minimum TLS version is 1.2.
Grants live only in memory for the duration of the process.

## Run the rehearsal

From the checkout root with the activated environment and without
`-O`

    python -I -B tools/check_staging.py

It calls the installed endpoint in-process over an ephemeral port.

## What the rehearsal covers

A baseline Starter token performs an authenticated GET /readyz and
receives 200.
An analyst token and a read-only reader token are issued in memory.
The rehearsal exercises HTTPS MCP create, select, calculate, and
export for a 3 kW and 5 kWh configuration read via resources/read.
An exclusive temporary analyst file is re-read to confirm isolation.
The reader is denied a resource it does not own and a foreign session.
Sessions are deleted.

## Rollback Demonstration

The rehearsal includes a rollback phase. After the candidate `ScratchStarter`
is stopped, a fresh `Starter` is started with a new `LocalIssuer` and new
`Grants`. The old candidate token is submitted and must be rejected with HTTP
401. A token from the fresh issuer is accepted. The `tools/list` response must
not include `create_project`, confirming the rollback to the baseline capability
set. This operates entirely within the same wheel version.

Normal cleanup removes all temporary files.

## Expected outcome

    [ok] baseline /readyz 200 ready=true qualified=false
    [ok] unauthenticated /readyz => 401
    [ok] resources/read hash verified energy_kwh=5 coincident_peak_kw=3
    [ok] exclusive export verified from disk
    [ok] reader gets error envelope not contents
    [ok] reader with analyst session => 404
    [ok] old candidate token rejected 401 on fresh Starter
    [ok] tools/list create_project absent in Starter
    [PASS] staging rehearsal complete

The process exits zero.

## Decisions before remote use

The operator must decide the production TLS identity and certificate
authority, the secret rotation schedule, the access tier mapping to
real user accounts, and the rollback promotion gate for candidate
builds.
