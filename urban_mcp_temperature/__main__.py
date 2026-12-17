"""Run the pinned case or its explicit test client."""
import asyncio
import sys

from . import source


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        from . import server
        server.table = source.load()
        server.server.run(transport="stdio")
    elif sys.argv[1:] in (["test"], ["test-synthetic"]):
        from . import checks
        asyncio.run(checks.run(sys.argv[1] == "test-synthetic"))
    else:
        sys.exit("Choose serve, test or test-synthetic")
