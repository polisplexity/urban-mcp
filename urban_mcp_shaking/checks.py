"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
import platform
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import overlay


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


async def run():
    args = ["-m", "urban_mcp_shaking", "serve"]
    params = StdioServerParameters(command=sys.executable, args=args)
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"metro_shaking_summary", "metro_shaking_stations", "shaking_at_points"}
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

            summary = "metro_shaking_summary"
            stations = "metro_shaking_stations"
            points = "shaking_at_points"
            totals = {}
            for threshold, expected in [(1, 195), (6.5, 137), (7, 18), (10, 0)]:
                result = await invoke(summary, dict(threshold=threshold))
                require(result == overlay.summary(threshold), "Summary differs")
                require(result["counts"]["at_or_above"] == expected, "Unexpected total")
                totals[str(threshold)] = result["counts"]

            baseline = await invoke(summary, {"threshold": 7})
            rows = []
            for line, counts in baseline["lines"].items():
                request = dict(line=line, threshold=7)
                detail = await invoke(stations, request)
                require(detail == overlay.stations(**request), "Line differs")
                require(detail["counts"] == counts, "Summary disagrees with line")
                rows.extend(detail["stops"])
            require(len(rows) == len({r["code"] for r in rows}) == 195, "Line-stop identity")
            require(baseline["lines"]["12"]["at_or_above"] == 11, "Line 12 count")

            for start in range(0, len(rows), 50):
                group = rows[start:start+50]
                coordinates = [[r["longitude"], r["latitude"]] for r in group]
                batch = await invoke(points, dict(coordinates=coordinates, threshold=7))
                require(batch == overlay.points(coordinates, 7), "Point call differs")
                for r, sample in zip(group, batch["points"], strict=True):
                    require(all(r[k] == v for k, v in sample.items() if k != "index"),
                            "Line and point disagree")

            mixed = [[-99.5, 19], [-98.8, 19.75], [-98.7, 19]]
            example = await invoke(points, dict(coordinates=mixed, threshold=7))
            require(example == overlay.points(mixed, 7) and example["counts"]["unknown"] == 1,
                    "Boundary or unknown coverage")
            require(example["points"][-1]["meets_threshold"] is None, "Outside classified")
            await invoke(summary, dict(threshold=True), "threshold")
            await invoke(summary, dict(threshold="7"), "threshold")
            await invoke(summary, dict(threshold=11), "threshold")
            await invoke(stations, dict(line="1", threshold=7), "line")
            await invoke(points, dict(coordinates=[], threshold=7), "coordinates")
            await invoke(points, dict(coordinates=[[1, 2]] * 51, threshold=7), "coordinates")
            await invoke(points, dict(coordinates=[[True, 19]], threshold=7), "coordinates")
            await invoke(points, dict(coordinates=[[19, -99]], threshold=7), "latitude")
            require(await invoke(summary, {"threshold": 7}) == baseline, "Recovery failed")

    print(json.dumps({
        "python": platform.python_version(), "mcp_sdk": version("mcp"), "protocol": protocol,
        "transport": "stdio", "calls_including_rejections": calls,
        "expected_rejections": len(rejections), "native_matches": True, "recovery": True,
        "grid_sha256": overlay.GRID_SHA, "stops_sha256": overlay.STOP_SHA,
        "point_matches": len(rows), "totals_by_threshold": totals,
        "line_stops_at_mmi_7": baseline, "boundary_example": example,
    }, indent=2))
