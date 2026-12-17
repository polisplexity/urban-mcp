"""Run a native annual comparison, start stdio or exercise the protocol."""
import asyncio
import json
import sys


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        from . import server
        server.server.run(transport="stdio")
    elif sys.argv[1:] == ["test"]:
        from . import checks
        asyncio.run(checks.run())
    elif sys.argv[1:] == ["native"]:
        from . import analysis, engine
        print(json.dumps([analysis.compare(p) for p in engine.OPTIONS], indent=2))
    else:
        sys.exit("Choose native, serve or test")
