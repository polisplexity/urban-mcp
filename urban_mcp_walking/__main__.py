"""Container commands; the MCP transport remains agent independent."""
import argparse
import json
import sys


STUDY_COMMANDS = ("analyze-local", "compare-local", "read-local", "serve-study")


def study_command(command, argv):
    """Keep all write-capable local commands separate from the reference and read-only interfaces."""
    parser = argparse.ArgumentParser(prog=f"{sys.argv[0]} {command}", allow_abbrev=False)
    if command == "serve-study":
        parser.parse_args(argv)
        from .local_server import study
        study.run(transport="stdio", show_banner=False)
        return
    parser.add_argument("--city", required=True, help="Exact key of the mounted local study")
    if command == "compare-local":
        parser.add_argument("--baseline-id", required=True)
        parser.add_argument("--scenario-id", required=True)
    else:
        parser.add_argument("--run-id", required=True)
        if command == "analyze-local":
            parser.add_argument("--close", type=int, nargs=2, action="append", metavar=("U", "V"),
                                help="Remove all edges in both directions for this pair. Repeat for up to ten pairs.")
        else:
            parser.add_argument("--name", default="summary.json")
            parser.add_argument("--offset", type=int, default=0)
            parser.add_argument("--limit", type=int, default=20000)
    args = parser.parse_args(argv)
    from . import local_study
    try:
        if command == "analyze-local":
            result = local_study.analyze(args.city, args.run_id, [{"u": u, "v": v} for u, v in args.close or []])
        elif command == "compare-local":
            result = local_study.compare(args.city, args.baseline_id, args.scenario_id)
        else:
            result = local_study.artifact(args.city, args.run_id, args.name, args.offset, args.limit)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


def main():
    if len(sys.argv) > 1 and sys.argv[1] in STUDY_COMMANDS:
        return study_command(sys.argv[1], sys.argv[2:])
    parser = argparse.ArgumentParser(epilog="Offline study commands (use COMMAND --help): " + ", ".join(STUDY_COMMANDS))
    parser.add_argument("command", choices=["status", "harvest", "analyze", "test", "serve",
                                            "verify-local", "preflight-local", "serve-local"])
    parser.add_argument("--city", help="Historical city or explicit key for a local input check")
    parser.add_argument("--mode", choices=["live", "snapshot"], default="snapshot")
    parser.add_argument("--resume", action="store_true", help="Resume an inspected failed live harvest using its cache and append-only HTTP receipts")
    parser.add_argument("--feature-query", choices=["bbox", "polygon"], default="bbox")
    parser.add_argument("--feature-endpoint", choices=["primary", "private-coffee"], default="primary")
    args = parser.parse_args()
    from . import data
    if args.command in ("preflight-local", "serve-local"):
        if args.mode != "snapshot" or args.resume:
            parser.error("Local checks only read prepared files offline")
        if args.command == "serve-local":
            if args.city is not None:
                parser.error("Supply the local city key in the tool call")
            from .local_server import mcp
            mcp.run(transport="stdio", show_banner=False)
            return
        if args.city is None:
            parser.error("preflight-local requires --city")
        from .preflight import diagnose
        result = diagnose(args.city)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        if not result["input_checks_passed"]:
            raise SystemExit(1)
        return
    if args.command == "verify-local":
        if args.city is None or args.mode != "snapshot" or args.resume:
            parser.error("verify-local requires --city and permits only offline verification")
        from . import local_case
        try:
            result = local_case.verify(args.city)
        except (ValueError, OSError) as error:
            parser.error(str(error))
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return
    if args.city is None:
        args.city = "helsinki"
    if args.city not in data.recipe()["cities"]:
        parser.error("city must be helsinki or amsterdam for historical commands")
    if args.command == "status":
        result = data.status()
    elif args.command == "harvest":
        result = data.harvest(args.city, args.mode, args.resume, args.feature_query, args.feature_endpoint)
    elif args.command == "analyze":
        from .engine import analyze
        result = analyze(args.city, "native")
    elif args.command == "test":
        import asyncio
        from .checks import run
        result = asyncio.run(run(args.city))
    else:
        from .server import mcp
        mcp.run(transport="stdio", show_banner=False)
        return
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
