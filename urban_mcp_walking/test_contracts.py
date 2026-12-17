"""Synthetic acquisition and local input regressions, separate from municipal evidence."""
import asyncio
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import networkx as nx
from shapely.geometry import Polygon

from . import __main__ as cli, blocks, data, local_case, preflight


class BlockContracts(unittest.TestCase):
    def test_equal_area_different_perimeter(self):
        def rectangle(w, h):
            return blocks.measure(Polygon([(0, 0), (w, 0), (w, h), (0, h)]))
        square, strip = rectangle(100, 100), rectangle(20, 500)
        self.assertEqual(square["area_m2"], strip["area_m2"])
        self.assertGreater(square["compactness"], strip["compactness"])
        self.assertEqual(strip["perimeter_m"], 1040)

    def test_southern_utm_and_bounds(self):
        ring = [[147, -35], [147.001, -35], [147, -35.001], [147, -35]]
        self.assertEqual(blocks.supplied([ring])["analysis_crs"], "EPSG:32755")
        for bad in ([], [ring] * 17, [ring * 65], [[ring[0]] * 4],
                    [ring, [[147, -35], [147.1, -35], [147, -35.1], [147, -35]]]):
            with self.subTest(bad=len(bad)), self.assertRaises(ValueError):
                blocks.supplied(bad, True)
        for point in ([True, -35], [147, 86], [147, float("nan")], [147, -35, 0], ["147", -35]):
            with self.subTest(point=point), self.assertRaises(ValueError):
                blocks.supplied([[ring[0], point, *ring[2:]]])

    def test_repair_cannot_discard_a_spike(self):
        ring = [[3, 0], [3.001, 0], [3.002, 0], [3.001, 0], [3.001, .001], [3, 0]]
        with self.assertRaisesRegex(ValueError, "remnants"):
            blocks.supplied([ring], True)

    def test_whole_faces_without_artificial_core_edges(self):
        graph = nx.MultiDiGraph()
        cfg = {"analysis_crs": "EPSG:32631", "center_lon": 3, "center_lat": 0}
        for i, (x, y) in enumerate([(3, 0), (3.001, 0), (3.001, .001), (3, .001)]):
            graph.add_node(i, x=x, y=y)
            graph.add_edge(i, (i+1) % 4, highway="residential")
            graph.add_edge((i+1) % 4, i, highway="residential")
        graph.add_edge(0, 2, highway="residential", bridge="yes")
        graph.add_edge(1, 3, highway="service")
        faces, totals = blocks.enclosures(graph, cfg, 200)
        self.assertEqual((len(faces), totals["unique_segments"]), (1, 4))
        self.assertEqual(blocks.enclosures(graph, cfg, 130)[1]["excluded_by_core"], 1)
        graph.add_edge(1, 3, highway="tertiary")
        self.assertEqual(len(blocks.enclosures(graph, cfg, 200)[0]), 2)


class LocalPackage(unittest.TestCase):
    city = "synthetic-grid"

    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.folder = self.root / "local-case"
        shutil.copytree(data.CASE / "fixtures" / self.city, self.folder)
        self.enterContext(patch.dict(os.environ, {"URBAN_MCP_DATA": str(self.root)}))
        self.enterContext(patch.object(data.urllib.request, "urlopen", side_effect=AssertionError("No download")))
        self.enterContext(patch.object(data.requests.Session, "send", side_effect=AssertionError("No request")))

    def read(self, name):
        return json.loads((self.folder / name).read_text(encoding="utf-8"))

    def write_manifest(self, manifest):
        # Recompute the outer digest to exercise the independent inner checks.
        data.dump(self.folder / "manifest.json", manifest)
        lock = self.read("case.lock.json")
        lock["manifest_sha256"] = data.sha(self.folder / "manifest.json")
        data.dump(self.folder / "case.lock.json", lock)


