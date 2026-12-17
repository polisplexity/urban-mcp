"""Exercise every exposed tool over a real stdio MCP subprocess, with native checks."""
from __future__ import annotations

import asyncio
from collections import Counter
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
from urllib.parse import quote

import geopandas as gpd
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import numpy as np
from pydantic import AnyUrl
import rasterio
from rasterio.windows import Window, bounds as window_bounds
import shapely

from urban_mcp_case import analysis, district_audit, sources


def payload(result):
    data = getattr(result, "structuredContent", None)
    if data is None:
        data = json.loads(next(c.text for c in result.content if hasattr(c, "text")))
    if isinstance(data, dict) and set(data) == {"result"}:
        data = data["result"]
    return data


def reference_memberships(points):
    """Compare all source pairs with GEOS, without the spatial index or CSV rounding."""
    folder, receipt = sources.active_folder()
    districts = sorted(sources.rows_for(folder, receipt, "districts"), key=lambda d: str(d["origin_id"]))
    ids = np.array([str(d["origin_id"]) for d in districts])
    wanted = {p["unit_id"] for p in points}
    units = [u for u in sources.rows_for(folder, receipt, "units") if u["id"] in wanted]
    xy = shapely.points([u["location"]["coordinates"] for u in units])
    areas = shapely.from_geojson([json.dumps(d["boundary"]) for d in districts])
    within = shapely.within(xy[:, None], areas)
    covered = shapely.covered_by(xy[:, None], areas)
    edges = covered & ~within
    projected_xy = gpd.GeoSeries(xy, crs=4326).to_crs(3067).to_numpy()
    projected_areas = gpd.GeoSeries(areas, crs=4326).to_crs(3067).to_numpy()
    projected = shapely.within(projected_xy[:, None], projected_areas)
    reference = {u["id"]: (ids[inside].tolist(), ids[edge].tolist())
                 for u, inside, edge in zip(units, within, edges, strict=True)}
    return reference, {
        "snapshot": receipt["snapshot"], "source_manifest_sha256": sources.digest(folder / "harvest.json"),
        "method": "GEOS within and covered_by on original EPSG:4326 coordinates",
        "geos": shapely.geos_version_string, "shapely": shapely.__version__, "geopandas": gpd.__version__,
        "pairs": int(within.size), "interior_pairs": int(within.sum()), "boundary_pairs": int(edges.sum()),
        "outside_points": int((~covered.any(axis=1)).sum()),
        "changed_interior_pairs_after_epsg3067": int((projected != within).sum()),
        "district_order": ids.tolist(), "selections": {},
    }


def reference_digest(selected, reference):
    trace = hashlib.sha256()
    for key, stored in sorted(selected.items()):
        row = [key, stored, *reference[key]]
        trace.update((json.dumps(row, separators=(",", ":")) + "\n").encode())
    return trace.hexdigest()


