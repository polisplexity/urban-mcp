"""Exercise the real unified stdio endpoint in a new workspace per test group."""
import asyncio
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

import unified_mcp as gateway

ROOT = gateway.ROOT
SOURCE = gateway.DATA
CHECKS = ROOT / ".urban-mcp" / "gateway-checks"
FIXTURES = ROOT / "tests" / "unified-examples.json"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def provision(group, work):
    if group == "municipal":
        (work / group).mkdir()
        shutil.copyfile(SOURCE / group / "snapshot.zip", work / group / "snapshot.zip")
    elif group in {"walking", "vegetation", "sumo", "swmm"}:
        city = {"walking": "amsterdam", "vegetation": "helsinki",
                "sumo": "bologna", "swmm": "odense"}[group]
        folder = Path(group, "sources" if group == "swmm" else "inputs", city)
        shutil.copytree(SOURCE / folder, work / folder)
    elif group == "examples":
        (work / "local").mkdir()
        shutil.copyfile(SOURCE / "24REDMET.zip", work / "24REDMET.zip")


class Client:
    def __init__(self, process, work):
        self.process = process
        self.work = work
        self.records = []
        self.serial = 0

    async def rpc(self, method, **params):
        self.serial += 1
        packet = dict(jsonrpc="2.0", method=method, params=params)
        if not method.startswith("notifications/"):
            packet["id"] = self.serial
        self.process.stdin.write(gateway.encode(packet))
        await self.process.stdin.drain()
        if "id" not in packet:
            return
        raw = await asyncio.wait_for(self.process.stdout.readline(), 600)
        require(raw, "Unexpected gateway disconnect")
        reply = json.loads(raw)
        require(reply.get("id") == self.serial and "result" in reply, str(reply)[:400])
        return reply["result"]

    async def __call__(self, tool, **args):
        result = await self.rpc("tools/call", name=tool, arguments=args)
        require(result.get("content") and not result.get("isError"), f"{tool}: {str(result)[:420]}")
        raw = gateway.encode(result)
        (self.work / f"{self.serial:03}-{tool}.json").write_bytes(raw)
        value = result.get("structuredContent")
        if value is None:
            value = result["content"][0].get("text")
            if isinstance(value, str):
                try:
                    value = json.loads(value)
                except ValueError:
                    pass
        require(value is not None and value != "", f"Empty response from {tool}")
        if isinstance(value, dict):
            cancelled = (tool in {"simulation_task_cancel", "simulation_task_status"}
                         and value.get("state") == "CANCELLED" and value.get("task_id") == args["task_id"]
                         and value.get("error") == "Simulation task was cancelled")
            require((not value.get("error") or cancelled) and value.get("success") is not False,
                    f"{tool} reported an unexpected error")
        self.records.append({"name": tool, "sha256": hashlib.sha256(raw).hexdigest()})
        print(self.work.name, tool, flush=True)
        return value


async def sumo(call):
    city = "bologna"
    await call("get_sumo_info")
    await call("sumo_status")
    await call("harvest_sumo_data", city=city, mode="snapshot")
    await call("read_sumo_source", city=city, name="manifest.json")
    await call("prepare_sumo_case", city=city)
    network = await call("sumo_network_info", city=city)
    require(network["network_edges"] > 0, "Missing network")
    await call("control_simulation", action="connect", params={"city": city, "run_id": "probe"})
    await call("control_simulation", action="step", params={"step": 30})
    await call("query_simulation_state", target="simulation")
    await call("control_simulation", action="disconnect")
    await call("run_analysis", fcd_file="/data/results/bologna/probe/fcd.xml.gz")
    for scenario in ["baseline", "works30"]:
        result = await call("run_sumo_scenario", city=city, run_id="test-" + scenario, scenario=scenario)
        require(result["run_id"] == "test-" + scenario, "Wrong SUMO result")
    pair = dict(city=city, baseline_id="test-baseline", scenario_id="test-works30")
    await call("compare_sumo_runs", **pair)
    await call("sumo_departure_profile", **pair)
    await call("read_sumo_artifact", city=city, run_id="test-works30", name="comparison.md")
    await call("render_sumo_map", city=city, run_id="test-works30")