class LocalCaseContracts(LocalPackage):
    def test_fixture_is_offline_and_not_a_reference_city(self):
        original = data.recipe()
        result = local_case.verify(self.city)
        self.assertEqual(result["kind"], "synthetic")
        self.assertTrue(result["integrity_verified"])
        self.assertFalse(result["product_qualified"])
        self.assertNotEqual(result["recipe_sha256"], data.sha(data.CASE / "recipe.json"))
        self.assertEqual(data.recipe(), original)
        with self.assertRaisesRegex(ValueError, "city must be"):
            data.harvest(self.city, mode="live")
        self.assertFalse((self.root / "inputs").exists())
        self.assertFalse((self.root / "staging").exists())

    def test_fixture_assets_are_readable_by_the_original_libraries(self):
        folder, _, manifest, _ = local_case.load(self.city)
        graph = data.ox.load_graphml(folder / "network.graphml")
        features = data.gpd.read_file(folder / "features.geojson")
        self.assertEqual(graph.graph["city"], self.city)
        self.assertEqual((len(graph), graph.number_of_edges(), len(features)),
                         (manifest["nodes"], manifest["edges"], manifest["features"]))
        self.assertEqual(features["amenity"].value_counts().to_dict(), {"school": 3, "library": 1})

    def test_cli_requires_explicit_city_and_keeps_historical_commands_separate(self):
        for args in (["verify-local"], ["verify-local", "--city", self.city, "--mode", "live"],
                     ["verify-local", "--city", "helsinki"], ["analyze", "--city", self.city],
                     ["harvest", "--city", self.city, "--mode", "live"]):
            with self.subTest(args=args), patch("sys.argv", ["walking", *args]), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    cli.main()
                self.assertEqual(error.exception.code, 2)
        with patch("sys.argv", ["walking", "verify-local", "--city", self.city]), redirect_stdout(io.StringIO()) as out:
            cli.main()
        self.assertEqual(json.loads(out.getvalue()), local_case.verify(self.city))

    def test_recipe_cannot_select_another_city_or_add_unrecognized_keys(self):
        recipe = self.read("recipe.json")
        original = recipe["cities"][self.city]
        for cities in ({"other": original}, {self.city: original, "other": original},
                       {self.city: {**original, "source_path": "../elsewhere"}}):
            with self.subTest(cities=cities), self.assertRaisesRegex(ValueError, "must contain exactly"):
                data.dump(self.folder / "recipe.json", {**recipe, "cities": cities})
                digest = data.sha(self.folder / "recipe.json")
                lock = self.read("case.lock.json")
                data.dump(self.folder / "case.lock.json", {**lock, "recipe_sha256": digest})
                self.write_manifest({**self.read("manifest.json"), "recipe_sha256": digest})
                local_case.verify(self.city)

    def test_unknown_reserved_or_path_like_keys_are_rejected(self):
        for key in ("", None, "helsinki", "amsterdam", "another-city", "../synthetic-grid",
                    "synthetic-grid/sub", "C:\\elsewhere", "a" * 49):
            with self.subTest(key=key), self.assertRaises(ValueError):
                local_case.verify(key)

    def test_lock_requires_known_keys_and_explicit_hashes(self):
        lock = self.read("case.lock.json")
        for change in ({"url": "unused"}, {"recipe_sha256": None}, {"manifest_sha256": "0" * 64},
                       {"recipe_sha256": "a" * 64}, {"kind": "municipal_candidate"}, {"kind": "verified"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                data.dump(self.folder / "case.lock.json", {**lock, **change})
                local_case.verify(self.city)

    def test_crossed_recipes_and_manifests_are_rejected_even_with_a_new_lock(self):
        manifest = self.read("manifest.json")
        for change in ({"city": "helsinki"}, {"case": "two-city-walking"},
                       {"recipe_sha256": data.sha(data.CASE / "recipe.json")}, {"kind": "municipal_candidate"},
                       {"attribution": ""}, {"license": "other"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.write_manifest({**manifest, **change})
                local_case.verify(self.city)

    def test_unlisted_or_missing_assets_and_byte_counts(self):
        manifest = self.read("manifest.json")
        net = manifest["files"]["network.graphml"]
        for files in ({}, {"network.graphml": net}, {**manifest["files"], "../outside": net},
                      {**manifest["files"], "network.graphml": {**net, "bytes": True}},
                      {**manifest["files"], "network.graphml": {**net, "bytes": net["bytes"] + 1}}):
            with self.subTest(names=list(files)), self.assertRaises(ValueError):
                self.write_manifest({**manifest, "files": files})
                local_case.verify(self.city)

    def test_same_length_tampering_is_detected_and_recovery_is_possible(self):
        for name in ("recipe.json", "manifest.json", *local_case.ASSETS):
            path = self.folder / name
            original = path.read_bytes()
            path.write_bytes(b"!" + original[1:])
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                local_case.verify(self.city)
            path.write_bytes(original)
        self.assertTrue(local_case.verify(self.city)["integrity_verified"])

    def test_identical_bytes_through_a_symlink_are_refused(self):
        path = self.folder / "features.geojson"
        outside = self.root / "elsewhere.geojson"
        path.rename(outside)
        path.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "regular local file"):
            local_case.verify(self.city)

    def test_local_directory_cannot_be_a_link_to_another_package(self):
        destination = self.root / "unselected"
        self.folder.rename(destination)
        self.folder.symlink_to(destination, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "local-case directory"):
            local_case.verify(self.city)

    def test_duplicate_identity_field_is_ambiguous(self):
        path = self.folder / "case.lock.json"
        path.write_bytes(b'{"city":"other",' + path.read_bytes()[1:])
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            local_case.verify(self.city)


class LocalPreflight(LocalPackage):
    def setUp(self):
        super().setUp()
        self.recipe = self.read("recipe.json")
        self.manifest = self.read("manifest.json")
        self.geojson = self.read("features.geojson")
        self.xml = (self.folder / "network.graphml").read_text(encoding="utf-8")

    def package(self, *, recipe=None, manifest=None, geojson=None, xml=None):
        # Lock deliberately changed copies so the semantic checks must do their own work.
        recipe = self.recipe if recipe is None else recipe
        data.dump(self.folder / "recipe.json", recipe)
        data.dump(self.folder / "features.geojson", self.geojson if geojson is None else geojson)
        (self.folder / "network.graphml").write_text(self.xml if xml is None else xml, encoding="utf-8")
        files = {n: {"bytes": (self.folder / n).stat().st_size, "sha256": data.sha(self.folder / n)}
                 for n in local_case.ASSETS}
        m = {**self.manifest, **(manifest or {}), "files": files, "recipe_sha256": data.sha(self.folder / "recipe.json")}
        data.dump(self.folder / "case.lock.json", {k: m[k] for k in local_case.IDENTITY})
        self.write_manifest(m)

    def blocked(self, *codes):
        result = preflight.diagnose(self.city)
        self.assertFalse(result["input_checks_passed"])
        self.assertFalse(result["product_qualified"])
        self.assertEqual({x["code"] for x in result["blockers"]}, set(codes), result)
        self.assertTrue(all(x["action"] for x in result["blockers"]))
        json.dumps(result, allow_nan=False)
        return result

    def test_connectors_and_missing_access_are_explicit(self):
        result = preflight.diagnose(self.city)
        self.assertTrue(result["input_checks_passed"], result)
        self.assertFalse(result["product_qualified"])
        self.assertEqual(result["kind"], "synthetic")
        self.assertIsNone(result["study"]["observation_period"])
        self.assertEqual(result["study"]["edge_length_unit"], "m")
        self.assertEqual((result["nodes"], result["edges"], result["features"]), (5, 10, 4))
        self.assertEqual(result["connectors"]["connected_school_objects"], 3)
        self.assertEqual(result["connectors"]["accepted_library_objects"], 1)
        self.assertEqual(result["connectors"]["unknown_library_access"], 1)
        self.assertIn("unknown access", " ".join(result["warnings"]))
        self.assertEqual(list(self.root.iterdir()), [self.folder])

    def test_invalid_package_stops_before_parsing_geography(self):
        (self.folder / "network.graphml").write_bytes(b"broken")
        with patch.object(data.ox, "load_graphml", side_effect=AssertionError("unexpected graph read")):
            self.assertFalse(self.blocked("identity")["integrity_verified"])
        self.package()
        self.assertTrue(preflight.diagnose(self.city)["input_checks_passed"])

    def test_geography_metric_projection_and_crs_area(self):
        for changes, code in (({"center_lat": 91}, "center"), ({"name": " "}, "geography"),
                              ({"analysis_crs": "EPSG:4326"}, "projection"),
                              ({"analysis_crs": "EPSG:2263"}, "projection"),
                              ({"analysis_crs": "EPSG:32618"}, "projection_area"),
                              ({"analysis_crs": "file:///elsewhere"}, "projection"),
                              ({"center_lon": 3.5}, "extent")):
            with self.subTest(changes=changes):
                cfg = {**self.recipe["cities"][self.city], **changes}
                self.package(recipe={**self.recipe, "cities": {self.city: cfg}})
                self.blocked(code)

    def test_units_threshold_and_source_declarations(self):
        for changes, code in (({"max_snap_m": True}, "units"), ({"walking_speed_kph": 11}, "speed"),
                              ({"threshold_m": 1851}, "buffer"), ({"network_type": "drive"}, "network_type"),
                              ({"feature_tags": {}}, "categories"), ({"source": ""}, "source"),
                              ({"limits": []}, "limits")):
            with self.subTest(changes=changes):
                self.package(recipe={**self.recipe, **changes})
                self.blocked(code)
        self.package(recipe={**self.recipe, "threshold_m": 1850})
        self.assertTrue(preflight.diagnose(self.city)["input_checks_passed"])
        self.package(manifest={"license": "other"})
        self.blocked("identity")
        self.package(recipe={**self.recipe, "attribution": " "}, manifest={"attribution": " "})
        self.blocked("identity")
        self.package(recipe={**self.recipe, "license_url": "file:///missing"}, manifest={"license_url": "file:///missing"})
        self.blocked("source")

    def test_observation_window_and_declared_edge_units(self):
        stamp = self.manifest["retrieved_at"]
        self.package(manifest={"edge_length_unit": "ft", "retrieved_at": stamp[:-1]})
        self.blocked("edge_unit", "period")
        for start, end in ((stamp, "2026-12-12T00:00:00Z"), (stamp, "2026-12-20T00:00:00Z"), ("", stamp)):
            self.package(manifest={"observation_period": {"start": start, "end": end}})
            self.blocked("period")
        self.package(manifest={"observation_period": {"start": stamp, "end": stamp}, "edge_length_unit": "m"})
        self.assertTrue(preflight.diagnose(self.city)["input_checks_passed"])

    def test_municipal_metadata_needs_observation_period_and_edge_units(self):
        # Exercise only the metadata rule. Never relabel or run the fixture as a real place.
        issues = []
        cfg = self.recipe["cities"][self.city]
        recipe = {**self.recipe, "kind": "municipal_candidate"}
        report = {"blockers": issues}

        def block(code, action):
            issues.append(code)

        preflight._metadata(cfg, recipe, self.manifest, report, block)
        self.assertCountEqual(issues, ["period", "edge_unit"])
        issues.clear()
        period = {"start": "2026-12-14T12:00:00+01:00", "end": "2026-12-15T12:00:00+01:00"}
        preflight._metadata(cfg, recipe, {**self.manifest, "edge_length_unit": "m", "observation_period": period},
                            report, block)
        self.assertFalse(issues)
        self.assertEqual(report["study"]["observation_period"], period)

    def test_graph_identity_counts_units_and_corrupt_assets(self):
        for old, new, code in (("EPSG:4326", "EPSG:3857", "graph_area"), (self.city, "other", "graph_area"),
                               (">445<", ">0<", "edges"), (">445<", ">nan<", "edges"),
                               (">2.992<", ">999<", "coordinates"), ('edgedefault="directed"', 'edgedefault="undirected"', "graph")):
            with self.subTest(value=new):
                self.package(xml=self.xml.replace(old, new))
                self.blocked(code)
        self.package(xml="<invalid>")
        self.blocked("graph_file")
        self.package(manifest={"nodes": 50, "features": 5})
        self.blocked("graph_counts", "feature_count")
        self.package(manifest={"nodes": 5.0})
        self.blocked("counts")
        self.package(geojson={"type": "not a collection"})
        self.blocked("features_file")

    def test_feature_identity_categories_and_geometry(self):
        first = self.geojson["features"][0]
        original = first["properties"]
        for changes, code in (({"id": 2}, "duplicate_id"), ({"amenity": "park"}, "amenity"),
                              ({"element": ""}, "feature_id"), ({"access": ["no"]}, "access")):
            with self.subTest(changes=changes):
                first["properties"] = {**original, **changes}
                self.package()
                self.blocked(code)
        first["properties"] = original
        first["geometry"]["coordinates"][0] = 230
        self.package()
        self.blocked("geometry")
        first["geometry"] = None
        self.package()
        result = preflight.diagnose(self.city)
        self.assertTrue(result["input_checks_passed"])
        self.assertEqual(result["connectors"]["invalid_geometries"], 1)
        self.assertEqual(result["connectors"]["accepted_school_objects"], 2)
        self.package(geojson={**self.geojson, "crs": {"type": "link"}})
        self.blocked("feature_crs")

    def test_empty_selection_no_snap_and_no_buffer_candidates(self):
        self.package(geojson={**self.geojson, "features": []}, manifest={"features": 0})
        self.blocked("no_origins", "no_destinations")
        for obj in self.geojson["features"][:-1]:
            obj["geometry"]["coordinates"] = [3.01, 0.01]
        self.package()
        quality = self.blocked("no_origins")["connectors"]
        self.assertEqual(quality["school_objects_rejected_for_snap"], 3)
        for obj in self.geojson["features"]:
            obj["geometry"]["coordinates"] = [4, 0.01]
        self.package()
        quality = self.blocked("no_origins", "no_destinations")["connectors"]
        self.assertEqual(quality["representative_points_outside_buffer"], 4)

    def test_access_exclusion_and_library_connector(self):
        library = self.geojson["features"][-1]
        for access in ("private", " NO "):
            library["properties"]["access"] = access
            self.package()
            self.assertTrue(local_case.verify(self.city)["integrity_verified"])
            self.assertEqual(self.blocked("no_destinations")["connectors"]["library_objects_rejected_for_access"], 1)
        library["properties"]["access"] = "yes"
        library["geometry"]["coordinates"] = [3.01, 0.01]
        self.package()
        self.assertEqual(self.blocked("no_destinations")["connectors"]["library_objects_rejected_for_snap"], 1)

    def test_directed_no_connection(self):
        # Keep outbound edges from node 3, remove only its incoming edges.
        xml = "\n".join(line for line in self.xml.splitlines() if 'target="3"' not in line)
        self.package(xml=xml, manifest={"edges": 8})
        quality = self.blocked("disconnected")["connectors"]
        self.assertEqual(quality["accepted_school_objects"], 3)
        self.assertEqual(quality["connected_school_objects"], 0)

    def test_local_commands_require_offline_mode_and_explicit_key(self):
        for args in (["preflight-local"], ["preflight-local", "--city", self.city, "--mode", "live"],
                     ["serve-local", "--resume"], ["serve-local", "--city", self.city]):
            with self.subTest(args=args), patch("sys.argv", ["walking", *args]), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    cli.main()
                self.assertEqual(error.exception.code, 2)

    def test_cli_and_stdio_reject_and_recover_in_one_session(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from .checks import payload

        async def run():
            cache = self.enterContext(tempfile.TemporaryDirectory())
            params = StdioServerParameters(command=sys.executable, args=["-B", "-m", "urban_mcp_walking", "serve-local"],
                                           cwd=Path(__file__).resolve().parents[1],
                                           env={"URBAN_MCP_DATA": str(self.root), "MPLCONFIGDIR": cache})
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                self.assertEqual([t.name for t in tools], ["walking_local_preflight"])
                self.assertTrue(tools[0].annotations.readOnlyHint)
                self.assertFalse(tools[0].annotations.openWorldHint)
                for access, key, passed in (("private", self.city, False), (None, "helsinki", False),
                                            (None, self.city, True)):
                    self.geojson["features"][-1]["properties"]["access"] = access
                    self.package()
                    native = preflight.diagnose(key)
                    self.assertEqual(native["input_checks_passed"], passed)
                    with patch("sys.argv", ["walking", "preflight-local", "--city", key]), redirect_stdout(io.StringIO()) as out:
                        if passed:
                            cli.main()
                        else:
                            with self.assertRaises(SystemExit) as error:
                                cli.main()
                            self.assertEqual(error.exception.code, 1)
                    self.assertEqual(json.loads(out.getvalue()), native)
                    response = await client.call_tool(tools[0].name, {"city": key})
                    self.assertFalse(response.isError, response.content)
                    self.assertEqual(payload(response), native)
        asyncio.run(run())
        self.assertEqual(list(self.root.iterdir()), [self.folder])


class SnapshotContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.case = self.base / "case"
        self.case.mkdir()
        self.recipe_bytes = (data.CASE / "recipe.json").read_bytes()
        (self.case / "recipe.json").write_bytes(self.recipe_bytes)
        self.root = self.base / "workspace"
        self.env = patch.dict(os.environ, {"URBAN_MCP_DATA": str(self.root)})
        self.env.start()
        self.case_patch = patch.object(data, "CASE", self.case)
        self.case_patch.start()

    def tearDown(self):
        self.case_patch.stop()
        self.env.stop()
        self.tmp.cleanup()

    def archive(self, extra=None, city="helsinki", recipe_hash=None):
        content = b"synthetic integrity fixture, not a municipal graph"
        manifest = {"case": "two-city-walking", "city": city,
                    "recipe_sha256": recipe_hash or hashlib.sha256(self.recipe_bytes).hexdigest(),
                    "files": {"network.graphml": {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}}}
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as zipped:
            zipped.writestr("network.graphml", content)
            zipped.writestr("manifest.json", json.dumps(manifest))
            for name, value in (extra or {}).items():
                zipped.writestr(name, value)
        payload = stream.getvalue()
        lock = {"helsinki": {"url": "https://github.com/polisplexity/urban-mcp/releases/download/test/synthetic.zip", "sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload),
                              "manifest_sha256": hashlib.sha256(json.dumps(manifest).encode()).hexdigest()}}
        (self.case / "snapshot.lock.json").write_text(json.dumps(lock))
        return payload

    @contextmanager
    def download(self, payload):
        with patch.object(data.urllib.request, "urlopen", return_value=io.BytesIO(payload)):
            yield

    def test_round_trip_then_tampered_input_is_rejected(self):
        payload = self.archive()
        with self.download(payload):
            data.restore("helsinki")
        (self.root / "inputs/helsinki/network.graphml").write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "integrity failure"):
            data.restore("helsinki")

    def test_wrong_archive_hash_never_activates_inputs(self):
        payload = self.archive()
        with self.download(payload[:-1] + b"x"), self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            data.restore("helsinki")
        self.assertFalse((self.root / "inputs/helsinki").exists())

    def test_path_traversal_is_rejected_before_extraction(self):
        payload = self.archive({"../../escape": b"no"})
        with self.download(payload), self.assertRaisesRegex(ValueError, "Unsafe snapshot member"):
            data.restore("helsinki")
        self.assertFalse((self.root / "inputs/helsinki").exists())
        self.assertFalse((self.root / "escape").exists())

    def test_city_mismatch_is_rejected_before_activation(self):
        payload = self.archive(city="amsterdam")
        with self.download(payload), self.assertRaisesRegex(ValueError, "case/recipe mismatch"):
            data.restore("helsinki")

    def test_recipe_mismatch_is_rejected_before_activation(self):
        payload = self.archive(recipe_hash="0" * 64)
        with self.download(payload), self.assertRaisesRegex(ValueError, "case/recipe mismatch"):
            data.restore("helsinki")

    def test_existing_other_snapshot_cannot_silently_satisfy_lock(self):
        payload = self.archive()
        with self.download(payload):
            data.restore("helsinki")
        path = self.root / "inputs/helsinki/manifest.json"
        manifest = json.loads(path.read_text())
        manifest["different_observation"] = True
        path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "differ from the locked snapshot"):
            data.restore("helsinki")
