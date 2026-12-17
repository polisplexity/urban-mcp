"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
import platform
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import source, analysis


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def fixture():
    return source.parse([
        [45292, 1, -1.2, 0, -99], [45292, 24, 15, -99, -99],
        [45293, 1, 12.2, 10, -99], [45294, 1, -99, 19, -99],
        [45294, 24, -99, -99, -99],
    ], ("AAA", "BBB", "CCC"), "SYNTHETIC TEST ONLY")


async def run(synthetic):
    if synthetic:
        table, left, right, empty, month = fixture(), "AAA", "BBB", "CCC", 1
        args = ["-m", "urban_mcp_temperature.checks"]
    else:
        table, left, right, empty, month = source.load(), "MER", "PED", "CHO", 5
        args = ["-m", "urban_mcp_temperature", "serve"]
    params = StdioServerParameters(command=sys.executable, args=args)
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"temperature_stations", "compare_station_temperatures", "temperature_hourly_profile"}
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

            totals = dict.fromkeys(table.codes, 0)
            absent = expected = 0
            for m in range(1, 13):
                result = await invoke("temperature_stations", {"month": m})
                require(result == analysis.catalog(table, m), "Monthly coverage")
                absent += result["absent_rows"]
                expected += result["expected_per_station"]
                for code, count in result["observations"].items():
                    totals[code] += count
            require(expected == 8784 and expected - absent == len(table.rows), "Year coverage")
            if not synthetic:
                require(absent == 8 and sum(totals.values()) == 125319, "Archive coverage")

            compare = "compare_station_temperatures"
            profile = "temperature_hourly_profile"
            request = dict(month=month, left=left, right=right)
            sample = await invoke(compare, request)
            require(sample == analysis.compare(table, **request), "Native vs MCP")
            overall = sample["result"]
            require((overall["paired"], overall["mean_difference"]) ==
                    ((2, 0.5) if synthetic else (416, 3.1887)), "Sample contrast")
            for code in table.codes:
                if code == left:
                    continue
                query = dict(request, right=code)
                hourly = await invoke(profile, query)
                require(hourly == analysis.profile(table, **query), "Hourly contrast")
                summary = await invoke(compare, query)
                require(summary == analysis.compare(table, **query), "Total contrast")
                require(sum(h["paired"] for h in hourly["by_hour"]) == summary["result"]["paired"],
                        "Cross-check denominators")
                if code == empty:
                    require(summary["result"]["mean_difference"] is None, "Empty comparison")
                if code == right:
                    for h in hourly["by_hour"]:
                        single = await invoke(compare, dict(query, hour=h["hour"]))
                        require(single["result"] == h, "Single slot differs from profile")

            await invoke("temperature_stations", {"month": True}, "month")
            await invoke("temperature_stations", {"month": 13}, "month")
            await invoke(compare, dict(request, hour="1"), "hour")
            await invoke(compare, dict(request, hour=0), "hour")
            await invoke(compare, dict(request, right=left), "distinct")
            await invoke(profile, dict(request, right="unknown"), "distinct")
            require(await invoke(compare, request) == sample, "Recovery")

    print(json.dumps({
        "source": table.label, "python": platform.python_version(),
        "mcp_sdk": version("mcp"), "xlrd": version("xlrd"), "protocol": protocol,
        "transport": "stdio", "calls_including_rejections": calls,
        "expected_rejections": len(rejections), "native_matches": True, "recovery": True,
        "archive_sha256": None if synthetic else source.ZIP_SHA,
        "workbook_sha256": None if synthetic else source.XLS_SHA,
        "expected_calendar_rows": expected, "absent_rows": absent,
        "columns": len(totals), "columns_with_data": sum(n > 0 for n in totals.values()),
        "observations": sum(totals.values()), "example": sample,
    }, indent=2))


if __name__ == "__main__":
    from . import server
    server.table = fixture()
    server.server.run(transport="stdio")
