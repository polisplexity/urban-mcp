"""Run the native check, the stdio server or its protocol suite."""
import asyncio
import json
import sys


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        from . import server
        server.model.profile(date_cet="2026-12-07")
        server.server.run(transport="stdio")
    elif sys.argv[1:] == ["native"]:
        from . import model
        print(json.dumps(model.compare(date_cet="2026-12-07"), indent=2))
    elif sys.argv[1:] == ["test"]:
        from . import checks
        asyncio.run(checks.run())
    else:
        sys.exit("Choose native, serve or test")