async def swmm(call):
    city = "odense"
    await call("swmm_status")
    await call("harvest_swmm_data", city=city, mode="snapshot")
    await call("prepare_swmm_case", city=city)
    info = await call("inspect_swmm_case", city=city)
    await call("read_swmm_source", city=city, name="manifest.json")
    node = info["inspection_ids"]["node"]
    path = city + "/inspection.inp"
    await call("model_inspect", input_path=path)
    await call("model_list_objects", input_path=path, object_type="node")
    batch = await call("simulation_run", input_path=path)
    await call("run_summary", run_id=batch["run_id"])
    await call("output_inspect", output_path=batch["artifacts"]["output"])
    baseline = await call("run_swmm_scenario", city=city, scenario="baseline")
    scenario = await call("run_swmm_scenario", city=city, scenario="capacity75")
    pair = dict(city=city, baseline_run_id=baseline["run_id"], scenario_run_id=scenario["run_id"])
    await call("compare_swmm_runs", **pair)
    await call("swmm_overflow_screen", **pair, threshold_m3=10)
    await call("read_swmm_artifact", run_id=scenario["run_id"], name="comparison.csv")
    output = baseline["original_result"]["artifacts"]["output"]
    series = await call("output_query_series", output_path=output, object_type="node",
                        object_id=node, attribute="depth", max_points=10)
    require(series["points"], "Empty series")
    date = info["quality"]["event"]["start_local"][:10]
    await call("output_query_snapshot", output_path=output, object_type="node", object_ids=[node],
               attributes=["depth"], target_time=date + "T01:00:00")
    sid = (await call("simulation_create", input_path=path))["session_id"]
    await call("simulation_start", session_id=sid)
    observe = {"nodes": [{"id": node, "fields": ["depth", "flooding"]}]}
    await call("simulation_observe", session_id=sid, observe=observe)
    await call("simulation_step", session_id=sid, advance_seconds=30, observe=observe)
    hot = await call("simulation_save_hotstart", session_id=sid)
    await call("read_swmm_resource", uri=f"pyswmm://sessions/{sid}/status")
    await call("simulation_stop", session_id=sid)
    await call("simulation_close", session_id=sid)
    restored = await call("simulation_create", input_path=path, hotstart_path=hot["artifacts"]["hotstart"])
    require(restored["hotstart_loaded"], "Hotstart was not loaded")
    await call("simulation_close", session_id=restored["session_id"])
    task = await call("simulation_run_start", input_path=city + "/baseline.inp")
    await call("simulation_task_status", task_id=task["task_id"])
    await call("simulation_task_cancel", task_id=task["task_id"])
    for _ in range(40):
        state = await call("simulation_task_status", task_id=task["task_id"])
        if state["state"] == "CANCELLED":
            break
        await asyncio.sleep(0.15)
    require(state["state"] == "CANCELLED", "Task was not cancelled")
    await call("run_cleanup")


async def discovery(call):
    """Cross-check the complete profile before executing a real local example."""
    from jsonschema import validate

    listed = (await call.rpc("tools/list"))["tools"]
    contracts = gateway.schema_index(listed)
    seen, modules = {}, {}
    offset = 0
    while offset is not None:
        page = await call("urban_catalog", query="", offset=offset)
        require(page["tool_count"] == page["match_count"] == len(contracts), "Wrong catalog size")
        modules.update(page["module_info"])
        previous = offset
        for row in page["operations"]:
            name = row["name"]
            require(name not in seen and row["schema_sha256"] == contracts[name], "Contract drift")
            module = page["module_info"][row["module"]]
            require(module["availability"] == "listed" and module.get("example"), "Missing entry point")
            seen[name] = row
        offset = page["next_offset"]
        require(offset is None or offset == len(seen) > previous, "Broken discovery cursor")
    require(set(seen) == set(contracts), "Incomplete discovery")
    require(seen["raster_info"]["module"] == "municipal"
            and seen["vegetation_raster_info"]["module"] == "vegetation"
            and seen["vegetation_raster_info"]["backend_name"] == "raster_info", "Wrong GDAL route")
    require(modules["registry"]["kind"] == "research", "Research promoted")
    require(seen["run_cleanup"]["effect"] == "may_delete", "Retention effect missing")
    schemas = {t["name"]: t["inputSchema"] for t in listed}
    for key, module in modules.items():
        example = module["example"]
        row = seen[example["name"]]
        require(row["module"] == key and row["effect"] == "read", "Unsafe or misplaced starting call")
        validate(example["arguments"], schemas[row["name"]])
    example = modules["bim"]["example"]
    result = await call(example["name"], **example["arguments"])
    require(len(result["slabs"]) == 15, "Incorrect BIM result")
    print("Verified", len(seen), "unique contracts,", len(modules), "example schemas, both GDAL namespaces",
          "and 15 slabs.", flush=True)


