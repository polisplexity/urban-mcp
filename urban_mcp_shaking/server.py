"""Read-only ShakeMap queries over stdio."""
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field, StrictFloat, StrictStr

from . import overlay

server = FastMCP("Urban MCP historical shaking", instructions=(
    "State the event date, model, user-selected MMI threshold and unknown count. "
    "Count line stops separately at transfers. Never imply observed damage or safety."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
Threshold = Annotated[StrictFloat, Field(ge=1, le=10)]
Point = Annotated[list[StrictFloat], Field(min_length=2, max_length=2)]
Batch = Annotated[list[Point], Field(min_length=1, max_length=50)]


@server.tool(annotations=READ)
def metro_shaking_summary(threshold: Threshold) -> dict[str, Any]:
    """Count Metro line stops at or above a chosen MMI for the 19 September 2017 earthquake.

    Returns counts for the full inventory and each line code. The 2026 resource is a
    reference inventory, not a record of operations on the day. No damage estimates.
    """
    return overlay.summary(threshold)


@server.tool(annotations=READ)
def metro_shaking_stations(line: StrictStr, threshold: Threshold) -> dict[str, Any]:
    """List a line's stops, modelled MMI, nearest node and local range of enclosing nodes.

    Use a line code from metro_shaking_summary, keeping leading zeros. The range
    checks spatial sensitivity of this historical overlay. It is not a confidence interval.
    """
    return overlay.stations(line, threshold)


@server.tool(annotations=READ)
def shaking_at_points(coordinates: Batch, threshold: Threshold) -> dict[str, Any]:
    """Sample the September 2017 ShakeMap for 1 to 50 WGS84 [longitude, latitude] pairs.

    Supply a descriptive MMI cutoff. Results follow input order, indexed from zero.
    Outside the Valley of Mexico crop, MMI and threshold status are null. No forecast.
    """
    return overlay.points(coordinates, threshold)
