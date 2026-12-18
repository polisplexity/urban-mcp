"""Exercise a fresh SWMM stdio session twice with invented inputs and no remote data."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import sys
import tempfile

from check_project_swmm import MODEL, RAIN
from check_unified import CHECKS, Client, ROOT, gateway, require


@asynccontextmanager
async def connection(folder):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-B", str(ROOT / "tools/check_unified.py"), "--serve", folder.name, cwd=ROOT,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, limit=8 * 1024 * 1024)
    client = Client(proc, folder)
    try:
        await client.rpc("initialize", protocolVersion=gateway.VERSION, capabilities={},
                         clientInfo=dict(name="recovery-check", version="1"))
        await client.rpc("notifications/initialized")
        yield client
    finally:
        proc.stdin.close()
        await asyncio.wait_for(proc.wait(), 30)
    require(proc.returncode == 0, "Server did not close cleanly")


async def rejected(client, name, code, **args):
    result = await client.rpc("tools/call", name=name, arguments=args)
    info = result["_meta"][gateway.ERROR_KEY]
    require(result["isError"] and info["code"] == code and info["next_action"]
            and info["automatic_retry"] is False and len(gateway.encode(result)) < 1024,
            f"Unexpected {name} failure category: {info['code']}")
    require(b"synthetic-token" not in gateway.encode(result), "Reflected input")


async def session(client):
    result = await client("simulation_create", input_path="inlet.inp")
    sid = result["session_id"]
    try:
        await client("simulation_start", session_id=sid)
        reading = await client("simulation_step", session_id=sid, advance_seconds=30,
                               observe={"nodes": [{"id": "N1", "fields": ["depth"]}]})
        observation = reading["observation"]
        require(reading["session_id"] == sid and reading["state"] == "RUNNING"
                and observation["current_time"] == "2020-08-01T00:00:30"
                and observation["nodes"]["N1"]["depth"] == 0, "Unexpected live observation")
        await client("simulation_stop", session_id=sid)
    finally:
        await client("simulation_close", session_id=sid)
    return sid


async def check(folder):
    models = folder / "swmm/models"
    models.mkdir(parents=True)
    series = b"\n".join(b"P " + line for line in RAIN.splitlines())
    (models / "inlet.inp").write_bytes(MODEL.replace(b'P FILE "rain.dat"', series))
    async with connection(folder) as client:
        await rejected(client, "inspect_swmm_case", "unsupported_region", city="synthetic-token")
        await rejected(client, "simulation_create", "missing_data", input_path="synthetic-token.inp")
        first = await session(client)
    async with connection(folder) as client:
        await rejected(client, "simulation_start", "session_disconnected", session_id=first)
        second = await session(client)
        require(first != second, "Reused session identity")
    print("Passed invalid region, missing model, stale session rejection and two live sessions.")


if __name__ == "__main__":
    CHECKS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CHECKS, prefix="recovery-") as work:
        asyncio.run(check(Path(work)))
