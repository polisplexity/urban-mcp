"""Run only the single, pinned Hello trip through the original SUMO MCP server."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import runpy
import tempfile
from typing import Any
import xml.etree.ElementTree as ET

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

import binding
from binding import HERE, configuration
import native
from verify_binding import UPSTREAM, session


WORK = Path("/work")
CONFIG = WORK / native.CONFIG
TRIPS = WORK / "tripinfo.xml"
STATS = WORK / "statistics.xml"
BASELINE = json.loads((HERE / native.CASE["native_baseline"]["evidence"]).read_bytes())
REVIEW = json.loads((HERE / native.CASE["input_inspection"]["evidence"]).read_bytes())
DISCONNECTED = "Error querying state: RuntimeError: Not connected to SUMO."
CONNECT_ERROR = "Error in control_simulation (connect): FatalTraCIError: Could not connect."
lock = anyio.Lock()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_sumo_hello_inputs() -> dict[str, Any]:
    """Check the pinned synthetic files and units before a trip. No simulation or download."""
    case = native.CASE
    status = {"case": case["id"], "data_class": case["data_class"], "simulation_executed": False,
              "source_commit": case["source_commit"], "required_units": {"time": "s", "distance": "m"}}
    try:
        receipt = binding.inputs()
    except ValueError as error:
        detail = str(error)
        code = "unverified_input"
        if detail.startswith("Missing cached input: "):
            code = "missing_input"
        elif detail == "Asset integrity mismatch: hello.rou.xml":
            # Identify a unit-bearing CSV header without parsing unverified XML.
            demand = binding.INPUTS / "hello.rou.xml"
            if demand.is_file() and not demand.is_symlink():
                with demand.open("rb") as stream:
                    header = stream.readline(128).strip()
                columns = {field.strip().lower() for field in header.split(b",")}
                if {b"id", b"depart_min"} <= columns:
                    code = "incompatible_demand"
                    detail = "hello.rou.xml declares CSV departures in minutes. Expected SUMO route XML in seconds."
        return {**status, "status": "blocked", "code": code, "detail": detail,
                "next_action": "Restore the exact reviewed input bytes and repeat the input check."}
    return {**status, "status": "inputs_verified", "files": receipt["files"],
            "vehicle_id": receipt["input_checks"]["vehicle"]}


def check_runtime():
    for name, expected in REVIEW["upstream"]["source_sha256"].items():
        if digest((UPSTREAM / name).read_bytes()) != expected:
            raise ValueError("Upstream source differs from the reviewed server")
    if digest(Path(native.BINARY).read_bytes()) != BASELINE["binding"]["binary_sha256"]:
        raise ValueError("Unexpected SUMO executable")
    payload = configuration(binding.inputs()["input_checks"])
    if digest(payload) != BASELINE["binding"]["config_sha256"]:
        raise ValueError("Settings differ from the native case")
    return payload


def processes():
    return {p.name for p in Path("/proc").iterdir() if p.name.isdigit()}


def check_solver(active):
    """The sandbox has its own PID namespace. Check the actual native command."""
    commands = []
    for pid in processes():
        path = Path("/proc") / pid
        try:
            if (path / "comm").read_text().strip() == "sumo":
                commands.append((path / "cmdline").read_bytes().decode().strip("\0").split("\0"))
        except FileNotFoundError:
            continue
    expected = [native.BINARY, *native.PLAN["native_argv"][1:], "--remote-port", "8813"]
    if commands != ([expected] if active else []):
        raise RuntimeError("Unexpected SUMO command or process lifetime")


async def call(client, request, expected=None):
    reply = await client.call_tool(request["name"], request["arguments"])
    if reply.isError or len(reply.content) != 1 or reply.content[0].type != "text":
        raise RuntimeError("Upstream MCP call failed")
    text = reply.content[0].text
    if reply.structuredContent != {"result": text} or (expected is not None and text != expected):
        raise ValueError(f"Unexpected {request['name']} response: {text}")
    return text


async def control(missing, cancelled):
    connect, step, query, disconnect = native.PLAN["upstream_call_plan"]
    if missing:
        connect = {"name": connect["name"], "arguments": {"action": "connect", "params": {
            **connect["arguments"]["params"], "config_file": "/work/missing.sumocfg"}}}
    check_solver(False)
    with tempfile.TemporaryFile(mode="w+") as logs:
        async with session(HERE / "trip.py", "upstream", timeout=75, errlog=logs) as (client, info, tools):
            if info.serverInfo.name != REVIEW["upstream"]["name"] or sorted(tools) != REVIEW["upstream"]["tools"]:
                raise ValueError("Unexpected upstream server")
            await call(client, query, DISCONNECTED)
            try:
                if not cancelled.is_set():
                    expected = CONNECT_ERROR if missing else "Successfully connected to SUMO."
                    response = await call(client, connect, expected)
                    check_solver(not missing)
                if missing:
                    await call(client, query, DISCONNECTED)
                elif not cancelled.is_set():
                    await call(client, step, "Simulation advanced.")
                    response = await call(client, query)
                    check_solver(True)
            finally:
                with anyio.CancelScope(shield=True), anyio.fail_after(12):
                    await call(client, disconnect, "Successfully disconnected from SUMO.")
            check_solver(False)
            await call(client, query, DISCONNECTED)
        logs.seek(0)
        stderr = logs.read()
    if "Error during disconnect" in stderr:
        raise RuntimeError("The original MCP session did not shut down cleanly")
    if cancelled.is_set():
        return None
    if missing:
        if "Could not access configuration '/work/missing.sumocfg'" not in stderr:
            raise ValueError("Missing configuration did not reach the solver")
        return {"isError": False, "message": response, "native_error": "missing.sumocfg",
                "no_xml": not TRIPS.exists() and not STATS.exists(), "process_cleanup": True}
    prefix = "Simulation Info: "
    if not response.startswith(prefix) or " - ERROR - " in stderr:
        raise ValueError("Original MCP did not return simulation state")
    state = ast.literal_eval(response[len(prefix):])
    if state["time"] != native.PLAN["source_clock_s"]["end"] or state["min_expected_vehicles"] != 0:
        raise ValueError("Incomplete simulation state")
    return state


async def transaction(missing):
    """Skip further simulation on cancellation but keep SDK I/O alive for disconnect."""
    cancelled, finished = anyio.Event(), anyio.Event()
    result = None

    async def worker():
        nonlocal result
        with anyio.CancelScope(shield=True):
            result = await control(missing, cancelled)
            finished.set()

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(worker)
        try:
            await finished.wait()
        finally:
            cancelled.set()
    await anyio.lowlevel.checkpoint_if_cancelled()
    return result


def compare(state):
    result = native.normalized(ET.parse(TRIPS).getroot(), ET.parse(STATS).getroot())
    if result != BASELINE["result"]:
        raise ValueError("Trip or statistics differ from native SUMO")
    trip = result["trip"]
    return {
        "case": native.CASE["id"], "data_class": native.PLAN["data_class"],
        "engine": BASELINE["binding"]["engine"], "server": REVIEW["upstream"]["name"],
        "seed": native.PLAN["experiment_choices"]["seed"], "vehicle_id": trip["id"],
        "departure_s": float(trip["depart"]), "arrival_s": float(trip["arrival"]),
        "duration_s": float(trip["duration"]), "distance_m": float(trip["routeLength"]),
        "waiting_s": float(trip["waitingTime"]), "terminal_state": state,
        "config_sha256": native.PLAN["config_sha256"],
        "output_sha256": digest(json.dumps(result, sort_keys=True, separators=(",", ":")).encode()),
        "native_match": True, "process_cleanup": True,
    }


async def execute(*, missing=False):
    async with lock:
        if not WORK.is_mount() or any(WORK.iterdir()):
            raise RuntimeError("Expected the empty, private Hello scratch mount")
        payload = check_runtime()
        before = processes()
        try:
            with CONFIG.open("xb") as stream:
                stream.write(payload)
            CONFIG.chmod(0o444)
            state = await transaction(missing)
            if CONFIG.read_bytes() != payload:
                raise ValueError("Configuration changed during execution")
            if missing and not state["no_xml"]:
                raise ValueError("The failed connection left simulation results")
            return state if missing else compare(state)
        finally:
            # A cancelled or failed MCP session must not leave a writer behind.
            # Stop this private service and let Docker discard the tmpfs on failure.
            if processes() != before:
                raise SystemExit("Unexpected process after MCP session. Discard the trip container.")
            for path in (CONFIG, TRIPS, STATS):
                path.unlink(missing_ok=True)
            if any(WORK.iterdir()):
                raise RuntimeError("Unexpected artifacts in the Hello scratch mount")


def serve(*, missing_config=False):
    """Only the exercise launcher can select the missing-configuration trial."""
    server = FastMCP("Urban MCP Hello synthetic trip")
    server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                           idempotentHint=True, openWorldHint=False))(check_sumo_hello_inputs)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                            idempotentHint=True, openWorldHint=False))
    async def run_sumo_hello_trip(vehicle_id: str = "veh0") -> dict[str, Any]:
        """Simulate the single synthetic Hello car through SUMO MCP and compare its trip with native SUMO."""
        if vehicle_id != native.PLAN["vehicle"]:
            raise ValueError("Unknown vehicle. Only the synthetic veh0 can run.")
        if missing_config:
            failure = await execute(missing=True)
            raise ValueError(f"{failure['message']} SUMO could not open {failure['native_error']}. No output XML.")
        return await execute()

    server.run(transport="stdio")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("serve", "run", "verify", "upstream"))
    mode = parser.parse_args().mode
    if mode == "upstream":
        # TraCI can print non-JSON retry diagnostics on the server's stdout.
        from urban_mcp_sumo.compat import install_traci_stderr
        install_traci_stderr()
        runpy.run_path(str(UPSTREAM / "src/server.py"), run_name="__main__")
    elif mode == "serve":
        serve()
    elif mode == "verify":
        from verify_trip import verify
        print(json.dumps(anyio.run(verify), indent=2))
    else:
        print(json.dumps(anyio.run(execute), indent=2))


if __name__ == "__main__":
    main()
