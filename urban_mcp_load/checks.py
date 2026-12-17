"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
import platform
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import bindings, profiles


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


async def run():
    args = ["-m", "urban_mcp_load", "serve"]
    params = StdioServerParameters(command=sys.executable, args=args)
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"grid_import_summary", "grid_import_day", "coincident_load"}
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

            summary, daily, supplied = "grid_import_summary", "grid_import_day", "coincident_load"
            raw = profiles.reference()
            verified = bindings.reference()
            require(raw == verified, "Native bindings changed the source profiles")
            samples = []
            for flagged in (False, True):
                request = dict(include_flagged=flagged)
                whole = await invoke(summary, request)
                require(whole == profiles.historical(raw, **request), "Monthly totals differ")
                require(whole["coincident_peak_kw"] == 282.87, "Peak value")
                require(whole["included_intervals"] == (720 if flagged else 640), "Coverage")
                days = []
                for day in range(1, 31):
                    result = await invoke(daily, dict(request, day=day))
                    require(result == profiles.historical(raw, day=day, **request), "Day differs")
                    require(len(result["hours"]) == 24, "Missing UTC label")
                    days.append(result)
                require(abs(sum(r["energy_kwh"] for r in days) - whole["energy_kwh"]) < 1e-7,
                        "Daily energy mismatch")
                require(max(r["coincident_peak_kw"] for r in days) == whole["coincident_peak_kw"],
                        "Daily maxima mismatch")
                samples.append(whole)

            subset = dict(sites=["warehouse", "institute"])
            require(await invoke(summary, subset) == profiles.historical(raw, **subset), "Site filter")
            require(await invoke(daily, dict(subset, day=12)) ==
                    profiles.historical(raw, day=12, **subset), "Daily site filter")

            test = dict(start_utc="2020-01-01T00:00:00Z", interval_minutes=15, unit="kW",
                        series={"first": [1, 3, 2, 0], "second": [4, 3, 1, 0]})
            for unit, factor in (("W", 1000), ("kW", 1), ("MW", 0.001)):
                request = dict(test, unit=unit, series={
                    k: [v * factor for v in values] for k, values in test["series"].items()})
                result = await invoke(supplied, request)
                require(result == bindings.supplied(**request), "Supplied profiles differ")
                require(result["coincident_peak_kw"] == 6 and result["sum_individual_peaks_kw"] == 7
                        and result["energy_kwh"] == 3.5, "Synthetic quarter-hour arithmetic")

            await invoke(daily, {"day": 31}, "day")
            await invoke(summary, {"sites": ["school", "school"]}, "distinct")
            await invoke(summary, {"include_flagged": 1}, "include_flagged")
            await invoke(supplied, dict(test, interval_minutes=True), "interval_minutes")
            await invoke(supplied, dict(test, unit="kWh"), "unit")
            await invoke(supplied, dict(test, series={"a": [0, 1], "b": [1, 1, 1]}), "equal length")
            await invoke(supplied, dict(test, series={"a": [0, True], "b": [1, 1]}), "series")
            await invoke(supplied, dict(test, series={"a": [0, -1], "b": [1, 1]}), "nonnegative")
            await invoke(supplied, dict(test, start_utc="2020-01-01T00:05:00Z"), "align")
            require(await invoke(supplied, test) == bindings.supplied(**test), "Operator recovery")
            require(await invoke(summary, {}) == samples[0], "Reference recovery")

    print(json.dumps({
        "python": platform.python_version(), "protocol": protocol, "transport": "stdio",
        "versions": {p: version(p) for p in ("mcp", "pandapower", "pandas", "OpenDSSDirect.py",
                                             "dss-python", "dss-python-backend")},
        "calls_including_rejections": calls, "expected_rejections": len(rejections),
        "native_matches": True, "recovery": True, "extract_sha256": profiles.SHA,
        "values_per_binding": 2880, "daily_profiles": 60,
        "unflagged": samples[0], "all_published": samples[1],
    }, indent=2))
