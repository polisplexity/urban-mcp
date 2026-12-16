"""Exercise original-server rejection, the real trip tool and a second clean run."""
import json
from unittest.mock import patch

import anyio

from binding import HERE
import trip
from trip import BASELINE, REVIEW, WORK, execute, processes
from verify_binding import session


async def cancel_after_connect():
    """Cancel the client at an exact boundary while the real solver is alive."""
    original_call, original_control = trip.call, trip.control
    actions = []

    async def instrument(missing, cancelled):
        async def observe(client, request, expected=None):
            reply = await original_call(client, request, expected)
            action = request["arguments"].get("action")
            if action:
                actions.append(action)
            if action == "connect":
                trip.check_solver(True)
                caller.cancel()
                await cancelled.wait()
            return reply

        with patch.object(trip, "call", observe):
            return await original_control(missing, cancelled)

    with patch.object(trip, "control", instrument), anyio.CancelScope() as caller:
        await execute()
    if not caller.cancelled_caught or actions != ["connect", "disconnect"] or any(WORK.iterdir()):
        raise RuntimeError("Cancellation did not skip the step and clean up")
    return actions


async def verify():
    before = processes()
    failure = await execute(missing=True)
    if (BASELINE["runs"]["missing_config"]["exit_code"] != 1
            or BASELINE["runs"]["missing_config"]["error"] != failure["native_error"]
            or not failure["no_xml"] or any(WORK.iterdir())):
        raise ValueError("Native and upstream missing-configuration behavior diverged")
    cancelled_actions = await cancel_after_connect()
    name = "run_sumo_hello_trip"
    async with session(HERE / "trip.py", "serve", timeout=180) as (client, info, tools):
        check = "check_sumo_hello_inputs"
        if (set(tools) != {check, name} or tools[name].annotations.openWorldHint
                or not tools[check].annotations.readOnlyHint):
            raise ValueError("Expected the input check and fixed local trip")
        inputs = await client.call_tool(check, {})
        if inputs.isError or inputs.structuredContent != trip.check_sumo_hello_inputs():
            raise ValueError("The input check differs from direct review")
        first = await client.call_tool(name, {})
        invalid = await client.call_tool(name, {"vehicle_id": "absent"})
        if not invalid.isError or "Unknown vehicle" not in invalid.content[0].text:
            raise ValueError("The trip tool did not report the unsupported vehicle")
        retry = await client.call_tool(name, {"vehicle_id": "veh0"})
        for reply in (first, retry):
            if reply.isError:
                raise ValueError(reply.content[0].text)
            if (not reply.structuredContent["native_match"] or not reply.structuredContent["process_cleanup"]
                    or json.loads(reply.content[0].text) != reply.structuredContent):
                raise ValueError("Incomplete trip comparison or inconsistent MCP payload")
        if first.structuredContent != retry.structuredContent:
            raise ValueError("Results differ after vehicle rejection")
    if processes() != before or any(WORK.iterdir()):
        raise RuntimeError("Trip service left a process or artifact")
    return {
        "tool": name, "input": tools[name].inputSchema, "result": first.structuredContent,
        "source": REVIEW["source"], "revision": REVIEW["revision"],
        "upstream_operations": ["control_simulation", "query_simulation_state"],
        "upstream_missing_configuration": failure,
        "native_missing_exit_code": BASELINE["runs"]["missing_config"]["exit_code"],
        "cancelled_actions": cancelled_actions,
        "unknown_vehicle_rejected": True, "recovery_matched": True, "scratch_empty": True,
        "simulation_executed": True, "agent_tested": False,
    }
