"""Launch the server or exercise its public protocol."""
import asyncio
import sys


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        from . import server
        server.overlay.inventory()
        server.overlay.grid()
        server.server.run(transport="stdio")
    elif sys.argv[1:] == ["test"]:
        from . import checks
        asyncio.run(checks.run())
    else:
        sys.exit("Choose serve or test")