async def check_nearby(invoke, record, justify, out, work, metric):
    """Compare the MCP responses to source points and an upstream extent query."""
    folder, receipt = sources.active_folder()
    registry = sources.rows_for(folder, receipt, "units")
    center = {"longitude": 24.94, "latitude": 60.17, "service_ids": [813], "radius_m": 1200}
    examples = {
        "libraries": center,
        "health": {**center, "service_ids": [703]},
        "union": {**center, "service_ids": [813, 703, 813], "limit": 2},
        "empty": {**center, "radius_m": 1},
        "defaults": {"longitude": 24.938158, "latitude": 60.17397, "service_ids": [813]},
        "unassigned": {"longitude": 24.84754, "latitude": 60.221367,
                       "service_ids": [459, 494], "radius_m": 1},
    }
    responses = {}
    for key, args in examples.items():
        result = await invoke("nearby_services", args)
        if result is None:
            raise RuntimeError("Nearby query failed: " + key)
        responses[key] = result
        ids = set(args["service_ids"])
        selected = [u for u in registry if ids.intersection(u.get("services", []))]
        coords = {u["id"]: u["location"]["coordinates"] for u in selected if u.get("location")}
        origin = shapely.Point(args["longitude"], args["latitude"])
        ref = gpd.GeoSeries([origin] + [shapely.Point(*v) for v in coords.values()], crs=4326).to_crs(3067)
        distances = ref.iloc[1:].distance(ref.iloc[0])
        hits = sorted((d, uid) for uid, d in zip(coords, distances, strict=True)
                      if d <= args.get("radius_m", 1000))
        limit = args.get("limit", 10)
        record("nearby / native point distances and coverage / " + key, (
            result["selected_registry_units"] == len(selected)
            and result["selected_point_units"] == len(coords)
            and result["excluded_without_point"] == len(selected) - len(coords)
            and result["within_radius"] == len(hits) and result["truncated"] == (len(hits) > limit)
            and [(r["distance_m"], r["unit_id"], [r["longitude"], r["latitude"]]) for r in result["results"]]
            == [(round(d, 3), uid, coords[uid]) for d, uid in hits[:limit]]
        ))
    edge = responses["unassigned"]
    record("nearby / unassigned point with two matching IDs counted once", (
        edge["excluded_without_point"] == 1 and edge["within_radius"] == 1
        and edge["results"][0]["matched_service_ids"] == [459, 494]
        and edge["results"][0]["district_id"] is None
    ))
    for bad, message in [
        ({"longitude": 60.17, "latitude": 24.94}, "outside Helsinki"),
        ({"service_ids": []}, "positive integer"), ({"service_ids": [999999]}, "Unknown service"),
        ({"radius_m": 0}, "radius_m"), ({"limit": 21}, "limit"),
        ({"service_ids": [True]}, "not of type 'integer'"),
        ({"radius_m": 1.5}, "not of type 'integer'"),
        ({"longitude": "24.94"}, "not of type 'number'"),
    ]:
        await invoke("nearby_services", {**center, **bad}, expected_error=True, expected_message=message)

    point = gpd.GeoSeries([shapely.Point(center["longitude"], center["latitude"])], crs=4326).to_crs(3067)[0]
    x, y, radius = point.x, point.y, center["radius_m"]
    square = work / "library_square.gpkg"
    args = {"geometry": [x-radius, y-radius, x+radius, y+radius],
            "purpose": "Compare a square extent with a straight-line radius on registered libraries"}
    await justify("vector_query", "spatial_query", "justify_query_extent", args, "Bounding box",
                  "The library layer and extent are in EPSG:3067. The square includes corners outside the disk.")
    await invoke("vector_query", {"uri": str(metric), "output": str(square), **args})
    square_ids = sorted(gpd.read_file(square).unit_id.tolist())
    circle_ids = {row["unit_id"] for row in responses["libraries"]["results"]}
    record("upstream extent returns an extra library beyond the radius",
           square_ids == [8154, 45317, 51342] and circle_ids == {8154, 51342})
    sources.write_json(out / "nearby.json", {"queries": examples, "responses": responses,
                                             "vector_query_square_unit_ids": square_ids})


