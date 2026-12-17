"""A bounded, offline stdio interface to four annual simulations."""
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field, StrictInt

from . import analysis

server = FastMCP("Urban MCP reference office", instructions=(
    "Choose a weekday lighting level of 45, 60, 75 or 90 percent. A first run takes several seconds. "
    "Report gas separately from electricity. Preserve native warnings and the reference model scope."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
Percent = Annotated[StrictInt, Field(json_schema_extra={"enum": [45, 60, 75, 90]})]


@server.tool(annotations=READ)
def office_energy_profile(weekday_percent: Percent = 90) -> dict[str, Any]:
    """Simulate the Chicago reference office and report annual and monthly kWh by meter.

    The weekday 08:00 to 17:00 lighting fraction is 45, 60, 75 or 90 percent (reference).
    The typical year contains 8,760 hours. End uses are already included in facility totals.
    """
    return analysis.profile(weekday_percent)


@server.tool(annotations=READ)
def compare_office_lighting(weekday_percent: Percent) -> dict[str, Any]:
    """Compare a lighting fraction with the 90 percent reference using annual simulations.

    Use 45, 60, 75 or 90. Differences are scenario minus reference. Gas input and electricity
    are separate. Each run has its own peak hour. No tariffs, recommendations or measured savings.
    """
    return analysis.compare(weekday_percent)


@server.tool(annotations=READ)
def office_peak_day(month: StrictInt, weekday_percent: Percent = 90) -> dict[str, Any]:
    """Show 24 hourly readings for the day of a month's highest mean electrical demand.

    Month is 1 through 12. Use weekday lighting of 45, 60, 75 or 90 percent.
    Each scenario selects its own day. Hour 24 belongs to that day.
    """
    return analysis.peak_day(weekday_percent, month)