async def examples(call):
    index = await call("urban_catalog")
    expected = {"urban_catalog", *(name for module in index["modules"].values() for name in module["tools"])}
    require(index["tool_count"] == len(expected), "Wrong catalog size")
    for name, arguments in json.loads(FIXTURES.read_bytes()).items():
        result = await call(name, **arguments)
        require(isinstance(result, dict) and result, name)
        if name == "bim_plan_dxf":
            require(result["area_m2"] == 20 and "OUTLINE" in result["dxf"], "Invalid DXF result")
    await call("inspect_sumo_hello_route")
    await call("check_sumo_hello_inputs")
    await call("run_sumo_hello_trip")
    await call("catalog_search", query="traffic", limit=2)
    await call("adapter_list")
    await call("adapter_inspect", adapter_id="shapely")
    await call("recipe_read", adapter_id="shapely")
    args = dict(geometry={"type": "Polygon", "coordinates": [[[0, 0], [3, 0], [3, 4], [0, 4], [0, 0]]]},
                crs="LOCAL_METRIC")
    await call("geometry_validate", **args)
    require((await call("geometry_area", **args))["area_m2"] == 12, "Incorrect area")
    await call("geometry_buffer", **args, distance_m=2)
    city = "synthetic-grid"
    checks = await call("walking_local_preflight", city=city)
    require(checks["input_checks_passed"], "Invalid local example")
    await call("walking_local_accessibility", city=city, run_id="base")
    await call("walking_local_accessibility", city=city, run_id="cut", closures=[dict(u=2, v=3)])
    await call("walking_local_compare", city=city, baseline_id="base", scenario_id="cut")
    await call("walking_local_read_artifact", city=city, run_id="cut", name="report.md")


async def walking(call):
    import csv
    city = "amsterdam"
    await call("walking_status")
    await call("harvest_walking_data", city=city, mode="snapshot")
    await call("walking_graph_info", city=city)
    await call("walking_feature_catalog", city=city, amenity="school", core_only=True)
    base = await call("walking_accessibility", city=city, run_id="base")
    link = {k: base["suggested_closure"][k] for k in ("u", "v")}
    await call("walking_edge", city=city, **link)
    node = await call("walking_node", city=city, node_id=link["u"])
    point = dict(city=city, longitude=node["attributes"]["x"], latitude=node["attributes"]["y"])
    await call("walking_snap", **point)
    await call("walking_isochrone", **point)
    await call("walking_count_sites", city=city)
    await call("walking_passage_summary", station="demo-east", source_kind="synthetic",
               start_utc="2026-01-01T08:00Z", interval_minutes=15, counts_by_interval=[12, 0, 7, 4])
    ring = [[4.89, 52.37], [4.891, 52.37], [4.891, 52.371], [4.89, 52.371], [4.89, 52.37]]
    await call("block_shape_metrics", rings=[ring])
    await call("walking_block_shapes", city=city)
    scenario = await call("walking_accessibility", city=city, run_id="cut", closures=[link])
    require(scenario["removed_directed_edges"], "Closure had no edges")
    await call("walking_compare", city=city, baseline_id="base", scenario_id="cut")
    await call("walking_read_artifact", city=city, run_id="base", name="accessibility.csv")
    csv_file = call.work / "walking" / "results" / city / "base" / "accessibility.csv"
    with csv_file.open(encoding="utf-8") as stream:
        row = next(r for r in csv.DictReader(stream) if r["destination_id"])
    await call("walking_route", city=city, origin_id=row["origin_id"], destination_id=row["destination_id"])
    await call("walking_network_stats", city=city)
    await call("walking_export_graph", city=city, run_id="base")
    await call("walking_render_map", city=city, run_id="cut")


