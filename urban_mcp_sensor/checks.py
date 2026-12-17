"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
import platform
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import counts


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


async def run():
    args = ["-m", "urban_mcp_sensor", "serve"]
    params = StdioServerParameters(command=sys.executable, args=args)
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"bike_sensor_week", "bike_sensor_day", "bike_peak_window", "audit_sensor_counts"}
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

            for budget in (0, 5, 15, 60, 1440, 10080):
                week = await invoke("bike_sensor_week", dict(delay_minutes=budget))
                require(week == counts.week(budget), "Weekly response mismatch")
                require(week["observed_sum"] == 3793 and week["zero_slots"] == 145, "Weekly fixture drift")
                for daily in week["days"]:
                    request = dict(date_cet=daily["date_cet"], delay_minutes=budget)
                    result = await invoke("bike_sensor_day", request)
                    require(result == counts.day(**request), "Daily rows differ")
                    require(all(result[k] == v for k, v in daily.items()), "Day and week disagree")
                for minutes in (15, 30, 60, 120):
                    request = dict(window_minutes=minutes, delay_minutes=budget)
                    result = await invoke("bike_peak_window", request)
                    require(result == counts.peak(**request), "Filtered peaks differ")

            first = dict(sensor="A", unit="count", start_utc="2026-12-08T00:00:00Z",
                         count=0, result_utc="2026-12-08T00:30:00Z")
            last = dict(first, start_utc="2026-12-08T00:30:00Z", count=7, result_utc=None)
            example = dict(sensor="A", start_utc=first["start_utc"], slots=3, readings=[last, first])
            supplied = await invoke("audit_sensor_counts", example)
            require(supplied == counts.supplied(**example), "Operator case differs")
            require(supplied["within_sum"] == 0 and supplied["observed_sum"] == 7
                    and supplied["status"] == dict(within=1, absent=1, unknown_time=1), "Gap semantics")
            await invoke("bike_sensor_week", dict(delay_minutes=-1), "result delay budget")
            await invoke("bike_sensor_day", dict(date_cet="2026-12-14"), "Hamburg date")
            await invoke("bike_peak_window", dict(window_minutes=45), "minute window")
            await invoke("bike_peak_window", dict(delay_minutes=True), "valid integer")
            await invoke("audit_sensor_counts", dict(example, readings=[first, first]), "Duplicate")
            for change, error in [
                (dict(sensor="B"), "Mixed sensor"),
                (dict(unit="km/h"), "Mixed sensor"),
                (dict(start_utc="2026-12-08T00:01:00Z"), "off a quarter"),
                (dict(result_utc="2026-12-08T00:20:00"), "UTC timestamp"),
                (dict(count=-2), "nonnegative"),
                (dict(count=True), "valid integer"),
                (dict(extra=7), "Extra inputs"),
            ]:
                await invoke("audit_sensor_counts", dict(example, readings=[dict(first, **change)]), error)
            peak = await invoke("bike_peak_window", {})
            require(peak == counts.peak() and peak["peak_detections"] == 122, "Full peak after errors")
            filtered = await invoke("bike_peak_window", dict(delay_minutes=15))
            require(filtered["peak_detections"] == 62 and filtered["complete"] == 147, "Budgeted peak")
            report = await invoke("bike_sensor_week", {})
            require(report["status"] == dict(within=155, late=517), "Result delay counts")
            print(json.dumps(dict(
                python=platform.python_version(), mcp=version("mcp"), protocol=protocol,
                calls=calls, expected_errors=rejections, recovered=True,
                synthetic=supplied, full=peak, filtered=filtered, weekly=report,
            ), sort_keys=True, indent=2))
