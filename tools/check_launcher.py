"""Exercise an actual wheel in a disposable environment with no source imports."""
import argparse
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import venv


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def response_result(reply, pending_id):
    """The installation check allows exactly one outstanding request at a time."""
    require(isinstance(reply, dict) and reply.get("jsonrpc") == "2.0"
            and type(reply.get("id")) is int and reply["id"] == pending_id
            and isinstance(reply.get("result"), dict) and "error" not in reply and "method" not in reply,
            "Malformed or out-of-order MCP response")
    return reply["result"]


async def session(entry, env, version, work):
    proc = await asyncio.create_subprocess_exec(
        entry["command"], *entry["args"], cwd=work, env=env,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    serial = 0

    async def rpc(method, **params):
        nonlocal serial
        message = dict(jsonrpc="2.0", method=method, params=params)
        if not method.startswith("notifications/"):
            serial += 1
            message["id"] = serial
        proc.stdin.write((json.dumps(message) + "\n").encode())
        await proc.stdin.drain()
        if "id" in message:
            reply = json.loads(await asyncio.wait_for(proc.stdout.readline(), 10))
            return response_result(reply, serial)

    try:
        hello = await rpc("initialize", protocolVersion="2025-11-25", capabilities={},
                          clientInfo={"name": "wheel-check", "version": "1"})
        require(hello["serverInfo"]["version"] == version, "Server and CLI versions differ")
        await rpc("notifications/initialized")
        names = [tool["name"] for tool in (await rpc("tools/list"))["tools"]]
        require(names == ["urban_catalog", "starter_load_summary"], "Unexpected starter tools")
        sample = await rpc("tools/call", name="starter_load_summary", arguments={})
        values = sample["structuredContent"]
        require(values["synthetic_example"] and values["coincident_peak_kw"] == 8
                and values["energy_kwh"] == 6.5, "Unexpected sample result")
        profile = dict(start_utc="2026-01-01T00:00:00Z", unit="W", interval_minutes=60,
                       series={"a": [300, 150], "b": [400]})
        invalid = await rpc("tools/call", name="starter_load_summary", arguments={"profile": profile})
        require(invalid.get("isError") is True, "Invalid series accepted")
        profile["series"]["b"].append(750)
        valid = await rpc("tools/call", name="starter_load_summary", arguments={"profile": profile})
        values = valid["structuredContent"]
        require(not values["synthetic_example"] and values["coincident_peak_kw"] == 0.9
                and values["energy_kwh"] == 1.6, "Could not recover in the same session")
    finally:
        proc.stdin.close()
        await asyncio.wait_for(proc.wait(), 10)
    require(proc.returncode == 0, "Server exit failed")


def check(wheel, root):
    env = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME", "URBAN_MCP_MODULES"):
        env.pop(key, None)
    work = root / "operator data"
    work.mkdir()
    marker = work / "study.json"
    marker.write_bytes(b'{"example":true}')
    env["PYTHONNOUSERSITE"] = "1"
    prefix = root / "clean environment"
    venv.EnvBuilder(with_pip=True).create(prefix)
    scripts = prefix / ("Scripts" if os.name == "nt" else "bin")
    python = scripts / ("python.exe" if os.name == "nt" else "python")
    command = scripts / ("urban-mcp.exe" if os.name == "nt" else "urban-mcp")

    def run(*args):
        return subprocess.check_output(args, cwd=work, env=env, timeout=90).decode().strip()

    def pip(*args):
        run(python, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-cache-dir", *args)

    def preserved():
        require(list(work.iterdir()) == [marker] and marker.read_bytes() == b'{"example":true}',
                "Operator workspace changed")

    pip("install", "--no-index", "--no-deps", wheel)
    version = run(command, "version").split()[1]
    require(run(command, "--version") == "urban-mcp " + version, "Version mismatch")
    require(json.loads(run(command, "doctor", "--json"))["ok"], "Starter check failed")
    for client, parse, table in (("codex", tomllib.loads, "mcp_servers"), ("json", json.loads, "mcpServers")):
        preview = run(command, "setup", "--client", client, "--dry-run")
        require(preview == run(command, "setup", "--client", client), "Preview differs from settings")
        entry = parse(preview)[table]["urban_mcp"]
        require(Path(entry["command"]) == command and entry["args"] == ["serve"] and "env" not in entry,
                "Unexpected starter command")
        asyncio.run(session(entry, env, version, work))
        preserved()
        print(f"Passed {client} settings, launch, starter operation and same-session recovery.")
    pip("install", "--upgrade", "--force-reinstall", "--no-index", "--no-deps", wheel)
    preserved()
    require(json.loads(run(command, "doctor", "--json"))["ok"], "Replacement failed")
    pip("uninstall", "-y", "urban-mcp")
    require(not command.exists(), "Launcher still installed")
    require(run(python, "-I", "-c", "import importlib.util;print(importlib.util.find_spec('urban_mcp_launcher'))")
            == "None", "Package still installed")
    preserved()
    print(f"Passed {version} install, doctor, stdio, recovery, replacement, uninstall and workspace checks.")
    print(f"sha256 {sha256(wheel.read_bytes()).hexdigest()}  {wheel.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--work", type=Path, help="Existing parent for the temporary install")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.work, prefix="wheel check ") as folder:
        check(args.wheel.resolve(strict=True), Path(folder).resolve())
