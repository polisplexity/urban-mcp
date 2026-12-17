"""Read-only monthly station queries and one independent calculator."""
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field, StrictFloat, StrictInt, StrictStr

from . import levels

server = FastMCP("Urban MCP environmental noise", instructions=(
    "Keep Madrid station summaries separate from operator inputs. Report the metric, "
    "period, denominator and exclusions. A monitor does not identify a sound source."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


@server.tool(annotations=READ)
async def noise_month(month: StrictStr, metric: StrictStr = "Ln") -> dict[str, Any]:
    """Rank Madrid stations by monthly dB, including nulls. Use YYYY-MM in 2024 or 2025.

    Madrid local periods: Ld 07–19, Le 19–23, Ln 23–07, LAeq whole month.
    """
    return levels.monthly(month, metric)


@server.tool(annotations=READ)
async def noise_station(station_id: StrictStr) -> dict[str, Any]:
    """Read 24 monthly rows, period levels, labels and coverage for one Madrid ID such as RF-01."""
    return levels.station(station_id)


@server.tool(annotations=READ)
async def noise_change(before: StrictStr, after: StrictStr, metric: StrictStr = "Ln") -> dict[str, Any]:
    """Compare two Madrid months (YYYY-MM in 2024–25) by after minus before in dB.

    Choose Ld, Le, Ln or LAeq. Review label changes and missing values excluded from differences.
    """
    return levels.change(before, after, metric)


@server.tool(annotations=READ)
async def combine_laeq(start_utc: StrictStr,
                       laeq_db: Annotated[list[StrictFloat], Field(min_length=1, max_length=288)],
                       seconds: Annotated[list[StrictInt], Field(min_length=1, max_length=288)]) -> dict[str, Any]:
    """Combine consecutive A-weighted equivalent levels at one receiver using duration weights.

    Start YYYY-MM-DDTHH:MM:SSZ. Give 1–288 finite dB levels (-50 to 200) and corresponding
    whole positive durations in seconds up to 24 hours total. No gaps, simultaneous sources,
    peak levels, percentiles or monthly summaries. Use only authorized data.
    """
    return levels.equivalent(start_utc, laeq_db, seconds)
