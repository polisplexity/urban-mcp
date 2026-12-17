"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
from random import Random
import platform
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import model


def benchmark(arrivals, seconds, pattern, seed, rule):
    """Calculate waits from remaining service workload without Mesa or customer lists."""
    rng = Random(seed)
    available = [0, 0]
    waits = []
    for bucket, n in enumerate(arrivals):
        for i in range(n):
            t = 900 * bucket + (int((i + 0.5) * 900 / n) if pattern == "spread" else 0)
            work = [max(0, at - t) for at in available]
            sizes = [(v + seconds - 1) // seconds for v in work]
            lane = rng.getrandbits(1)
            if rule == "shorter_line" and sizes[0] != sizes[1]:
                lane = int(sizes[1] < sizes[0])
            if rule == "shared_line":
                lane = int(work[1] < work[0])
            waits.append(work[lane])
            available[lane] = t + work[lane] + seconds
    return sum(waits), max(waits, default=None), max(0, max(available) - len(arrivals) * 900)


def check_result(data):
    for rule, result in data["rules"].items():
        expected = benchmark(data["arrivals"], data["service_seconds"], data["pattern"], data["seed"], rule)
        require((result["total_wait_seconds"], result["maximum_wait_seconds"],
                 result["seconds_beyond_horizon"]) == expected, "Workload calculation differs")
        require(sum(result["served_by_counter"]) == data["total"], "Lost visitors")
        require([r["arrivals"] for r in result["by_arrival_quarter"]] == data["arrivals"], "Cohort drift")



def require(condition, reason):
    if not condition:
        raise ValueError(reason)


async def run():
    args = ["-m", "urban_mcp_queue", "serve"]
    params = StdioServerParameters(command=sys.executable, args=args)
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"bike_queue_scenario", "queue_from_counts", "queue_seed_sweep"}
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

            city, custom, sweep = "bike_queue_scenario", "queue_from_counts", "queue_seed_sweep"
            monday = "2026-12-07"
            for day in range(7, 14):
                for pattern in ("spread", "batch"):
                    args = dict(date_cet=f"2026-12-{day:02d}", pattern=pattern, seed=day)
                    data = await invoke(city, args)
                    require(data == model.compare(**args), "Native and MCP scenarios differ")
                    check_result(data)
                    other = await invoke(custom, dict(arrivals=data["arrivals"], pattern=pattern, seed=day))
                    require(other["rules"] == data["rules"], "Input origin changed the simulation")
                    require("station" not in other, "Supplied inputs inherited source attribution")
            for values in ([0], [1, 0, 5], [200] * 4, [3] * 16):
                args = dict(arrivals=values, pattern="batch", service_seconds=180, seed=10000)
                data = await invoke(custom, args)
                require(data == model.compare(**args), "Operator comparison differs")
                check_result(data)

            sweeps = []
            for args in (dict(date_cet=monday), dict(arrivals=[4, 0, 9], pattern="batch", service_seconds=35)):
                data = await invoke(sweep, args)
                require(data == model.sweep(**args), "Native and MCP sweeps differ")
                for rule, result in data["rules"].items():
                    expected = [benchmark(data["arrivals"], data["service_seconds"], data["pattern"], s, rule)[0]
                                for s in range(1, 2 if rule == "shared_line" else 21)]
                    require(result["total_wait_seconds"] == expected, "Seed order or totals differ")
                sweeps.append(data)
            for name, args, error in [
                (city, dict(date_cet="2026-12-14"), "Hamburg date"),
                (city, dict(date_cet=monday, pattern="exact"), "spread or batch"),
                (city, dict(date_cet=monday, service_seconds=4), "Service time"),
                (custom, dict(arrivals=[10], seed=0), "Seed must"),
                (custom, dict(arrivals=[-1]), "integer counts"),
                (custom, dict(arrivals=[200] * 5), "800 total"),
                (custom, dict(arrivals=[False]), "valid integer"),
                (custom, dict(arrivals=[1.25]), "valid integer"),
                (sweep, {}, "exactly one"),
                (sweep, dict(date_cet=monday, arrivals=[1]), "exactly one"),
            ]:
                await invoke(name, args, error)
            final = await invoke(city, dict(date_cet=monday))
            require(final == model.compare(date_cet=monday), "Recovery or default settings differ")
            check_result(final)
            require(final["total"] == 264, "Hamburg profile changed")
            sample = {k: {f: v for f, v in r.items() if f != "by_arrival_quarter"}
                      for k, r in final["rules"].items()}
            print(json.dumps(dict(
                python=platform.python_version(), mesa=version("mesa"), mcp=version("mcp"),
                protocol=protocol, calls=calls, expected_errors=rejections, recovered=True,
                monday_seed_one=sample, monday_sweep=sweeps[0], synthetic_sweep=sweeps[1],
            ), sort_keys=True, indent=2))
