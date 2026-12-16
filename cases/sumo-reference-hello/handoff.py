"""Launch an isolated Hello exercise or rehearse all four cases without an agent."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

import anyio

import binding
import native
import trip
from verify_binding import session


LABELS = ("A", "B", "C", "D")
CHECK = "check_sumo_hello_inputs"
RUN = "run_sumo_hello_trip"
DEMAND = "hello.rou.xml"
CSV = b"id,depart_min\nveh0,1\n"


def serve(label):
    # Input faults live only in the exercise process. Never alter the reviewed cache.
    binding.inputs()
    if label in ("A", "D"):
        trip.serve(missing_config=label == "D")
        return
    with tempfile.TemporaryDirectory(prefix="hello-") as tmp:
        folder = Path(tmp)
        for item in native.CASE["assets"]:
            name = item["file"]
            if name != DEMAND:
                (folder / name).write_bytes((binding.INPUTS / name).read_bytes())
        if label == "C":
            (folder / DEMAND).write_bytes(CSV)
        binding.INPUTS = folder
        trip.serve()


def payload(reply):
    if (reply.isError or len(reply.content) != 1 or reply.content[0].type != "text"
            or json.loads(reply.content[0].text) != reply.structuredContent):
        raise ValueError("Expected matching text and structured output")
    return reply.structuredContent


def sha(data):
    return hashlib.sha256(data).hexdigest()


async def exercise(label):
    calls = []
    async with session(Path(__file__), label, timeout=110) as (client, info, tools):
        if (set(tools) != {CHECK, RUN} or not tools[CHECK].annotations.readOnlyHint
                or tools[CHECK].annotations.openWorldHint or tools[RUN].annotations.openWorldHint):
            raise ValueError("Unexpected exercise tools")
        check = payload(await client.call_tool(CHECK, {}))
        calls.append(CHECK)
        if check["simulation_executed"] or check["required_units"] != {"time": "s", "distance": "m"}:
            raise ValueError("Invalid preflight scope")
        if label in ("B", "C"):
            code = "missing_input" if label == "B" else "incompatible_demand"
            if check["status"] != "blocked" or check["code"] != code or DEMAND not in check["detail"]:
                raise ValueError("Expected a precise input rejection")
            if label == "C" and "minutes" not in check["detail"]:
                raise ValueError("The CSV unit mismatch was lost")
            outcome = {"blocker": check["code"], "detail": check["detail"]}
        else:
            if check["status"] != "inputs_verified" or check["files"] != binding.inputs()["files"]:
                raise ValueError("Expected the complete pinned inputs")
            reply = await client.call_tool(RUN, {"vehicle_id": check["vehicle_id"]})
            calls.append(RUN)
            if label == "A":
                result = payload(reply)
                receipt = binding.HERE / native.CASE["mcp_execution"]["evidence"]
                if result != json.loads(receipt.read_bytes())["result"]:
                    raise ValueError("The complete exercise differs from the reviewed trip")
                outcome = {"output_sha256": result["output_sha256"], "native_match": result["native_match"]}
            else:
                error = reply.content[0].text
                if (not reply.isError or reply.structuredContent is not None
                        or not all(s in error for s in (trip.CONNECT_ERROR, "missing.sumocfg", "No output XML"))):
                    raise ValueError("Expected the actual upstream connection failure")
                outcome = {"blocker": "upstream_failure", "detail": error}
    return {"tools": calls, "input_status": check["status"], "outcome": outcome}


async def verify():
    before = trip.processes()
    trials = {}
    for label in LABELS:
        trials[label] = await exercise(label)
        if trip.processes() != before or any(trip.WORK.iterdir()):
            raise RuntimeError(f"Exercise {label} left a process or file")
    return {
        "case": native.CASE["id"], "data_class": native.CASE["data_class"],
        "source_commit": native.CASE["source_commit"], "transport": "stdio",
        "task_sha256": sha((binding.HERE / "agent-task.md").read_bytes()),
        "csv_sha256": sha(CSV), "trials": trials, "cleanup_verified": True,
        "protocol_rehearsal": True, "agent_tested": False, "host_observation": None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=(*LABELS, "verify"))
    args = parser.parse_args()
    if args.mode == "verify":
        print(json.dumps(anyio.run(verify), indent=2))
    else:
        serve(args.mode)
