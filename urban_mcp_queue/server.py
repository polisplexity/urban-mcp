"""Compare synthetic queue choices without executing caller code."""
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field, StrictInt, StrictStr

from . import model

server = FastMCP("Urban MCP queue choice", instructions=(
    "Label all waits as simulated. Report arrival pattern, service time, counts and seed design. "
    "Hamburg recorded bicycle detections only. No queue or choice was observed."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
Counts = Annotated[list[StrictInt], Field(min_length=1, max_length=16)]


@server.tool(annotations=READ)
async def bike_queue_scenario(date_cet: StrictStr, service_seconds: StrictInt = 60,
                              pattern: StrictStr = "spread", seed: StrictInt = 1) -> dict[str, Any]:
    """Simulate two hypothetical counters using 07–10 CET bicycle volumes in Hamburg.

    Choose 2026-12-07 through 2026-12-13, 5–180 seconds per visit, spread or batch
    arrivals, seed 1–10000. Compare random, shorter and shared lines in seconds.
    """
    return model.compare(date_cet=date_cet, service_seconds=service_seconds, pattern=pattern, seed=seed)


@server.tool(annotations=READ)
async def queue_from_counts(arrivals: Counts, service_seconds: StrictInt = 60,
                            pattern: StrictStr = "spread", seed: StrictInt = 1) -> dict[str, Any]:
    """Simulate random, shorter and shared lines at two counters with your aggregate arrivals.

    Use 1–16 consecutive 15-minute counts of 0–200, up to 800 total. Use 5–180 seconds
    per visit, spread or batch arrivals, seed 1–10000. Do not replace missing counts by zero.
    """
    return model.compare(arrivals=arrivals, service_seconds=service_seconds, pattern=pattern, seed=seed)


@server.tool(annotations=READ)
async def queue_seed_sweep(date_cet: StrictStr | None = None, arrivals: Counts | None = None,
                           service_seconds: StrictInt = 60, pattern: StrictStr = "spread") -> dict[str, Any]:
    """Compare 20 paired seeds for separate lines with one deterministic shared line.

    Provide either a Hamburg morning date (2026-12-07 to 2026-12-13) or 1–16 consecutive
    quarter-hour counts (0–200 each, at most 800 total). Use 5–180 seconds per visit
    and spread or batch arrivals. Results are scenarios, not confidence intervals.
    """
    return model.sweep(date_cet, arrivals, service_seconds, pattern)
