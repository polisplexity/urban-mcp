"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
import platform
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import channels


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


async def run():
    args = ["-m", "urban_mcp_participation", "serve"]
    params = StdioServerParameters(command=sys.executable, args=args)
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"consultation_channels", "compare_consultations", "audit_consultation"}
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

            summary, compare, audit = "consultation_channels", "compare_consultations", "audit_consultation"
            for start in range(2004, 2014):
                for end in range(start, 2014):
                    args = dict(first_year=start, last_year=end)
                    response = await invoke(summary, args)
                    require(response == channels.channels(**args), "Coverage or counts differ")
            for left in channels.reference():
                for right in channels.reference():
                    if left == right:
                        continue
                    data = await invoke(compare, dict(left=left, right=right))
                    require(data == channels.compare(left, right), "Consultation pair differs")

            counts = dict(responses=200, online=70, in_person=90, other=20)
            samples = []
            for args in [counts, dict(counts, invited=500, unique_respondents=175),
                         dict(counts, other=40), dict(responses=0, online=0, in_person=0, other=0)]:
                result = await invoke(audit, args)
                require(result == channels.audit(**args), "Aggregate response audit differs")
                samples.append(result)
            require(samples[1]["invitation_response_percent"] == 35, "Invitation denominator")
            require(samples[1]["online_upper_percent"] == 45, "Channel uncertainty")

            for name, args, error in [
                (summary, dict(first_year=2010, last_year=2009), "year range"),
                (summary, dict(last_year=2014), "year range"),
                (compare, dict(left="2004-06", right="2004-06"), "different YYYY-MM"),
                (compare, dict(left="2012-01", right="2004-06"), "different YYYY-MM"),
                (audit, dict(counts, online=True), "valid integer"),
                (audit, dict(counts, other=-1), "integer response counts"),
                (audit, dict(counts, other=41), "exceed responses"),
                (audit, dict(counts, invited=500), "both invitation counts"),
                (audit, dict(counts, invited=500, unique_respondents=201), "closed invitation group"),
                (audit, dict(counts, invited=120, unique_respondents=150), "closed invitation group"),
            ]:
                await invoke(name, args, error)
            report = await invoke(summary, {})
            require(report == channels.channels(), "Recovery after invalid calls")
            require(report["online_comparable"] == 6555 and report["comparable_responses"] == 44614,
                    "Survey denominator drift")
            print(json.dumps(dict(
                python=platform.python_version(), mcp=version("mcp"), protocol=protocol,
                calls=calls, expected_errors=rejections, recovered=True, synthetic=samples[1],
                madrid={k: v for k, v in report.items() if k != "rows"},
                mobile_exception=report["rows"][0], last_pair=channels.compare("2013-09", "2013-10"),
            ), sort_keys=True, indent=2))
