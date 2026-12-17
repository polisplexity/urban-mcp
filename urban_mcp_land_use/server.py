"""Read-only stdio tools for one English land-use publication."""
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictFloat, StrictInt, StrictStr

from . import stock

server = FastMCP("Urban MCP land use", instructions=(
    "Use find_land_use_areas first, then compare distinct district codes. "
    "Use land_use_scenario only for an explicit hypothetical transfer. "
    "Keep April 2022, 2021 boundaries, missing values and attribution visible."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


@server.tool(annotations=READ)
def find_land_use_areas(query: StrictStr = "", offset: StrictInt = 0, limit: StrictInt = 20) -> dict[str, Any]:
    """Find English districts by name fragment or ONS code in the April 2022 table.

    Leave query empty to browse 309 districts. Follow next_offset. Limit 1 to 30.
    """
    return stock.find(query, offset, limit)


@server.tool(annotations=READ)
def compare_land_use(left_code: StrictStr, right_code: StrictStr) -> dict[str, Any]:
    """Compare 13 land-use groups across two 2021 English district codes.

    Returns April 2022 hectares and percentages with left minus right differences
    in hectares and percentage points. Subtotals overlap groups. Dashes stay null.
    """
    return stock.compare(left_code, right_code)


@server.tool(annotations=READ)
def land_use_scenario(code: StrictStr, from_group: StrictStr, to_group: StrictStr,
                      hectares: StrictFloat) -> dict[str, Any]:
    """Test a hypothetical transfer at constant total area using compare_land_use group keys.

    Provide a positive hectare amount with up to six decimals. No site selection,
    prediction, change to source data or inference of land availability.
    """
    return stock.transfer(code, from_group, to_group, hectares)
