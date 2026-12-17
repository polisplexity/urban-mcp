"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
import platform
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import levels


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


async def run():
    args = ["-m", "urban_mcp_noise", "serve"]
    params = StdioServerParameters(command=sys.executable, args=args)
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"noise_month", "noise_station", "noise_change", "combine_laeq"}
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

            for station_id in levels.reference():
                result = await invoke("noise_station", dict(station_id=station_id))
                require(result == levels.station(station_id), "Station series mismatch")
            for metric in levels.PERIODS:
                for month in levels.MONTHS:
                    result = await invoke("noise_month", dict(month=month, metric=metric))
                    require(result == levels.monthly(month, metric), "Monthly ranking mismatch")
                    if month.startswith("2025"):
                        request = dict(before="2024" + month[4:], after=month, metric=metric)
                        result = await invoke("noise_change", request)
                        require(result == levels.change(**request), "Annual difference mismatch")
                        require(result["paired"] == 30, "Unexpected pair count")
            request = dict(start_utc="2025-02-01T00:00:00Z", laeq_db=[50, 70], seconds=[2700, 900])
            equivalent = await invoke("combine_laeq", request)
            require(equivalent == levels.equivalent(**request) and equivalent["laeq_db"] == 64.107772,
                    "Time-weighted energy mismatch")
            await invoke("noise_month", dict(month="2025-13"), "YYYY-MM")
            await invoke("noise_month", dict(month="2025-01", metric="Lden"), "Choose Ld")
            await invoke("noise_station", dict(station_id="RF-00"), "Unknown station")
            await invoke("noise_change", dict(before="2025-02", after="2025-01"), "chronological")
            for overrides, error in [
                (dict(start_utc="2024-01-01"), "UTC start"),
                (dict(seconds=[1]), "matching durations"),
                (dict(seconds=[0, 5]), "positive whole seconds"),
                (dict(laeq_db=[220, 70]), "finite LAeq"),
                (dict(seconds=[True, 10]), "valid integer"),
                (dict(laeq_db=["50", 70]), "valid number"),
            ]:
                await invoke("combine_laeq", dict(request, **overrides), error)
            sample = await invoke("noise_change", dict(before="2024-10", after="2025-10"))
            require(sample == levels.change("2024-10", "2025-10"), "Default metric after errors")
            require(sample["rows"][0]["delta_db"] == 8.7 and sample["rows"][-1]["station"] == "RF-18",
                    "Unexpected October result")
            print(json.dumps(dict(
                python=platform.python_version(), mcp=version("mcp"), protocol=protocol,
                calls=calls, expected_errors=rejections, recovered=True, snapshot=levels.DIGEST,
                synthetic=equivalent, october=[sample["rows"][0], sample["rows"][-1]],
                scope="Madrid monthly summaries and synthetic intervals only. No model or host trial."
            ), sort_keys=True, indent=2))
