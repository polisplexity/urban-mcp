"""Isolated stdio interface for a single mounted package. No acquisition tools."""
from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictInt

from . import local_study
from .preflight import diagnose


READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)

mcp = FastMCP("Urban MCP local walking checks", instructions=(
    "Use walking_local_preflight with the exact supplied city key. Review blockers and warnings. "
    "This server checks local inputs only. A passing synthetic example is not municipal evidence."
))
study = FastMCP("Urban MCP local walking study", instructions=(
    "Check walking_local_preflight with the supplied city key. Stop on blockers. Run a fresh baseline and a "
    "separate declared closure. Compare both IDs and read every page of the evidence. Preserve study kind, "
    "source, input hashes, limitations and units. A synthetic example is never municipal evidence."
))


@mcp.tool(annotations=READ)
@study.tool(annotations=READ)
def walking_local_preflight(city: str) -> dict:
    """Check one offline walking package. Inspect input_checks_passed, blockers and connector counts."""
    return diagnose(city)


@study.tool(annotations=WRITE)
def walking_local_accessibility(city: str, run_id: str, closures: list[dict[str, StrictInt]] | None = None) -> dict:
    """Create a new local run at the recipe settings. Omit closures for baseline or give [{u,v}] to remove both directions and all parallel edges."""
    return local_study.analyze(city, run_id, closures)


@study.tool(annotations=READ)
def walking_local_compare(city: str, baseline_id: str, scenario_id: str) -> dict:
    """Compare two local runs from this package. Distinguish finite threshold crossings from lost connections."""
    return local_study.compare(city, baseline_id, scenario_id)


@study.tool(annotations=READ)
def walking_local_read_artifact(city: str, run_id: str, name: str = "summary.json", offset: int = 0,
                                limit: int = 20000) -> dict:
    """Read summary.json, accessibility.csv, routes.geojson or report.md. Follow next_offset until null."""
    return local_study.artifact(city, run_id, name, offset, limit)
