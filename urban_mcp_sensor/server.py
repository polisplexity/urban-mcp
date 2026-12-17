"""Read-only quarter-hour coverage and rolling peaks."""
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

from . import counts

server = FastMCP("Urban MCP sensor coverage", instructions=(
    "Separate observation intervals from result time. Include coverage, threshold and units. "
    "A late result does not establish an outage or when the number first became public."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sensor: StrictStr
    unit: StrictStr
    start_utc: StrictStr
    count: StrictInt | None
    result_utc: StrictStr | None


@server.tool(annotations=READ)
async def bike_sensor_week(delay_minutes: StrictInt = 15) -> dict[str, Any]:
    """Audit Hamburg bicycle detections for 7–13 December 2026 by local day.

    Set a budget of 0–10080 minutes after each quarter hour ends. Compare all
    recorded counts with the subset whose result timestamps meet the budget.
    """
    return counts.week(delay_minutes)


@server.tool(annotations=READ)
async def bike_sensor_day(date_cet: StrictStr, delay_minutes: StrictInt = 15) -> dict[str, Any]:
    """Read 96 intervals on a Hamburg date (2026-12-07 to 2026-12-13, UTC+1).

    Includes UTC starts, observation IDs, counts, result timestamps, delay in
    milliseconds from the exclusive end, and status at a 0–10080 minute budget.
    """
    return counts.day(date_cet, delay_minutes)


@server.tool(annotations=READ)
async def bike_peak_window(window_minutes: StrictInt = 60,
                           delay_minutes: StrictInt | None = None) -> dict[str, Any]:
    """Find all tied rolling peaks within the Hamburg week using 15, 30, 60 or 120 minutes.

    Omit delay_minutes for the full archive. Set 0–10080 to require every quarter hour
    in the window to meet that result delay budget. Never fill gaps with zeros.
    """
    return counts.peak(window_minutes, delay_minutes)


@server.tool(annotations=READ)
async def audit_sensor_counts(sensor: StrictStr, start_utc: StrictStr, slots: StrictInt,
                              readings: Annotated[list[Reading], Field(max_length=96)],
                              delay_minutes: StrictInt = 15) -> dict[str, Any]:
    """Check 1–96 consecutive quarter hours for a single anonymous count sensor.

    Each row repeats sensor and unit "count", with start_utc, count (integer or null)
    and result_utc (or null). Use UTC timestamps ending in Z, up to milliseconds.
    Omit absent rows. Result delay budget is 0–10080 minutes after interval end.
    """
    return counts.supplied(sensor, start_utc, slots, [r.model_dump() for r in readings], delay_minutes)
