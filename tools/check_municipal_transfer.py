"""Replay a municipal project and a distinct transfer case via an installed stdio server."""
import argparse
import asyncio
from collections import Counter
import csv
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import shutil
import subprocess

if __package__:
    from .check_launcher import answer, client_session, require
else:
    from check_launcher import answer, client_session, require

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "docs/municipal-transfer"
GRID = ROOT / "cases/two-city-walking/fixtures/synthetic-grid"
PACKAGE = ("case.lock.json", "manifest.json", "recipe.json", "network.graphml", "features.geojson")
CLASSES = [
    dict(code=code, label=label, kind=kind, color=color)
    for code, label, kind, color in [
        (10, "Tree cover", "tree", "#006400"), (20, "Shrubland", "other_vegetation", "#ffbb22"),
        (30, "Grassland", "other_vegetation", "#ffff4c"), (40, "Cropland", "other", "#f096ff"),
        (50, "Built-up", "other", "#fa0000"), (60, "Bare or sparse", "other", "#b4b4b4"),
        (80, "Permanent water", "water", "#0064c8"),
    ]
]


def save(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def checked(path, expected):
    require(path.is_file() and not path.is_symlink() and digest(path) == expected, "Input drift: " + path.name)
    return path


def load_case(manifest, root):
    raw = manifest.read_bytes()
    spec = json.loads(raw)
    require(type(spec["schema_version"]) is int and spec["schema_version"] == 1 and spec["kind"] in ("municipal_candidate", "synthetic"),
            "Check manifest version and kind")
    synthetic = spec["kind"] == "synthetic"
    package = root if synthetic else root / "primary"
    lock = json.loads(checked(package / PACKAGE[0], spec["walking"]["sha256"]).read_bytes())
    recipe = json.loads(checked(package / "recipe.json", lock["recipe_sha256"]).read_bytes())
    meta = json.loads(checked(package / "manifest.json", lock["manifest_sha256"]).read_bytes())
    for name in ("features.geojson", "network.graphml"):
        checked(package / name, meta["files"][name]["sha256"])
    cfg = recipe["cities"][lock["city"]]
    require(lock["kind"] == spec["kind"] and cfg["geographic_id"] == spec["municipal_code"],
            "Walking package does not identify this study")
    if synthetic:
        for key, field in (("boundary", "ring"), ("cover", "grid")):
            data = spec[key][field]
            value = sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()
            require(value == spec[key]["sha256"], "Synthetic input drift")
            spec[key] = dict(spec["walking"], sha256=value, data=data)
        spec["schools"] = spec["libraries"] = spec["walking"]
    spec["graph_sha256"] = meta["files"]["network.graphml"]["sha256"]
    for layer in ("schools", "libraries", "boundary", "cover", "walking"):
        require(all(isinstance(spec[layer][k], str) and spec[layer][k].strip()
                    for k in ("source_id", "license", "vintage")), "Missing source information")
    return spec, package, recipe, cfg, raw


def distinct(first, second):
    require(first["municipal_code"] != second["municipal_code"]
            and first["walking"]["sha256"] != second["walking"]["sha256"]
            and first["graph_sha256"] != second["graph_sha256"]
            and first["boundary"]["sha256"] != second["boundary"]["sha256"],
            "Two separately identified areas required")


def points(rows, category):
    features = []
    for key, coordinates, access in rows:
        require(key is not None and str(key).strip(), "Missing point ID")
        geometry = dict(type="Point", coordinates=list(map(float, coordinates)))
        features.append(dict(type="Feature", geometry=geometry,
                             properties=dict(key=str(key), kind=category, access=access or "unknown")))
    require(features, "Missing " + category + " records")
    return dict(type="FeatureCollection", features=features)


def vectors(spec, package):
    if spec["kind"] == "synthetic":
        boundary = dict(type="Polygon", coordinates=[spec["boundary"]["data"]])
        rows = json.loads((package / "features.geojson").read_bytes())["features"]

        def pick(kind):
            return points(((f["properties"]["id"], f["geometry"]["coordinates"], None)
                           for f in rows if f["properties"]["amenity"] == kind), kind)

        return boundary, None, pick("school"), pick("library")

    def read(layer, name):
        return json.loads(checked(package.parent / "inputs" / name, spec[layer]["sha256"]).read_bytes())

    filename = spec["boundary"]["filename"]
    require(Path(filename).name == filename and filename.endswith(".geojson"), "Use a local GeoJSON filename")
    area, = read("boundary", filename)["features"]
    info = area["properties"]
    require(info["cvegeo"] == spec["municipal_code"], "Boundary code mismatch")
    education = read("schools", "denue.json")
    require(all(row["CVE_MUN"] == info["cvegeo"][-3:] for row in education), "Mixed DENUE municipalities")
    schools = points(((row["ID"], [row["LONGITUD"], row["LATITUD"]], None)
                      for row in education if row["CODIGO_ACT"] in ("611121", "611122")), "school")
    libraries = points(((f["properties"]["id"], f["geometry"]["coordinates"], f["properties"].get("access"))
                        for f in read("libraries", "libraries.geojson")["features"]), "library")
    from pyproj import Transformer
    from shapely.geometry import mapping, shape
    from shapely.ops import transform

    geometry = area["geometry"]
    crs = geometry["crs"]["properties"]["name"]
    require(crs in ("EPSG:6365", "EPSG:4326"), "Check geographic boundary CRS")
    project = Transformer.from_crs(crs, 4326, always_xy=True, allow_ballpark=False)
    return mapping(transform(project.transform, shape(geometry))), info.get("pob_total"), schools, libraries


def check_features(schools, libraries, package):
    index = {}
    for layer in (schools, libraries):
        for point in layer["features"]:
            props = point["properties"]
            key = props["kind"], props["key"]
            require(key not in index, "Duplicate registration ID")
            index[key] = point["geometry"]["coordinates"]
    for point in json.loads((package / "features.geojson").read_bytes())["features"]:
        props = point["properties"]
        key = props["amenity"], str(props["id"])
        require(key in index and point["geometry"]["type"] == "Point"
                and index.pop(key) == point["geometry"]["coordinates"], "Unmatched walking point")


def locations(layer):
    counts = Counter(tuple(f["geometry"]["coordinates"]) for f in layer["features"])
    return dict(records=sum(counts.values()), locations=len(counts),
                shared_locations=sum(v > 1 for v in counts.values()))


def tiles(spec, package, staging, cfg):
    import numpy as np
    import rasterio as rio
    from rasterio.transform import from_origin
    from rasterio.windows import Window

    if spec["kind"] == "synthetic":
        path = staging / "fixture.tif"
        with rio.open(path, "w", driver="GTiff", count=1, width=3, height=3, dtype="uint8", nodata=0,
                      crs=cfg["analysis_crs"], transform=from_origin(499850, 1250, 100, 100)) as out:
            out.write(np.array(spec["cover"]["data"], dtype="uint8"), 1)
    else:
        path = checked(package.parent / "inputs/landcover.tif", spec["cover"]["sha256"])
    with rio.open(path) as src:
        require(src.count == 1 and src.nodata == 0 and src.dtypes == ("uint8",)
                and len(src.files) == 1 and src.scales == (1,) and src.offsets == (0,), "Check cover grid")
        for y in range(0, src.height, 2048):
            for x in range(0, src.width, 2048):
                window = Window(x, y, min(2048, src.width - x), min(2048, src.height - y))
                data = src.read(1, window=window, masked=True).filled(0)
                if not data.any():
                    continue
                target = staging / f"tile{x}_{y}.tif"
                with rio.open(target, "w", driver="GTiff", count=1, width=window.width, height=window.height,
                              crs=src.crs, transform=src.window_transform(window), dtype="uint8", nodata=0) as out:
                    out.write(data, 1)
                yield target


async def walk(call, project, saved, spec, package, recipe):
    root = project / "inputs/walking"
    dest = root / "package"
    dest.mkdir(parents=True)
    for filename in PACKAGE:
        shutil.copyfile(package / filename, dest / filename)
    save(root / "binding.json", dict(schema_version=1, record_sha256=saved["record_sha256"],
         lock_sha256=spec["walking"]["sha256"], max_snap_m=recipe["max_snap_m"],
         school_source=spec["schools"]["source_id"], library_source=spec["libraries"]["source_id"]))
    check = await call("project_walking_preflight")
    require(check["input_checks_passed"] and not check["product_qualified"], "Walking preflight failed")
    base = await call("project_walking_accessibility", run_id="base")
    link = base["suggested_closure"]
    require(link, "Need a used link for the closure test")
    cut = await call("project_walking_accessibility", run_id="cut", closures=[dict(u=link["u"], v=link["v"])])
    diff = await call("project_walking_compare", baseline_id="base", scenario_id="cut")
    require(not diff["scenario_routes_using_closed_link_origin_ids"] and diff["within_after"] == cut["within_threshold"]
            and diff["within_before"] == base["within_threshold"], "Closure check failed")
    runs = project / "outputs" / ("walking-" + base["binding"]["binding_sha256"]) / "runs" / base["city"]
    return dict(core_m=recipe["core_radius_m"], buffer_m=recipe["network_buffer_m"],
                snap_m=recipe["max_snap_m"], threshold_m=base["threshold_m"],
                origins=base["origin_count"], routed=base["routed_count"], within=base["within_threshold"],
                unreachable=base["unreachable"], rejected=base["snap_rejected"],
                unknown_library_access=check["connectors"]["unknown_library_access"],
                within_after=cut["within_threshold"], changed=diff["affected_count"],
                lost=len(diff["newly_unreachable_origin_ids"]),
                csv_sha256={run: digest(runs / run / "accessibility.csv") for run in ("base", "cut")})


def check_results(spec, report):
    municipal = report["municipal"]
    counts = municipal["service_inventory"]["counts"]
    nearest = municipal["nearest_service"]["summary"]
    require(counts["district_id"] == spec["municipal_code"], "Wrong service district")
    if "expected" in spec:
        actual = dict(schools=municipal["schools"], libraries=municipal["libraries"],
                      walking=report["central_walking"], unknown_access=counts["unknown_access"],
                      matched=nearest["origin_status"]["matched"],
                      cover={str(k): v for k, v in municipal["cover"]["pixels"].items()})
        require(actual == spec["expected"], "Reference counts or walking results changed")


async def run_area(rpc, storage, case, export):
    spec, package, recipe, cfg, raw = case
    geometry, population, schools, libraries = vectors(spec, package)
    check_features(schools, libraries, package)
    created = answer(await rpc("tools/call", name="create_project", arguments=dict(name=spec["name"])))
    pid = created["project"]["project_id"]
    project = storage / pid
    stage = project / "inputs/staging"
    stage.mkdir(exist_ok=True)
    export.mkdir()

    async def call(tool, **kwargs):
        reply = await rpc("tools/call", name=tool, arguments=dict(project_id=pid, **kwargs))
        require(not reply.get("isError"), "Rejected " + tool)
        return answer(reply)

    def source(layer):
        return {key: spec[layer][key] for key in ("license", "source_id")}

    await call("select_project")
    code = spec["municipal_code"]
    area = dict(name=spec["name"], municipal_code=code, crs="EPSG:4326", units="degree",
                geometry=geometry, **source("boundary"))
    save(project / "inputs/boundaries.json", [area])
    saved = (await call("set_study_area", municipal_code=code))["study_area"]
    zone = dict(type="Feature", geometry=geometry, properties=dict(code=code, population=population))
    zones = dict(type="FeatureCollection", features=[zone])
    for key, layer in (("boundary", zones), ("schools", schools), ("libraries", libraries)):
        filename = key + ".geojson"
        save(stage / filename, layer)
        await call("import_dataset", dataset_id=key, filename=filename, **source(key))
    common = dict(dataset_id="libraries", category_field="kind", category="library",
                  service_id_field="key", access_field="access", export_csv=True)
    receipts = {}
    for tool, params in [
        ("service_inventory", dict(districts_id="boundary", district_id_field="code",
                                   **({"population_field": "population"} if population is not None else {}))),
        ("nearest_service", dict(origins_id="schools", origin_id_field="key", distance_crs=cfg["analysis_crs"],
                                 access_policy="all_registered")),
    ]:
        result = await call(tool, **common, **params)
        bundle = result["report"]["export"]
        csv_file = export / (tool + ".csv")
        shutil.copyfile(project / bundle["directory"] / "results.csv", csv_file)
        checked(csv_file, bundle["sha256"]["results.csv"])
        with csv_file.open(encoding="utf8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        require(len(rows) == (1 if tool == "service_inventory" else len(schools["features"])),
                "Incomplete portable results")
        receipts[tool] = dict(sha256=digest(csv_file), rows=len(rows), summary=result["report"]["summary"])
        if tool == "service_inventory":
            receipts[tool]["counts"] = result["rows"][0]
        print(code, tool, len(rows), flush=True)
    central = await walk(call, project, saved, spec, package, recipe)
    print(code, "central", central, flush=True)
    counts, missing, ntiles = Counter(), 0, 0
    for tile in tiles(spec, package, stage, cfg):
        await call("import_raster", dataset_id=tile.stem, filename=tile.name, **source("cover"),
                   bands=[dict(role="cover", semantics="categorical")])
        total = (await call("land_cover", dataset_id=tile.stem, band=1, classes=CLASSES,
                            vintage=spec["cover"]["vintage"]))["total"]
        counts.update({entry["code"]: entry["pixels"] for entry in total["classes"]})
        missing += total["missing_pixels"]
        ntiles += 1
    require(sum(counts.values()), "No valid cover cells")
    dates = {spec[layer]["vintage"] for layer in ("schools", "libraries", "cover", "boundary", "walking")}
    if population is not None:
        dates.add(spec["population_vintage"])
    report = dict(schema_version=1, municipal_code=code, kind=spec["kind"], study_sha256=saved["record_sha256"],
                  mixed_dates=len(dates) > 1, vintages=sorted(dates), central_walking=central,
                  municipal=dict(schools=locations(schools), libraries=locations(libraries), **receipts,
                                 cover=dict(tiles=ntiles, pixels=counts, missing=missing)),
                  independent_review=False, product_qualified=False)
    check_results(spec, report)
    (export / "inputs.json").write_bytes(raw)
    save(export / "report.json", report)
    print(code, "cover", counts, flush=True)


async def exercise(cli, runtime, output, inputs):
    first, second = [load_case(*item) for item in inputs]
    distinct(first[0], second[0])
    output.mkdir(parents=True)
    storage = output / "projects"
    portable = output / "portable"
    storage.mkdir()
    portable.mkdir()
    env = dict(os.environ, URBAN_MCP_MODULES="local")
    version = subprocess.check_output([cli, "version"], text=True, env=env).split()[1]
    entry = dict(command=str(cli), args=["--runtime", str(runtime), "--projects-root", str(storage), "serve"])
    async with client_session(entry, env, version, output, timeout=540, line_limit=64 * 1024 * 1024) as (rpc, _):
        for label, case in (("first", first), ("second", second)):
            target = portable / label
            await run_area(rpc, storage, case, target)
    save(portable / "receipt.json", dict(schema_version=1, launcher=version, independent_review=False,
         sha256={path.relative_to(portable).as_posix(): digest(path) for path in sorted(portable.glob("*/*"))}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--first", type=Path, nargs=2, default=(EXAMPLES / "island.json", EXAMPLES / "island"),
                        metavar=("MANIFEST", "ROOT"))
    parser.add_argument("--second", type=Path, nargs=2, default=(EXAMPLES / "fixture.json", GRID),
                        metavar=("MANIFEST", "ROOT"))
    args = parser.parse_args()
    asyncio.run(exercise(args.launcher.resolve(), args.runtime.resolve(), args.output.resolve(),
                         [args.first, args.second]))
