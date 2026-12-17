"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
import platform
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import analysis, engine


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify_lighting(percent):
    base = engine.run(90)
    scenario = engine.run(percent)
    weekdays = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday"}
    changed = 0
    for a, b in zip(base.hours, scenario.hours, strict=True):
        scheduled = a["day_type"] in weekdays and 9 <= a["hour_end"] + a["dst"] <= 17
        active = scheduled and percent != 90
        changed += active
        expected = a["lighting_kwh"] * (percent / 90 if active else 1)
        require(abs(b["lighting_kwh"] - expected) < 1e-7, "Unexpected lighting schedule")
        require(a["equipment_kwh"] == b["equipment_kwh"], "Equipment schedule changed")
    require(changed == (0 if percent == 90 else 2268), "Unexpected number of changed hours")
    return changed


async def run():
    args = ["-m", "urban_mcp_office", "serve"]
    params = StdioServerParameters(command=sys.executable, args=args)
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"office_energy_profile", "compare_office_lighting", "office_peak_day"}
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

            profile, compare, peak = "office_energy_profile", "compare_office_lighting", "office_peak_day"
            records = []
            expected = {45: (59631.66, 24235.26), 60: (61650.68, 23610.95),
                        75: (63672.52, 23001.50), 90: (65697.73, 22408.80)}
            for p in reversed(engine.OPTIONS):
                req = dict(weekday_percent=p)
                native = analysis.profile(p)
                data = await invoke(profile, req)
                require(native == data and data["hours"] == 8760, "Profile differs")
                require(sum(r["hours"] for r in data["months"]) == 8760, "Incomplete months")
                require(data["native_warnings"] > 0, "Review warning changes")
                for key, value in zip(("electricity_kwh", "gas_kwh"), expected[p]):
                    require(abs(data["annual"][key] - value) < 0.1, "Unexpected facility totals")
                contrast = await invoke(compare, req)
                require(contrast == analysis.compare(p), "Comparison differs")
                require(contrast["scenario"] == data["annual"], "Annual totals disagree")
                diff = contrast["scenario_minus_reference_kwh"]
                if p == 90:
                    require(not any(diff.values()), "Reference should equal itself")
                else:
                    require(diff["electricity_kwh"] < 0 < diff["gas_kwh"], "Energy trade-off")
                for month in data["months"]:
                    result = await invoke(peak, dict(req, month=month["month"]))
                    require(result == analysis.peak_day(p, month["month"]), "Peak day differs")
                    require(month["peak"] == result["peak"] and len(result["hourly"]) == 24,
                            "Peak profile differs")
                    require(max(h["electricity_kwh"] for h in result["hourly"])
                            == result["peak"]["hourly_average_kw"], "Peak mismatch")
                records.append({k: contrast[k] for k in (
                    "weekday_percent", "model_sha256", "native_warnings", "scenario",
                    "scenario_minus_reference_kwh", "scenario_peak")})
                records[-1]["lighting_hours_changed"] = verify_lighting(p)

            for value in (True, 50, "60", 60.5):
                await invoke(compare, {"weekday_percent": value}, "weekday_percent")
            await invoke(profile, {"weekday_percent": 0}, "weekday_percent")
            await invoke(peak, {"month": 13}, "month")
            await invoke(peak, {"month": False}, "month")
            require(await invoke(profile, {}) == analysis.profile(90), "Default or recovery failed")

    print(json.dumps({
        "python": platform.python_version(), "mcp_sdk": version("mcp"), "protocol": protocol,
        "transport": "stdio", "calls_including_rejections": calls,
        "expected_rejections": len(rejections), "native_matches": True, "recovery": True,
        "engine": engine.VERSION, "weather_sha256": engine.WEATHER_SHA,
        "hours_each": 8760, "monthly_peak_days_compared": 48,
        "limitations": data["limits"], "simulations": records,
    }, indent=2))