async def gdal(call, prefix, vector, polygons, raster):
    async def invoke(tool, **args):
        return await call(prefix + tool, **args)

    async def justify(tool, domain, prompt, choice, **args):
        reason = dict(intent="Inspect Helsinki district data on the published municipal grid.",
                      alternatives=[], confidence="high",
                      choice=dict(method=choice, rationale="Use native metric coordinates for distances, "
                                  "bounded windows for inspection and nearest sampling to preserve class IDs.",
                                  tradeoffs="Display reprojection is unsuitable for metric measurement."))
        await invoke("store_justification", tool_name=tool, domain=domain, prompt_name=prompt,
                     prompt_args=args, justification=reason)

    await invoke("vector_info", uri=vector)
    await invoke("vector_convert", uri=vector, output="/data/copy.gpkg", driver="GPKG")
    await justify("vector_reproject", "crs_datum", "justify_crs_selection", "EPSG:3067", dst_crs="EPSG:3067")
    await invoke("vector_reproject", uri=vector, output="/data/metric.gpkg", dst_crs="EPSG:3067")
    await invoke("vector_buffer", uri="/data/metric.gpkg", output="/data/buffer.gpkg", distance=100)
    await invoke("vector_simplify", uri=polygons, output="/data/simple.gpkg", tolerance=20)
    box = [24.90, 60.15, 24.98, 60.20]
    await invoke("vector_clip", uri=vector, output="/data/clip.geojson", bounds=box)
    query = dict(geometry=box, purpose="Inspect central Helsinki in a bounded WGS84 window")
    await justify("vector_query", "spatial_query", "justify_query_extent", "Bounding box", **query)
    await invoke("vector_query", uri=vector, output="/data/query.geojson", **query)
    meta = await invoke("raster_info", uri=raster)
    stats = await invoke("raster_stats", uri=raster, params={"include_histogram": True})
    require(stats["band_stats"][0]["valid_count"] > 0, "No valid pixels")
    await invoke("raster_convert", uri=raster, output="/data/copy.tif",
                 options=dict(driver="COG", compression="deflate", overviews=[2, 4], overview_resampling="nearest"))
    dx, _, x, _, dy, y = meta["transform"]
    x += dx * (meta["width"] // 2)
    y += dy * (meta["height"] // 2)
    window = dict(geometry=[x, y + 30 * dy, x + 30 * dx, y], purpose="Extract 30 by 30 native categorical pixels")
    await justify("raster_query", "spatial_query", "justify_query_extent", "Native grid window", **window)
    await invoke("raster_query", uri=raster, output="/data/tile.tif", **window)
    await justify("raster_reproject", "crs_datum", "justify_crs_selection", "Display only", dst_crs="EPSG:3857")
    await justify("raster_reproject", "resampling", "justify_resampling_method", "Nearest", method="nearest")
    await invoke("raster_reproject", uri=raster, output="/data/display.tif", dst_crs="EPSG:3857", resampling="nearest")
    folder = call.work / ("vegetation" if prefix else "municipal")
    for filename in ("copy.gpkg", "metric.gpkg", "buffer.gpkg", "simple.gpkg", "clip.geojson",
                     "query.geojson", "copy.tif", "tile.tif", "display.tif"):
        require((folder / filename).stat().st_size > 0, filename)


async def municipal(call):
    await call("municipal_status")
    await call("harvest_municipal_sources", mode="snapshot")
    await call("prepare_municipal_data")
    await call("discover_service_data", limit=2)
    catalog = await call("service_catalog", search="librar", limit=100)
    ids = [s["id"] for s in catalog["results"] if any(n.casefold() in {"public libraries", "yleiset kirjastot"}
                                                      for n in s["names"].values())]
    require(ids, "Missing library service")
    await call("inventory_by_district", service_ids=ids, run_id="libraries")
    await call("audit_district_assignments", service_ids=ids)
    await call("nearby_services", longitude=24.94, latitude=60.17, service_ids=ids)
    await call("read_case_artifact", run_id="libraries", name="district_inventory.csv")
    await gdal(call, "", "/data/results/libraries/selected_units.geojson",
               "/data/prepared/districts_metric.gpkg", "/data/prepared/district_ids.tif")


async def vegetation(call):
    city = "helsinki"
    await call("vegetation_status")
    await call("harvest_vegetation_data", city=city, mode="snapshot")
    await call("prepare_vegetation_data", city=city)
    await call("vegetation_class_catalog")
    await call("vegetation_patch_profile", city=city, zone_id="101")
    await call("query_district_window", city=city, crs="EPSG:3067", bounds=[383700, 6670600, 387700, 6673600])
    point = dict(city=city, longitude=24.9414, latitude=60.1719)
    await call("landcover_radius", **point, radius_m=500)
    await call("vegetation_map_at_point", **point, metric="vegetation")
    await call("export_vegetation_atlas", city=city, run_id="atlas", metric="vegetation")
    await call("analyze_vegetation", city=city, run_id="base")
    await call("analyze_vegetation", city=city, run_id="sensitivity", threshold=0.4)
    await call("vegetation_compare", city=city, baseline_id="base", scenario_id="sensitivity")
    await call("render_vegetation_map", city=city, run_id="base")
    await call("read_vegetation_artifact", city=city, run_id="base", name="summary.json")
    await gdal(call, "vegetation_", "/data/prepared/helsinki/zones.geojson",
               "/data/metric.gpkg", "/data/prepared/helsinki/landcover.tif")


async def exercise(group):
    CHECKS.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=group + "-", dir=CHECKS))
    provision(group, work)
    with (work / "stderr.log").open("wb") as log:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-B", __file__, "--serve", work.name, cwd=ROOT,
            stdin=-1, stdout=-1, stderr=log, limit=64 * 1024 * 1024)
        client = Client(proc, work)
        try:
            await client.rpc("initialize", protocolVersion=gateway.VERSION,
                             clientInfo={"name": "check", "version": "1"}, capabilities={})
            await client.rpc("notifications/initialized")
            tools = (await client.rpc("tools/list"))["tools"]
            await (discovery if group == "discovery" else GROUPS[group])(client)
            report = dict(group=group, tools=[t["name"] for t in tools], calls=client.records)
            (work / "check.json").write_bytes(gateway.encode(report))
            print("Passed", work.name, len(client.records), flush=True)
            return report
        finally:
            proc.stdin.close()
            await asyncio.wait_for(proc.wait(), 30)