async def check_discovery(invoke, record, root, out):
    """Compare every page with a separate direct-membership and GeoPackage calculation."""
    archive = root / "snapshot.zip"
    with tempfile.TemporaryDirectory(dir=root) as temp:
        held = Path(temp) / archive.name
        archive.rename(held)
        try:
            await invoke("discover_service_data", expected_error=True, expected_message="snapshot.zip")
        finally:
            held.rename(archive)
    source, receipt = sources.active_folder()
    services = sorted(sources.rows_for(source, receipt, "services"), key=lambda s: s["id"])
    units = sources.rows_for(source, receipt, "units")
    layers = gpd.read_file(root / "prepared/units_metric.gpkg")
    assignments = dict(zip(layers.unit_id, layers.district_id, strict=True))
    reference = []
    for s in services:
        keys = {u["id"] for u in units if s["id"] in u.get("services", [])}
        assigned = [assignments[i] for i in keys if assignments.get(i)]
        published = s["unit_count"]["municipality"].get("helsinki")
        reference.append({
            "service_id": s["id"], "names": s["name"], "catalogue_count": published,
            "registry_units": len(keys), "point_units": len(keys & assignments.keys()),
            "assigned_units": len(assigned), "districts_with_points": len(set(assigned)),
            "count_disagreement": None if published is None else published != len(keys),
        })

    rows = []
    lock = json.loads((sources.CASE / "snapshot.lock.json").read_bytes())
    for offset in range(0, len(services), 100):
        page = await invoke("discover_service_data", {"offset": offset, "limit": 100})
        if not page:
            raise RuntimeError("Missing service discovery page")
        if offset == 0:
            provenance = page["source"]
        rows.extend(page["results"])
        record("discovery / page and archive / " + str(offset), (
            page["offset"] == offset and page["total_matches"] == len(services)
            and page["next_offset"] == (offset + 100 if offset + 100 < len(services) else None)
            and page["source"] == provenance and provenance["archive"] == lock
            and page["results"] == reference[offset:offset+100]
        ))
    record("discovery / all categories in order", rows == reference and len(rows) == 1113)
    libraries = [r for r in reference if r["service_id"] == 813]
    for term in ("public LIBRAR", " yleiset kirjastot ", "allmänna bibliotek", "813", "999999"):
        found = await invoke("discover_service_data", {"search": term})
        record("discovery / exact or multilingual search / " + term,
               found["results"] == ([] if term == "999999" else libraries)
               and found["next_offset"] is None)
    for bad, message in [({"limit": 101}, "limit"), ({"offset": -1}, "offset"),
                         ({"limit": True}, "not of type 'integer'"), ({"search": "x"*101}, "search")]:
        await invoke("discover_service_data", bad, expected_error=True, expected_message=message)

    query = "pre-primary education in Finnish"
    catalogue = await invoke("service_catalog", {"search": query})
    category = next(s for s in catalogue["results"] if s["names"]["en"] == query)
    screening = await invoke("discover_service_data", {"search": str(category["id"])})
    example = screening["results"][0]
    inventory = await invoke("inventory_by_district", {"service_ids": [category["id"]],
                                                      "run_id": "protocol-discovery-861"})
    record("discovery / follow category 861 into district inventory", (
        example["service_id"] == category["id"] == 861 and example["catalogue_count"] == 465
        and example["count_disagreement"] is True
        and example["registry_units"] == example["point_units"] == inventory["selected_point_units"] == 260
        and example["assigned_units"] == inventory["assigned_point_units"] == 260
        and example["districts_with_points"] == 34 and inventory["districts_with_zero_registered_units"] == []
    ))
    summary = {
        "source": provenance, "categories": len(rows),
        "inventory_861": {key: inventory[key] for key in (
            "selected_service_ids", "selected_point_units", "assigned_point_units", "districts_with_zero_registered_units")},
        "with_registry_units": sum(r["registry_units"] > 0 for r in rows),
        "with_points": sum(r["point_units"] > 0 for r in rows),
        "with_districts": sum(r["assigned_units"] > 0 for r in rows),
        "missing_catalogue_counts": sum(r["catalogue_count"] is None for r in rows),
        "different_counts": [r["service_id"] for r in rows if r["count_disagreement"]],
        "examples": [r for r in rows if r["service_id"] in (494, 703, 813, 861, 878, 962)],
        "rows_sha256": hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
    }
    sources.write_json(out / "service-discovery.json", summary)
    sources.write_json(out / "service-coverage.json", rows)


