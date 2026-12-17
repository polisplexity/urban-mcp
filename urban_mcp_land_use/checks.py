"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
import math
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import stock


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


async def run():
    params = StdioServerParameters(command=sys.executable, args=["-m", "urban_mcp_land_use", "serve"])
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"find_land_use_areas", "compare_land_use", "land_use_scenario"}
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

            offset = 0
            seen = []
            while offset is not None:
                page = await invoke("find_land_use_areas", {"offset": offset, "limit": 30})
                require(page == stock.find(offset=offset, limit=30), "Page differs from native result")
                seen.extend(r["code"] for r in page["areas"])
                offset = page["next_offset"]
            require(seen == list(stock.database()) and len(seen) == 309, "District coverage")
            city = await invoke("find_land_use_areas", {"query": "MANchester"})
            require(city["count"] == 1 and city["areas"][0]["code"] == "E08000003", "Search failed")
            require((await invoke("find_land_use_areas", {"query": "no match"}))["count"] == 0, "Empty result")

            async def compare(left, right):
                result = await invoke("compare_land_use", {"left_code": left, "right_code": right})
                require(result == stock.compare(left, right), "Native and protocol results differ")
                for side in ("left", "right"):
                    total = math.fsum(x[side]["ha"] for x in result["groups"].values()
                                      if x[side]["ha"] is not None)
                    require(abs(total - result[side]["total_ha"]) < .000008, "Area conservation")
                return result

            # Check each authority through the protocol, wrapping the odd last row.
            for i in range(0, len(seen), 2):
                await compare(seen[i], seen[(i+1) % len(seen)])
            sample = await compare("E08000003", "E08000025")
            developed = sample["subtotals"]["developed"]
            require(abs(developed["difference_pp"] - 9.66396) < .000001
                    and developed["difference_ha"] < 0, "Published example")
            missing = await compare("E09000001", "E06000053")
            require(missing["groups"]["agriculture"]["difference_pp"] is None
                    and missing["groups"]["vacant"]["difference_ha"] is None, "Source dashes")
            transfer = dict(code="E08000003", from_group="vacant", to_group="residential", hectares=10)
            example = await invoke("land_use_scenario", transfer)
            require(example == stock.transfer(**transfer), "Scenario differs from native result")
            await invoke("land_use_scenario", {**transfer, "hectares": 53}, "exceeds")
            await invoke("land_use_scenario", {**transfer, "hectares": True}, "hectares")
            await invoke("land_use_scenario", {**transfer, "hectares": "10"}, "hectares")
            await invoke("land_use_scenario", {**transfer, "from_group": "developed"}, "group keys")
            await invoke("land_use_scenario", {**transfer, "code": "E06000053"}, "Source dash")
            await invoke("compare_land_use", dict(left_code="E08000003", right_code="E08000003"), "distinct")
            await invoke("compare_land_use", dict(left_code="England", right_code="E08000025"), "Unknown")
            await invoke("find_land_use_areas", {"offset": -1}, "offset")
            await invoke("find_land_use_areas", {"limit": True}, "limit")
            require(await compare("E08000003", "E08000025") == sample, "Recovery or immutability failed")

    print(json.dumps({
        "mcp_sdk": version("mcp"), "protocol": protocol, "transport": "stdio",
        "calls_including_rejections": calls, "expected_rejections": len(rejections),
        "districts_checked": len(seen), "native_matches": True, "recovery": True,
        "left": sample["left"], "right": sample["right"], "developed": developed,
        "gardens": sample["groups"]["gardens"], "synthetic_transfer": example["changes"],
        "source": stock.PROVENANCE, "limits": stock.LIMITS,
    }, indent=2))
