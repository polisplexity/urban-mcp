"""Exercise an installed launcher, local Docker and disposable walking projects over stdio."""
import argparse
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from check_launcher import answer, client_session, require

GRID = Path(__file__).resolve().parents[1] / "cases/two-city-walking/fixtures/synthetic-grid"
PREFIX = "project_walking_"
ARTIFACTS = ("summary.json", "accessibility.csv", "routes.geojson", "report.md")


def digest(path):
    with path.open("rb") as stream:
        return sha256(stream.read()).hexdigest()


async def exercise(cli, runtime, storage, municipal=None, schools=None, libraries=None):
    entry = dict(command=str(cli), args=["--runtime", str(runtime), "--projects-root", str(storage), "serve"])
    env = dict(os.environ, URBAN_MCP_MODULES="local")
    version = subprocess.check_output([cli, "version"], env=env, text=True).split()[1]
    async with client_session(entry, env, version, storage, timeout=540, line_limit=64 * 1024 * 1024) as (rpc, names):
        require(all(PREFIX + suffix in names for suffix in ("preflight", "accessibility", "compare", "read_artifact")),
                "Missing project walking tools")

        async def call(tool, reject=False, **args):
            result = await rpc("tools/call", name=tool, arguments=args)
            if reject:
                require(result.get("isError"), "Expected rejection of " + tool)
                return
            require(not result.get("isError"), f"Unexpected rejection of {tool}")
            return answer(result)

        async def setup(source):
            pid = (await call("create_project", name="Disposable walking check"))["project"]["project_id"]
            await call("select_project", project_id=pid)
            root = storage / pid / "inputs/walking"
            package = root / "package"
            root.mkdir()
            package.mkdir()
            for filename in ("recipe.json", "manifest.json", "case.lock.json", "network.graphml", "features.geojson"):
                item = source / filename
                require(item.is_file() and not item.is_symlink(), "Expected a reviewed, regular input file")
                shutil.copyfile(item, package / filename)
            lock = json.loads((package / "case.lock.json").read_bytes())
            recipe = json.loads((package / "recipe.json").read_bytes())
            expect = "synthetic" if source == GRID else "municipal_candidate"
            require(lock["kind"] == expect, "Check the package kind")
            cfg = recipe["cities"][lock["city"]]
            x, y = cfg["center_lon"], cfg["center_lat"]
            ring = [[x-.1, y-.1], [x+.1, y-.1], [x+.1, y+.1], [x-.1, y+.1], [x-.1, y-.1]]
            boundary = dict(name="Synthetic comparison envelope", municipal_code=cfg["geographic_id"],
                            source_id="Test only", crs="EPSG:4326", units="degree",
                            geometry=dict(type="Polygon", coordinates=[ring]))
            saved = (await call("set_study_area", project_id=pid, boundary=boundary))["study_area"]
            record = dict(schema_version=1, record_sha256=saved["record_sha256"],
                          lock_sha256=digest(package / "case.lock.json"), max_snap_m=recipe["max_snap_m"],
                          school_source="Synthetic schools" if source == GRID else schools,
                          library_source="Synthetic library" if source == GRID else libraries)
            (root / "binding.json").write_bytes(json.dumps(record).encode())
            return pid

        async def run(pid, run_id, links=None):
            args = dict(project_id=pid, run_id=run_id)
            if links:
                args["closures"] = links
            return await call(PREFIX + "accessibility", **args)

        async def pages(pid, run):
            folder = storage / pid / "outputs" / ("walking-" + run["binding"]["binding_sha256"])
            require(json.loads((folder / "binding.json").read_bytes()) == run["binding"], "Wrong saved binding")
            folder = folder / "runs" / run["city"] / run["run_id"]
            page_count = 0
            for name in ARTIFACTS:
                offset, parts = 0, []
                expected = digest(folder / name)
                while True:
                    view = await call(PREFIX + "read_artifact", project_id=pid, run_id=run["run_id"],
                                      name=name, offset=offset, limit=500 if run["kind"] == "synthetic" else 50000)
                    require(view["sha256"] == expected and view["binding"] == run["binding"],
                            "Page changed identity")
                    parts.append(view["text"])
                    page_count += 1
                    if view["next_offset"] is None:
                        break
                    require(view["next_offset"] == offset + len(view["text"]) > offset, "Page gap")
                    offset = view["next_offset"]
                data = "".join(parts)
                require(len(data) == view["characters"] and sha256(data.encode()).hexdigest() == expected,
                        "Page reconstruction mismatch")
            return page_count

        a = await setup(GRID)
        ready = await call("check_analysis_readiness", project_id=a, operation="walking")
        require(ready["operations"]["walking"]["ready"], "Synthetic preflight blocked")
        require(not list((storage / a / "outputs").iterdir()), "Preflight published outputs")
        base = await run(a, "base")
        require(base["within_threshold"] == 3 and base["quality"]["unknown_library_access"] == 1,
                "Synthetic baseline differs")
        cut = await run(a, "cut", [dict(u=2, v=3)])
        delta = await call(PREFIX + "compare", project_id=a, baseline_id="base", scenario_id="cut")
        require(delta["crossed_threshold_origin_ids"] == ["fixture/1", "fixture/2"]
                and not delta["newly_unreachable_origin_ids"], "Wrong threshold changes")
        isolate = await run(a, "isolate", [dict(u=1, v=2)])
        lost = await call(PREFIX + "compare", project_id=a, baseline_id="base", scenario_id="isolate")
        require(lost["newly_unreachable_origin_ids"] == ["fixture/1"]
                and not lost["crossed_threshold_origin_ids"], "Disconnection misclassified")
        total = sum([await pages(a, result) for result in (base, cut, isolate)])
        print("Synthetic runs and all pages verified", total, flush=True)

        b = await setup(GRID)
        await call(PREFIX + "read_artifact", reject=True, project_id=a, run_id="base")
        await call(PREFIX + "read_artifact", reject=True, project_id=b, run_id="base")
        second = await run(b, "base")
        require(second["binding"]["binding_sha256"] != base["binding"]["binding_sha256"], "Binding collision")
        await call(PREFIX + "read_artifact", reject=True, project_id=b, run_id="cut")
        await call("select_project", project_id=a)
        require((await call(PREFIX + "read_artifact", project_id=a, run_id="cut"))["binding"] == cut["binding"],
                "Reopen selected another workspace")
        graph = storage / a / "inputs/walking/package/network.graphml"
        graph.write_bytes(graph.read_bytes() + b" ")
        blocked = await call(PREFIX + "preflight", project_id=a)
        require(not blocked["input_checks_passed"] and not blocked["integrity_verified"],
                "Changed graph passed preflight")
        await call(PREFIX + "read_artifact", reject=True, project_id=a, run_id="base")
        print("Two projects isolated with identical packages and run IDs. Graph change rejected.", flush=True)

        if municipal:
            pid = await setup(municipal)
            report = await call(PREFIX + "preflight", project_id=pid)
            require(report["input_checks_passed"] and not report["product_qualified"], "Check municipal inputs")
            before = await run(pid, "base")
            link = before["suggested_closure"]
            require(link, "This comparison requires a used link")
            after = await run(pid, "cut", [dict(u=link["u"], v=link["v"])])
            comparison = await call(PREFIX + "compare", project_id=pid, baseline_id="base", scenario_id="cut")
            require(comparison["within_before"] == before["within_threshold"]
                    and comparison["within_after"] == after["within_threshold"]
                    and not comparison["scenario_routes_using_closed_link_origin_ids"], "Closure mismatch")
            complete = await pages(pid, before) + await pages(pid, after)
            print("Municipal candidate verified", dict(origins=before["origin_count"], within=before["within_threshold"],
                  after=after["within_threshold"], unknown=report["connectors"]["unknown_library_access"],
                  affected=comparison["affected_count"], lost=len(comparison["newly_unreachable_origin_ids"]),
                  routed=before["routed_count"], rejected=before["snap_rejected"], threshold=before["threshold_m"],
                  max_snap_m=report["study"]["max_snap_m"], pages=complete), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--municipal-package", type=Path)
    parser.add_argument("--school-source")
    parser.add_argument("--library-source")
    options = parser.parse_args()
    if options.municipal_package and not (options.school_source and options.library_source):
        parser.error("Declare school and library sources for the reviewed municipal package.")
    with tempfile.TemporaryDirectory(dir=options.work.resolve()) as folder:
        asyncio.run(exercise(options.launcher.resolve(), options.runtime.resolve(), Path(folder),
                             options.municipal_package, options.school_source, options.library_source))
