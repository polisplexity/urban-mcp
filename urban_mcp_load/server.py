"""Read-only coincident load summaries over stdio."""
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr

from . import bindings, profiles

server = FastMCP("Urban MCP electric load", instructions=(
    "Report the common interval count, flag policy, date and power units. "
    "A coincident peak differs from adding individual maxima and is not a network capacity."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
Sites = Annotated[list[StrictStr], Field(min_length=2, max_length=4)]
Readings = Annotated[list[StrictFloat], Field(min_length=2, max_length=672)]
Series = Annotated[dict[StrictStr, Readings], Field(min_length=2, max_length=12)]


@server.tool(annotations=READ)
async def grid_import_summary(sites: Sites | None = None,
                              include_flagged: StrictBool = False) -> dict[str, Any]:
    """Compare the joint peak with separate peaks for September 2016 in Konstanz.

    Choose 2 to 4 of warehouse, craft, institute, school. Omit sites for all four.
    Exclude hours touching publisher interpolation flags by default. UTC, kW and kWh.
    """
    return profiles.historical(bindings.reference(), sites, include_flagged)


@server.tool(annotations=READ)
async def grid_import_day(day: StrictInt, sites: Sites | None = None,
                          include_flagged: StrictBool = False) -> dict[str, Any]:
    """Inspect a September 2016 day (1 to 30) with 24 UTC rows and contributions in kW.

    Choose 2 to 4 of warehouse, craft, institute, school or omit for all four.
    Excluded hours keep their labels and flagged sites with null power.
    """
    return profiles.historical(bindings.reference(), sites, include_flagged, day)


@server.tool(annotations=READ)
async def coincident_load(start_utc: StrictStr, interval_minutes: StrictInt,
                          unit: StrictStr, series: Series) -> dict[str, Any]:
    """Compare simultaneous active imports for 2 to 12 aligned series. Use anonymous short IDs.

    Supply nonnegative mean W, kW or MW per 15 or 60 minutes, whole-watt precision.
    Start at an aligned YYYY-MM-DDTHH:MM:00Z. Each list spans 2 intervals to 7 days.
    No missing values, exports, cumulative readings or energy units. Results use kW and kWh.
    """
    return bindings.supplied(start_utc, interval_minutes, unit, series)
