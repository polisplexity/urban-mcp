"""Read-only MCP inspection of the pinned, synthetic Hello SUMO route."""
import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys
from typing import Any
import xml.etree.ElementTree as ET

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
import sumolib

from tools import reference_case


HERE = Path(__file__).resolve().parent
INPUTS = Path("/inputs")
CONFIG = "/work/hello.run.sumocfg"
SEED = 37
STEP = 1
mcp = FastMCP("Urban MCP Hello route inspection")


def inputs():
    case = json.loads((HERE / "case.json").read_bytes())
    return reference_case.review(case, INPUTS)


def configuration(facts):
    """Create a separate deterministic config. Never overwrite the six inputs."""
    root = ET.Element("sumoConfiguration")
    values = {
        "input": {"net-file": "/inputs/hello.net.xml", "route-files": "/inputs/hello.rou.xml"},
        "gui_only": {"gui-settings-file": "/inputs/hello.settings.xml"},
        "time": {"begin": facts["begin_s"], "end": facts["end_s"], "step-length": STEP},
        "random_number": {"seed": SEED, "random": "false"},
        "output": {"tripinfo-output": "/work/tripinfo.xml", "tripinfo-output.write-unfinished": "true",
                   "tripinfo-output.write-undeparted": "true", "statistic-output": "/work/statistics.xml"},
    }
    for path, filename in facts["relative_files"].items():
        section, key = path.split("/")
        if values[section][key] != str(INPUTS / filename):
            raise ValueError(f"Input mapping changed for {path}")
    for name, items in values.items():
        group = ET.SubElement(root, name)
        for key, value in items.items():
            ET.SubElement(group, key, value=str(value))
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def call_plan(end):
    """Describe upstream calls only. No simulator or network client is started."""
    return [
        {"name": "control_simulation", "arguments": {"action": "connect", "params": {
            "config_file": CONFIG, "gui": False, "port": 8813, "timeout_s": 45}}},
        {"name": "control_simulation", "arguments": {"action": "step", "params": {"step": float(end)}}},
        {"name": "query_simulation_state", "arguments": {"target": "simulation"}},
        {"name": "control_simulation", "arguments": {"action": "disconnect"}},
    ]


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                      idempotentHint=True, openWorldHint=False))
def inspect_sumo_hello_route(vehicle_id: str = "veh0") -> dict[str, Any]:
    """Inspect the synthetic Hello vehicle's route, lane lengths and launch plan without simulating."""
    receipt = inputs()
    facts = receipt["input_checks"]
    if vehicle_id != facts["vehicle"]:
        raise ValueError("Unknown vehicle. The pinned Hello example contains only veh0.")
    network = sumolib.net.readNet(str(INPUTS / "hello.net.xml"), withInternal=True)
    first, last = [network.getEdge(key) for key in facts["external_edges"]]
    connection, = first.getOutgoing()[last]
    via = network.getLane(connection.getViaLaneID())
    lanes = [connection.getFromLane(), connection.getToLane()]
    if not all(lane.allows("passenger") for lane in [*lanes, via]):
        raise ValueError("The Hello route does not allow passenger cars throughout")
    return {
        "data_class": receipt["data_class"], "source_commit": receipt["source_commit"],
        "vehicle": vehicle_id, "type": facts["vehicle_type"], "scheduled_departure_s": facts["depart_s"],
        "route": facts["route"], "sumolib": version("sumolib"),
        "external_lanes": [{"edge": lane.getEdge().getID(), "length_m": lane.getLength(),
                            "speed_limit_m_s": lane.getSpeed()} for lane in lanes],
        "external_length_m": sum(lane.getLength() for lane in lanes),
        "internal_connector": {"lane": via.getID(), "length_m": via.getLength()},
        "source_clock_s": {"begin": facts["begin_s"], "end": facts["end_s"]},
        "experiment_choices": {"seed": SEED, "step_length_s": STEP, "gui": False},
        "config_sha256": hashlib.sha256(configuration(facts)).hexdigest(),
        "native_argv": ["sumo", "-c", CONFIG, "--no-step-log", "true"],
        "upstream_call_plan": call_plan(facts["end_s"]),
        "simulation_executed": False, "arrival_s": None,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("serve", "inspect", "render-config", "verify"))
    mode = parser.parse_args().mode
    if mode == "serve":
        mcp.run(transport="stdio")
    elif mode == "render-config":
        sys.stdout.buffer.write(configuration(inputs()["input_checks"]))
    elif mode == "inspect":
        print(json.dumps(inspect_sumo_hello_route(), indent=2))
    else:
        import anyio
        from verify_binding import verify
        print(json.dumps(anyio.run(verify), indent=2))


if __name__ == "__main__":
    main()
