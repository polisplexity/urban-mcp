"""Verify the installed original schema and a separate read-only stdio tool."""
from contextlib import asynccontextmanager
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from binding import HERE, configuration, inputs, inspect_sumo_hello_route


UPSTREAM = Path("/opt/sumo-mcp")


@asynccontextmanager
async def session(script, *args, timeout=35, errlog=sys.stderr):
    keys = {"PATH", "PYTHONPATH", "SUMO_HOME", "MPLCONFIGDIR", "PROJ_LIB", "PROJ_DATA"}
    server = StdioServerParameters(command=sys.executable, args=["-B", str(script), *args],
                                   env={k: v for k, v in os.environ.items() if k in keys})
    errors = []

    async def observe(message):
        if isinstance(message, Exception):
            errors.append(message)

    with anyio.fail_after(timeout), anyio.CancelScope() as cleanup:
        async with stdio_client(server, errlog=errlog) as streams:
            async with ClientSession(*streams, message_handler=observe) as client:
                try:
                    info = await client.initialize()
                    listing = await client.list_tools()
                    if listing.nextCursor:
                        raise ValueError("Unexpected pagination in pinned server")
                    yield client, info, {t.name: t for t in listing.tools}
                finally:
                    # Let the SDK reap its child even if the caller cancelled the operation.
                    cleanup.shield = True
                    cleanup.deadline = anyio.current_time() + 10
    if errors:
        raise ValueError("Invalid message on the MCP stdio channel") from errors[0]


def parsed_settings():
    """SUMO exits after saving its parsed configuration, before simulation."""
    payload = configuration(inputs()["input_checks"])
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "hello.run.sumocfg"
        saved = Path(tmp) / "parsed.sumocfg"
        source.write_bytes(payload)
        subprocess.run(["sumo", "-c", str(source), "--no-step-log", "true",
                        "--save-configuration", str(saved)], check=True, timeout=15, stdout=sys.stderr)
        parsed = ET.parse(saved).getroot()
        selected = {}
        for group in ET.fromstring(payload):
            for item in group:
                key = item.tag
                observed = parsed.find(".//" + key)
                if observed is None or observed.get("value") != item.get("value"):
                    raise ValueError(f"Native parser changed {key}")
                selected[key] = observed.get("value")
        return selected


async def verify():
    expected = inspect_sumo_hello_route()
    settings = parsed_settings()
    async with session(UPSTREAM / "src/server.py") as (client, info, tools):
        if len(tools) != 11 or info.serverInfo.name != "SUMO-MCP-Server":
            raise ValueError("Unexpected original server or tool set")
        schemas = {}
        for call in expected["upstream_call_plan"]:
            name, args = call["name"], call["arguments"]
            schema = tools[name].inputSchema
            if not set(schema["required"]) <= args.keys() <= schema["properties"].keys():
                raise ValueError(f"Unsupported arguments for {name}")
            schemas[name] = {"input": schema, "output": tools[name].outputSchema}
        invalid = await client.call_tool("control_simulation", {"action": "inspect_only"})
        details = await client.call_tool("get_sumo_info", {})
        message = invalid.structuredContent["result"]
        if invalid.isError or "Unknown action" not in message:
            raise ValueError("Check upstream text error handling")
        native = details.structuredContent["result"]
        if details.isError or "1.28.0" not in native:
            raise ValueError("Unexpected SUMO runtime")
        project = tomllib.loads((UPSTREAM / "pyproject.toml").read_text())["project"]
        original = {
            "name": info.serverInfo.name, "protocol": info.protocolVersion,
            "server_version": info.serverInfo.version, "sdk": version("mcp"),
            "project_version": project["version"], "tools": sorted(tools), "schemas": schemas,
            "source_sha256": {name: hashlib.sha256((UPSTREAM / name).read_bytes()).hexdigest()
                              for name in ("src/server.py", "src/utils/connection.py", "src/mcp_tools/simulation.py")},
            "invalid_action": {"isError": invalid.isError, "result": message},
            "native_version": next(s for s in native.splitlines() if s.startswith("SUMO Version:")),
        }
    async with session(HERE / "binding.py", "serve") as (client, info, tools):
        name = "inspect_sumo_hello_route"
        if set(tools) != {name} or not tools[name].annotations.readOnlyHint:
            raise ValueError("Expected the isolated read-only inspection tool")
        default = await client.call_tool(name, {})
        invalid = await client.call_tool(name, {"vehicle_id": "absent"})
        retry = await client.call_tool(name, {"vehicle_id": "veh0"})
        if not invalid.isError or "Unknown vehicle" not in invalid.content[0].text:
            raise ValueError("Unknown vehicle was not rejected")
        for result in (default, retry):
            if result.isError or result.structuredContent != expected or json.loads(result.content[0].text) != expected:
                raise ValueError("The native inspection and complete MCP payload differ")
        inspection = {"name": name, "input": tools[name].inputSchema, "result": expected,
                      "unknown_vehicle_rejected": True, "recovery_matched": True}
    return {
        "source": "XRDS76354/SUMO-MCP-Server", "revision": "6b62a25c1b13751d636309a03e4388594fcd7620",
        "binding_sha256": hashlib.sha256((HERE / "binding.py").read_bytes()).hexdigest(),
        "upstream": original, "native_settings": settings, "inspection": inspection,
        "control_plan_executed": False, "simulation_executed": False, "agent_tested": False,
    }
