"""Read-only consultation analytics on published or supplied aggregate counts."""
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictInt, StrictStr

from . import channels

server = FastMCP("Urban MCP consultation channels", instructions=(
    "Report comparable responses and excluded records with online shares. "
    "A response count cannot establish population turnout, consent or preferences. "
    "Use approved aggregate totals only. Do not request individual records."))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


@server.tool(annotations=READ)
async def consultation_channels(first_year: StrictInt = 2004, last_year: StrictInt = 2013) -> dict[str, Any]:
    """Summarize Madrid survey channels for an inclusive period in 2004–2013.

    Compare response-weighted and equal-consultation online shares. Show all records
    including missing channels and the publisher's Centro mobile exception.
    """
    return channels.channels(first_year, last_year)


@server.tool(annotations=READ)
async def compare_consultations(left: StrictStr, right: StrictStr) -> dict[str, Any]:
    """Compare two distinct Madrid consultation months, e.g. 2013-09 and 2013-10.

    Use YYYY-MM labels from consultation_channels. Return right minus left in
    percentage points only when both records report online and in-person counts.
    """
    return channels.compare(left, right)


@server.tool(annotations=READ)
async def audit_consultation(responses: StrictInt, online: StrictInt, in_person: StrictInt,
                             other: StrictInt, invited: StrictInt | None = None,
                             unique_respondents: StrictInt | None = None) -> dict[str, Any]:
    """Check authorized aggregate survey counts and bound the influence of unknown channels.

    Use disjoint counts, 0 to one billion, with residual responses of unknown mode.
    Only supply invited and unique_respondents for one closed, deduplicated invitation
    group covering all responses. Omit both for open consultations. No personal data.
    """
    return channels.audit(responses, online, in_person, other, invited, unique_respondents)