def summarize(results):
    counts = Counter(row["name"] for result in results for row in result["calls"])
    names = set(results[0]["tools"])
    require(all(len(r["tools"]) == len(names) and set(r["tools"]) == names for r in results),
            "Catalog changed or returned duplicate names")
    require("urban_catalog" in names and set(counts) == names, f"Coverage mismatch: {names.symmetric_difference(counts)}")
    require({r["group"] for r in results} == set(GROUPS) and len(results) == len(GROUPS),
            "Supply one successful run per group")
    report = {"distinct_tools": len(counts), "successful_calls": sum(counts.values()),
              "groups": {r["group"]: dict(sorted(Counter(row["name"] for row in r["calls"]).items()))
                         for r in sorted(results, key=lambda item: item["group"])}}
    print(json.dumps(report, indent=2))


def verify(directory):
    folder = (CHECKS / directory).resolve(strict=True)
    require(folder.parent == CHECKS.resolve(), "Invalid test workspace")
    record = json.loads((folder / "check.json").read_bytes())
    for idx, row in enumerate(record["calls"], 4):
        path = folder / f"{idx:03}-{row['name']}.json"
        require(path.resolve().parent == folder, "Invalid result path")
        raw = path.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == row["sha256"], "Changed result file")
        result = json.loads(raw)
        require(result.get("content") and not result.get("isError"), "Unsuccessful result")
    return record


async def run(groups):
    async with asyncio.TaskGroup() as tasks:
        jobs = [tasks.create_task(exercise(g)) for g in groups]
    if set(groups) == set(GROUPS):
        summarize([job.result() for job in jobs])


GROUPS = {fn.__name__: fn for fn in (sumo, swmm, walking, municipal, vegetation, examples)}
if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        workspace = (CHECKS / sys.argv[2]).resolve(strict=True)
        require(workspace.parent == CHECKS.resolve(), "Invalid test workspace")
        gateway.DATA = workspace
        asyncio.run(gateway.serve())
    elif sys.argv[1:] == ["--discovery"]:
        asyncio.run(exercise("discovery"))
    elif sys.argv[1:2] == ["--verify"]:
        require(len(sys.argv) == 2 + len(GROUPS), "Supply all six successful workspace names")
        summarize([verify(folder) for folder in sys.argv[2:]])
    else:
        selected = sys.argv[1:] or GROUPS
        require(set(selected) <= set(GROUPS), "Invalid group")
        asyncio.run(run(selected))
