"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
import platform
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import heights


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


async def run():
    args = ["-m", "urban_mcp_lidar", "serve"]
    params = StdioServerParameters(command=sys.executable, args=args)
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"lidar_height_summary", "lidar_height_grid", "lidar_height_strip", "lidar_sample_heights"}
            require({t.name for t in tools} == names, "Unexpected tool surface")
            require(all(t.annotations.readOnlyHint and t.annotations.openWorldHint is False
                        for t in tools), "Check read-only annotations")
            require(not (await client.list_resources()).resources and not (await client.list_prompts()).prompts,
                    "Review added resources or prompts")

            async def invoke(name, request, error=None):
                response = await client.call_tool(name, request)
                calls[name] = calls.get(name, 0) + 1
                message = " ".join(getattr(c, "text", "") for c in response.content)
                if error:
                    require(response.isError and error in message, f"Expected {error}, got {message[:180]}")
                    rejections.append(error)
                    return
                require(not response.isError, message[:200])
                data = response.structuredContent
                require(isinstance(data, dict), "Structured result missing")
                return data

            for radius in range(1, 6):
                args = dict(radius_m=radius)
                require(await invoke("lidar_height_summary", args) == heights.summary(radius), "Summary")
                require(await invoke("lidar_height_grid", args) == heights.grid(radius), "Grid")
                for north in range(20):
                    offset = 0
                    while offset is not None:
                        page = await invoke("lidar_height_strip", dict(args, north_m=north, offset=offset))
                        require(page == heights.strip(north, radius, offset), "Section mismatch")
                        offset = page["next_offset"]
            user = "lidar_sample_heights"
            points = [[0, 0, 100, 2], [300, 0, 400, 6], [0, -1, 90, 6], [301, 0, 400, 6]]
            example = await invoke(user, dict(points=points))
            require(example == heights.supplied(points, 3), "Caller sample")
            await invoke("lidar_height_summary", dict(radius_m=0), "integer radius")
            await invoke("lidar_height_grid", dict(radius_m=6), "integer radius")
            await invoke("lidar_height_strip", dict(north_m=20), "north offset")
            await invoke("lidar_height_strip", dict(north_m=0, offset=-1), "page offset")
            await invoke(user, dict(points=[[0, 0, 0, 3]]), "class 2 or 6")
            await invoke(user, dict(points=[[True, 0, 0, 2]]), "valid integer")
            await invoke(user, dict(points=points * 126), "1 to 500")
            await invoke(user, dict(points=[]), "1 to 500")
            result = await invoke("lidar_height_summary", {})
            require(result == heights.summary(3) and result["p95_cm"] == 1879, "Recovery")
            print(json.dumps(dict(
                python=platform.python_version(), mcp=version("mcp"), protocol=protocol,
                calls=calls, expected_errors=rejections, recovered=True, snapshot=heights.DIGEST,
                synthetic=example, zurich=result, scope="Local stdio only. No agent or host trial."
            ), sort_keys=True, indent=2))
