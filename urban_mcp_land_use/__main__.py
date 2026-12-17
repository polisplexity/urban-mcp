import argparse
import asyncio

from . import stock


def main():
    parser = argparse.ArgumentParser(description="Offline England land-use comparison")
    parser.add_argument("command", choices=["serve", "test"])
    args = parser.parse_args()
    stock.database()
    if args.command == "serve":
        from .server import server
        server.run(transport="stdio")
    else:
        from .checks import run
        asyncio.run(run())


if __name__ == "__main__":
    main()
