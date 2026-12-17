"""Read-only comparisons and controlled exports of three Delft buildings."""
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictInt, StrictStr

from . import models
from .mesh import check

server = FastMCP("Urban MCP city models", instructions=(
    "Use building keys 4167, 4163 and 2194. Compare detail levels before OBJ export. "
    "Report failed screens and distinguish publisher values from mesh calculations. "
    "Keep © 3DBAG by tudelft3d and 3DGI, CC BY 4.0, EPSG:7415 and LoD with each derivative."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


@server.tool(annotations=READ)
async def city_model_compare(building: StrictStr = "4167") -> dict[str, Any]:
    """Compare Delft 4167, 4163 or 2194 across LoD 1.2, 1.3 and 2.2.

    Check each converted mesh and compare signed volume with 3DBAG. A null
    volume means the mesh failed screening. Levels represent the same building.
    """
    return models.compare(building)


@server.tool(annotations=READ)
async def city_model_surfaces(building: StrictStr = "4167", lod: StrictStr = "2.2") -> dict[str, Any]:
    """Count and measure roof, ground and wall polygons in source CityJSON.

    Choose Delft 4167, 4163 or 2194 and LoD 1.2, 1.3 or 2.2. Areas are in m².
    Source groups stay available even when OBJ triangulation fails.
    """
    return models.surfaces(building, lod)


@server.tool(annotations=READ)
async def city_model_obj(building: StrictStr = "4167", lod: StrictStr = "2.2") -> dict[str, Any]:
    """Return an attributed Wavefront OBJ string for a screened Delft mesh.

    Choose 4167, 4163 or 2194 and LoD 1.2, 1.3 or 2.2. Check city_model_compare
    first. Preserve metres, NAP elevations and the source alongside the OBJ.
    """
    return models.export(building, lod)


@server.tool(annotations=READ)
async def city_mesh_check(vertices_mm: list[tuple[StrictInt, StrictInt, StrictInt]],
                          triangles: list[tuple[StrictInt, StrictInt, StrictInt]]) -> dict[str, Any]:
    """Screen an authorized mesh for edge, winding, connectivity and collapsed faces.

    Supply 3–256 unique XYZ vertices in integer mm within ±10^9 on each axis,
    plus 1–512 outward triangles with zero-based indices. Use a common local
    Cartesian frame. Volume in m³ is withheld on failure. No intersection test.
    """
    return check(vertices_mm, triangles)
