"""Read-only IFC and CAD operations with no arbitrary paths or writes."""
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictInt, StrictStr

from . import plans

server = FastMCP("Urban MCP slab plans", instructions=(
    "Start with bim_slab_inventory. Use exact GlobalIds and storey elevations in mm. "
    "Retain the Esplan credit and local origin for derived drawings. "
    "These projections cannot establish legal site coverage or usable floor area."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
Ring = list[tuple[StrictInt, StrictInt]]


@server.tool(annotations=READ)
async def bim_slab_inventory() -> dict[str, Any]:
    """List all 15 Estonian example slabs, storeys, opening counts and projected areas.

    Storey reference elevations are in mm. Placed model Z ranges are in m.
    Native areas precede snapping. The plan area uses a 1 mm vertex grid.
    """
    return plans.inventory()


@server.tool(annotations=READ)
async def bim_slab_plan(global_id: StrictStr) -> dict[str, Any]:
    """Get a slab's projected outer and hole rings by exact IFC GlobalId.

    Each XY pair is in integer mm from origin_m in the placed model frame.
    Close each ring implicitly. Multiple polygons are possible.
    """
    return plans.slab_plan(global_id)


@server.tool(annotations=READ)
async def bim_level_overlap(left_mm: StrictInt = 0, right_mm: StrictInt = 3350) -> dict[str, Any]:
    """Measure projected overlap and differences between two assigned storeys in m².

    Use distinct elevations from -1200, 0, 3350, 6700, 10050 and 13400 mm.
    Union slabs within each storey first. These are containment groups, not Z slices.
    """
    return plans.overlap(left_mm, right_mm)


@server.tool(annotations=READ)
async def bim_plan_dxf(global_id: StrictStr | None = None, outer_mm: Ring | None = None,
                       holes_mm: list[Ring] | None = None) -> dict[str, Any]:
    """Return an R2010 DXF string with closed OUTLINE and VOID layers in mm.

    Supply one slab GlobalId OR an authorized outer ring and optional holes.
    Use integer XY pairs within ±100000000 mm, no closing repeat, 3–256 outer
    vertices, up to 24 holes and 512 vertices total. Save as UTF-8.
    """
    return plans.drawing(global_id, outer_mm, holes_mm)
