"""Read-only hourly temperature tools over stdio."""
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictInt, StrictStr

from . import analysis, source

server = FastMCP("Urban MCP station temperatures", instructions=(
    "List codes with temperature_stations first. Preserve the source, month, paired count, "
    "coverage, direction and uncertainty. Avoid forecasts or causal and spatial claims."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
table: source.Table


@server.tool(annotations=READ)
def temperature_stations(month: StrictInt) -> dict[str, Any]:
    """Count reported hourly values by REDMET station code for a 2024 month (1 to 12).

    Includes codes with no measurements and the expected calendar denominator.
    """
    return analysis.catalog(table, month)


@server.tool(annotations=READ)
def compare_station_temperatures(month: StrictInt, left: StrictStr, right: StrictStr,
                                 hour: StrictInt | None = None) -> dict[str, Any]:
    """Compare two distinct codes in a 2024 month. Optionally restrict HORA to 1 through 24.

    Reports matched air temperature differences in degrees Celsius, left minus right,
    plus coverage, missingness and spread. No pairs means null estimates.
    """
    return analysis.compare(table, month, left, right, hour)


@server.tool(annotations=READ)
def temperature_hourly_profile(month: StrictInt, left: StrictStr, right: StrictStr) -> dict[str, Any]:
    """Break a 2024 monthly station comparison down by each of the 24 source hours.

    Read paired counts for each hour. Different hours can cover different days.
    """
    return analysis.profile(table, month, left, right)