async def run():
    root = sources.data_root()
    out = root / "evidence"
    out.mkdir(parents=True, exist_ok=True)
    work = root / "results/protocol"
    work.mkdir(parents=True, exist_ok=True)
    evidence = {"transport": "stdio subprocess", "checks": [], "tools_exercised": [], "failures": [], "limits": sources.recipe()["limits"]}
    def record(name, passed, detail=None):
        evidence["checks"].append({"name": name, "passed": bool(passed), "detail": detail})
        if not passed:
            evidence["failures"].append(name)
        print(json.dumps({"check": name, "passed": bool(passed)}, ensure_ascii=False), flush=True)

    params = StdioServerParameters(command=sys.executable, args=["-m", "urban_mcp_case", "serve"], env=dict(os.environ))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as client:
            initial = await client.initialize()
            evidence["protocol_version"] = initial.protocolVersion
            tools = (await client.list_tools()).tools
            sources.write_json(out / "mcp-tools.json", [t.model_dump(mode="json") for t in tools])
            diagnostic = next(t for t in tools if t.name == "audit_district_assignments")
            record("district audit is advertised as read only", diagnostic.annotations.readOnlyHint is True)
            nearby = next(t for t in tools if t.name == "nearby_services")
            record("nearby search is advertised as read only", nearby.annotations.readOnlyHint is True)
            discovery = next(t for t in tools if t.name == "discover_service_data")
            record("service discovery is read only", discovery.annotations.readOnlyHint is True)
            contract = json.loads((sources.CASE / "operations/inventory_by_district.json").read_bytes())
            schema = next(t.inputSchema for t in tools if t.name == contract["operation"])
            properties = schema["properties"]
            selection_types = properties["service_ids"].get("anyOf", [])
            record("inventory arguments and defaults agree with the operation contract", (
                set(properties) == set(contract["arguments"])
                and properties["run_id"].get("type") == contract["arguments"]["run_id"]["type"]
                and {"type": "null"} in selection_types
                and {"type": "array", "items": {"type": contract["arguments"]["service_ids"]["items"]}} in selection_types
                and all((key in schema.get("required", [])) == arg["required"]
                        and "default" in properties[key] and properties[key]["default"] == arg["default"]
                        for key, arg in contract["arguments"].items())
            ))
            async def invoke(name, args=None, expected_error=False, expected_message=None):
                started = time.monotonic()
                result = await client.call_tool(name, args or {})
                evidence["tools_exercised"].append(name)
                correct = bool(result.isError) == expected_error
                if expected_message:
                    correct = correct and expected_message in " ".join(getattr(c,"text","") for c in result.content)
                record(name + (" / expected rejection" if expected_error else " / call"), correct, {"seconds": round(time.monotonic()-started, 3), "error": result.model_dump(mode="json") if result.isError else None})
                return None if result.isError else payload(result)

            await invoke("municipal_status")
            # The same acquisition entrypoint is tested offline against the pinned archive.
            if (sources.CASE / "snapshot.lock.json").is_file():
                await invoke("harvest_municipal_sources", {"mode": "snapshot"})
            else:
                await invoke("harvest_municipal_sources", {"mode": "invalid"}, expected_error=True)
            quality = await invoke("prepare_municipal_data")
            if quality is None:
                raise RuntimeError("Preparation failed; inspect the recorded MCP error")
            # Withhold one freshly generated file. Restore it before the real inventories.
            generated = root / "prepared" / "services.json"
            with tempfile.TemporaryDirectory(dir=root) as temp:
                held = Path(temp) / generated.name
                generated.rename(held)
                try:
                    stale = await invoke("municipal_status")
                    record("incomplete preparation reported without losing raw input status",
                           stale["inputs"] == "verified" and stale["prepared"] is False
                           and "Prepared asset changed" in stale["blocker"])
                    await invoke("service_catalog", expected_error=True, expected_message="Prepared asset changed")
                    await invoke("discover_service_data", expected_error=True, expected_message="Prepared asset changed")
                    await invoke("inventory_by_district", {"service_ids": [813], "run_id": "incomplete"},
                                 expected_error=True, expected_message="Prepared asset changed")
                    await invoke("audit_district_assignments", expected_error=True, expected_message="Prepared asset changed")
                    await invoke("nearby_services", {"longitude": 24.94, "latitude": 60.17, "service_ids": [813]},
                                 expected_error=True, expected_message="Prepared asset changed")
                finally:
                    held.rename(generated)
            restored = await invoke("municipal_status")
            record("preparation recovered after restoring the same bytes",
                   restored["prepared"] is True and restored["snapshot"] == quality["snapshot"])
            await check_discovery(invoke, record, root, out)
            catalog = await invoke("service_catalog", {"search": "librar", "limit": 100})
            sources.write_json(out / "library-catalog.json", catalog)
            # Select the source's exact general library category, not every book-related service.
            exact = [s["id"] for s in catalog["results"] if any(n.casefold() in {"public libraries", "yleiset kirjastot"} for n in s["names"].values())]
            record("general library category found", len(exact) == 1, exact)
            if not exact:
                raise RuntimeError("Review the service taxonomy; no general library ID selected")
            native = analysis.inventory(exact, "native-library")
            summary = await invoke("inventory_by_district", {"service_ids": exact, "run_id": "protocol-library"})
            def semantic(result):
                result = json.loads(json.dumps(result))
                result.pop("output_directory", None)
                result["quality"].pop("prepared_assets", None)
                return result
            record("municipal native/MCP results identical", semantic(summary) == semantic(native))
            # Count prepared point IDs independently of the inventory groupby. A
            # point without a unique district belongs only to the selected total.
            prepared = root / "prepared"
            points = [f["properties"] for f in json.loads((prepared / "units.geojson").read_text(encoding="utf-8"))["features"]]
            districts = gpd.read_file(prepared / "districts.geojson")
            population = dict(zip(districts.district_id, districts.population_2025))
            rejected = json.loads((prepared / "rejected.json").read_text(encoding="utf-8"))
            record("registry and 2025 population reconciliation", (
                len(points) == quality["valid_point_units"]
                and len(rejected) == quality["rejected_units"]
                and len(points) + len(rejected) == quality["registry_units"]
                and sum(not p.get("district_id") for p in points) == quality["unmatched_point_units"]
                and len(population) == quality["districts"]
                and sum(population.values()) == quality["district_population_sum"]
                and sum(population.values()) + quality["population_not_in_district_rows"] == quality["municipality_population_2025"]
            ))
            inputs = contract["prepared"]
            catalog_rows = json.loads((prepared / "services.json").read_bytes())
            fields = inputs["direct"]
            record("direct inputs, embedded fields and integrity prerequisites", (
                set(quality["datasets"]) == set(fields) | set(inputs["integrity_only"])
                and all(set(fields["units.geojson"]) <= row.keys() for row in points)
                and set(fields["districts.geojson"]) <= set(districts.columns)
                and all(set(fields["services.json"]) <= row.keys() for row in catalog_rows)
            ))
            reference, audit_record = reference_memberships(points)
            # Keep explicit run names so checking defaults never overwrites a host's "agent" results.
            for label, ids, selection in [
                ("library", exact, {"service_ids": exact}),
                ("health", [703], {"service_ids": [703]}),
                ("all", [], {"service_ids": []}),
                ("omitted", [], {}),
                ("null", [], {"service_ids": None}),
                ("union", sorted(exact + [703]), {"service_ids": exact + [703] + exact}),
            ]:
                run_id = "protocol-" + label
                result = summary if label == "library" else await invoke("inventory_by_district", {**selection, "run_id": run_id})
                artifact = await invoke("read_case_artifact", {"run_id": run_id, "name": "district_inventory.csv"})
                rows = list(csv.DictReader(io.StringIO(artifact["content"])))
                categories = set(map(str, ids))
                selected = {p["unit_id"]: p.get("district_id") or "" for p in points
                            if not categories or categories.intersection((p.get("service_ids") or "").split(","))}
                counts = Counter(selected.values())
                unassigned = counts.pop("", 0)
                expected_rows = {
                    key: (residents, counts[key], f"{counts[key] / residents * 10000:.6f}" if residents else "")
                    for key, residents in population.items()
                }
                observed_rows = {
                    r["district_id"]: (int(r["population_2025"]), int(r["registered_units"]), r["units_per_10000_residents"])
                    for r in rows
                }
                expected = {"selected_point_units": len(selected), "assigned_point_units": sum(counts.values()),
                            "unmatched_point_units": unassigned, "districts_with_zero_registered_units": sorted(population.keys() - counts.keys())}
                record(label + " / district rows, rates and unmatched points", (
                    result["selected_service_ids"] == ids and result["population_year"] == 2025
                    and all(result[key] == value for key, value in expected.items())
                    and counts.keys() <= population.keys() and len(rows) == len(population)
                    and observed_rows == expected_rows
                ), expected)
                check = await invoke("audit_district_assignments", selection)
                if label == "all":
                    record("native and stdio district audits agree", check == district_audit.audit())
                audited = check["districts"]
                digest = reference_digest(selected, reference)
                record(label + " / audit agrees with unit-level GEOS predicates and inventory CSV", (
                    check["assignments_sha256"] == digest and check["selected_service_ids"] == ids
                    and check["selected_point_units"] == len(selected) and check["mismatch_count"] == 0
                    and check["assigned_point_units"] == sum(counts.values())
                    and check["outside"] + check["boundary_only"] + check["multiple_interiors"] == unassigned
                    and [d["district_id"] for d in audited] == audit_record["district_order"]
                    and all(d["prepared_count"] == d["audited_count"] == observed_rows[d["district_id"]][1]
                            for d in audited)
                ))
                audit_record["selections"][label] = {
                    "arguments": selection, "reference_sha256": digest, "inventory_csv_sha256": artifact["sha256"],
                    **{k: check[k] for k in ("selected_point_units", "assigned_point_units", "outside", "boundary_only",
                                             "multiple_interiors", "touches_boundary", "mismatch_count", "assignments_sha256")},
                    "audited_counts": [d["audited_count"] for d in audited],
                }
            # Boundary exercise on known IDs only. These groups have no municipal interpretation.
            limit = contract["arguments"]["service_ids"]["max_distinct"]
            known = sorted({row["id"] for row in catalog_rows})[:limit + 1]
            bounded = await invoke("inventory_by_district", {
                "service_ids": known[:limit] + known[:1], "run_id": "protocol-distinct",
            })
            record("limit applies to distinct service IDs", (
                len(known) == limit + 1 and bounded is not None and bounded["selected_service_ids"] == known[:limit]
            ))
            await invoke("inventory_by_district", {"service_ids": known, "run_id": "too-many"},
                         expected_error=True, expected_message=f"at most {limit} existing numeric IDs")
            await invoke("inventory_by_district", {"service_ids": [999999999], "run_id": "invalid"}, expected_error=True, expected_message="unknown IDs")
            for invalid in (known, [999999999]):
                await invoke("audit_district_assignments", {"service_ids": invalid},
                             expected_error=True, expected_message=f"at most {limit} existing numeric IDs")
            await invoke("audit_district_assignments", {"service_ids": ["813"]}, expected_error=True)
            await invoke("read_case_artifact", {"run_id": "../outside"}, expected_error=True, expected_message="run_id")
            await invoke("service_catalog", {"limit": 1000}, expected_error=True, expected_message="limit")
            await invoke("vector_info", {"uri": "missing.geojson"}, expected_error=True, expected_message="Cannot open vector")
            await invoke("vector_info", {"uri": "/etc/passwd"}, expected_error=True)
            units = root / "results/protocol-library/selected_units.geojson"
            vector = gpd.read_file(units)
            info = await invoke("vector_info", {"uri": str(units)})
            record("vector metadata agrees with native", info["feature_count"] == len(vector))
            await invoke("vector_buffer", {"uri": str(units), "output": str(work/"invalid-degree-buffer.gpkg"), "distance": 500}, expected_error=True, expected_message="degrees are not metres")
            converted = work / "libraries.gpkg"
            await invoke("vector_convert", {"uri": str(units), "output": str(converted), "driver": "GPKG"})
            restored = gpd.read_file(converted)
            record("vector conversion preserves IDs and geometry", restored.unit_id.tolist() == vector.unit_id.tolist() and restored.geometry.geom_equals_exact(vector.geometry, 1e-10).all())

            async def justify(tool, domain, prompt_name, prompt_args, method, rationale):
                prompt = await client.get_prompt(prompt_name, {k: json.dumps(v) if isinstance(v, (dict,list)) else str(v) for k,v in prompt_args.items()})
                record(prompt_name + " / prompt", bool(prompt.messages))
                return await invoke("store_justification", {"tool_name": tool, "domain": domain, "prompt_name": prompt_name, "prompt_args": prompt_args, "justification": {"intent": "Reproducible Helsinki municipal cartography", "alternatives": [], "choice": {"method": method, "rationale": rationale, "tradeoffs": "Scope restricted to the published case; no accessibility or population-grid claim."}, "confidence": "high"}})

            metric = work / "libraries_metric.gpkg"
            await justify("vector_reproject", "crs_datum", "justify_crs_selection", {"dst_crs": "EPSG:3067"}, "EPSG:3067", "ETRS-TM35FIN uses metres and covers Finland; buffers are geometric distances, not walking times.")
            await invoke("vector_reproject", {"uri": str(units), "output": str(metric), "dst_crs": "EPSG:3067"})
            expected = vector.to_crs("EPSG:3067")
            projected = gpd.read_file(metric)
            record("vector reprojection agrees with native coordinates", np.allclose(projected.geometry.x, expected.geometry.x, rtol=0, atol=1e-6) and np.allclose(projected.geometry.y, expected.geometry.y, rtol=0, atol=1e-6))
            buffer_path = work / "library_buffers.gpkg"
            await invoke("vector_buffer", {"uri": str(metric), "output": str(buffer_path), "distance": 500.0})
            buffered = gpd.read_file(buffer_path)
            areas = buffered.geometry.area
            record("500 metre buffer area within 1 percent of circle", len(buffered) == len(projected) > 0 and set(buffered.unit_id) == set(projected.unit_id) and bool(np.allclose(areas, math.pi*500**2, rtol=.01)))
            await invoke("vector_buffer", {"uri": str(metric), "output": str(work / "bad-buffer.gpkg"), "distance": -1}, expected_error=True, expected_message="greater than 0")
            districts = gpd.read_file(root / "prepared/districts.geojson")
            bbox = [24.90, 60.15, 24.98, 60.20]
            clipped = work / "libraries_clipped.geojson"
            await invoke("vector_clip", {"uri": str(units), "output": str(clipped), "bounds": bbox})
            native_clip = gpd.clip(vector, bbox)
            record("vector clipping preserves the expected subset", len(native_clip) > 0 and set(gpd.read_file(clipped).unit_id) == set(native_clip.unit_id))
            query_path = work / "library_query.geojson"
            query_args = {"geometry": bbox, "purpose": "Inspect registered libraries inside the city-centre bounding box"}
            await justify("vector_query", "spatial_query", "justify_query_extent", query_args, "Bounding box", "Coordinates are WGS84 longitude/latitude and select a city-centre inspection extent.")
            query = await invoke("vector_query", {"uri": str(units), "output": str(query_path), **query_args})
            record("vector query agrees with native extent selection", set(gpd.read_file(query_path).unit_id) == set(native_clip.unit_id))
            if query:
                resource = await client.read_resource(AnyUrl(query["query"]["uri"]))
                record("query result resource", bool(resource.contents))
            await check_nearby(invoke, record, justify, out, work, metric)
            simplified = work / "districts_simplified.gpkg"
            await invoke("vector_simplify", {"uri": str(root / "prepared/districts_metric.gpkg"), "output": str(simplified), "tolerance": 20.0})
            original = gpd.read_file(root / "prepared/districts_metric.gpkg")
            simple = gpd.read_file(simplified)
            record("simplification agrees with native tolerance and IDs", simple.district_id.tolist() == original.district_id.tolist() and simple.geometry.geom_equals_exact(original.geometry.simplify(20, preserve_topology=True), 1e-8).all())

            raster = root / "prepared/district_ids.tif"
            await invoke("raster_info", {"uri": str(raster)})
            stats = await invoke("raster_stats", {"uri": str(raster), "params": {"include_histogram": True}})
            with rasterio.open(raster) as src:
                cells = src.read(1, masked=True)
                source_array = src.read(1)
                crop = Window(10, 10, 30, 30)
                extent = list(window_bounds(crop, src.transform))
                expected_crop = src.read(window=crop)
                record("raster statistics agree with native masked cells", stats["band_stats"][0]["valid_count"] == cells.count() and np.isclose(stats["band_stats"][0]["mean"], cells.mean(), rtol=0, atol=1e-8))
            cog = work / "district_ids_cog.tif"
            await invoke("raster_convert", {"uri": str(raster), "output": str(cog), "options": {"driver": "COG", "compression": "deflate", "overviews": [2,4], "overview_resampling": "nearest"}})
            with rasterio.open(cog) as src:
                record("COG conversion preserves categorical pixels", np.array_equal(src.read(1), source_array))
                record("COG layout and overviews preserved", src.tags(ns="IMAGE_STRUCTURE").get("LAYOUT") == "COG" and src.overviews(1) == [2,4])
            raster_query_args = {"geometry": extent, "purpose": "Extract a 30 by 30 pixel cartographic district-ID tile in metric coordinates"}
            await justify("raster_query", "spatial_query", "justify_query_extent", raster_query_args, "Native raster window", "Extent is derived from an integer native pixel window; the raster is categorical district IDs.")
            tile = work / "district_tile.tif"
            await invoke("raster_query", {"uri": str(raster), "output": str(tile), **raster_query_args})
            with rasterio.open(tile) as src:
                record("raster query pixels match native window", np.array_equal(src.read(), expected_crop))
            await justify("raster_reproject", "crs_datum", "justify_crs_selection", {"dst_crs": "EPSG:3857"}, "EPSG:3857", "Web-display derivative only; preserve EPSG:3067 for metric analysis.")
            await justify("raster_reproject", "resampling", "justify_resampling_method", {"method": "nearest"}, "nearest", "District identifiers are categorical; interpolation must not invent district codes.")
            warped = work / "district_web.tif"
            await invoke("raster_reproject", {"uri": str(raster), "output": str(warped), "dst_crs": "EPSG:3857", "resampling": "nearest"})
            with rasterio.open(warped) as src:
                record("raster reprojection preserves class domain", src.crs.to_epsg() == 3857 and np.count_nonzero(src.read(1)) > 0 and set(np.unique(src.read(1))) <= set(np.unique(source_array)))
            invalid_query = {"geometry": [1,1,0,0], "purpose": "Deliberate invalid extent contract test"}
            await justify("raster_query", "spatial_query", "justify_query_extent", invalid_query, "Negative test", "This deliberately invalid extent must be rejected; it is not an analysis extent.")
            await invoke("raster_query", {"uri": str(raster), **invalid_query}, expected_error=True, expected_message="Bounding box must satisfy")

            resources = (await client.list_resources()).resources
            templates = (await client.list_resource_templates()).resourceTemplates
            sources.write_json(out / "mcp-resources.json", {"resources": [r.model_dump(mode="json") for r in resources], "templates": [t.model_dump(mode="json") for t in templates]})
            file_vector = quote(str(units), safe="")
            file_raster = quote(str(raster), safe="")
            uris = [str(r.uri) for r in resources] + [
                "catalog://workspace/all/prepared", "catalog://workspace/vector/prepared", "catalog://workspace/raster/prepared", "catalog://workspace/summary/current", "catalog://workspace/by-crs/3067",
                "reference://compression/available/all", "reference://crs/common/all", "reference://glossary/geospatial/all", "reference://resampling/available/all", "reference://resampling/guide/nearest",
                f"metadata://{file_vector}/format", f"metadata://{file_vector}/vector", f"metadata://{file_raster}/raster", f"metadata://{file_raster}/bands/current", f"metadata://{file_raster}/statistics",
            ]
            for uri in uris:
                try:
                    resource = await client.read_resource(AnyUrl(uri))
                    record("resource " + uri, bool(resource.contents))
                except Exception as exc:
                    record("resource " + uri, False, str(exc))
            prompts = (await client.list_prompts()).prompts
            sources.write_json(out / "mcp-prompts.json", [p.model_dump(mode="json") for p in prompts])
            task = await client.get_prompt("municipal_inventory_task", {"service_query": "library"})
            record("municipal workflow prompt", bool(task.messages))
            called = set(evidence["tools_exercised"])
            record("every exposed tool exercised", called == {t.name for t in tools}, {"untested": sorted({t.name for t in tools}-called), "count": len(tools)})
    evidence["tools_exercised"] = sorted(set(evidence["tools_exercised"]))
    evidence["status"] = "passed" if not evidence["failures"] else "failed"
    sources.write_json(out / "mcp-check.json", evidence)
    audit_record.update({"tool": diagnostic.name, "transport": evidence["transport"],
                         "suite": evidence["status"], "agent_tested": False})
    sources.write_json(out / "district-audit.json", audit_record)
    return evidence


def main():
    result = asyncio.run(run())
    print(json.dumps({"status": result["status"], "checks": len(result["checks"]), "tools": len(result["tools_exercised"]), "failures": result["failures"]}, ensure_ascii=False, indent=2))
    if result["failures"]:
        raise SystemExit(1)
