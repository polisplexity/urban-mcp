"""Read-only LiDAR screening in centimetres."""
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictInt

from . import heights

server = FastMCP("Urban MCP LiDAR", instructions=(
    "Report the support radius, count of matched and missing building points, units and source. "
    "Preserve © swisstopo on Swiss outputs. Use only authorized, consistently referenced points. "
    "Never infer legal or individual building heights."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


@server.tool(annotations=READ)
async def lidar_height_summary(radius_m: StrictInt = 3) -> dict[str, Any]:
    """Check signed building heights above ground in a 20 m Zürich sample from 2018.

    Use the closest class 2 point within 1–5 m horizontally per class 6 return.
    Report nearest-rank P95 in cm among unique matches. Ties and gaps are excluded.
    """
    return heights.summary(radius_m)


@server.tool(annotations=READ)
async def lidar_height_grid(radius_m: StrictInt = 3) -> dict[str, Any]:
    """Map P95 cm and missing support in sixteen 5 m cells. Use 1–5 m radius.

    East and north mark the southwest corner relative to the returned origin in Zürich.
    Ground searches cross cell boundaries. Empty or unsupported cells have null heights.
    """
    return heights.grid(radius_m)


@server.tool(annotations=READ)
async def lidar_height_strip(north_m: StrictInt, radius_m: StrictInt = 3, offset: StrictInt = 0) -> dict[str, Any]:
    """Get an east-west section of Zürich building points, one metre wide.

    Choose a north offset of 0–19 m and search radius of 1–5 m. Follow next_offset
    until null. Coordinates are cm from origin_m. Statistics cover the whole strip.
    """
    return heights.strip(north_m, radius_m, offset)


@server.tool(annotations=READ)
async def lidar_sample_heights(points: list[tuple[StrictInt, StrictInt, StrictInt, StrictInt]],
                               radius_m: StrictInt = 3) -> dict[str, Any]:
    """Check a supplied sample of 1–500 [east_cm, north_cm, z_cm, class] rows.

    Use integer cm within ±10^9 in one projected frame and one vertical datum.
    Remove withheld points. Supply class 6 targets and class 2 ground including a
    buffer for the 1–5 m radius. P95 cm excludes missing and tied nearest ground.
    """
    return heights.supplied(points, radius_m)
