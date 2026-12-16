"""Cross-check the RFC 0001 example against the published Helsinki evidence."""
import hashlib
import unittest

from tools.plan_inventory import CASE, plan, read


ROOT = CASE.parents[1]
SPEC = read(CASE / "operations/inventory_by_district.json")
LOCK = read(CASE / "snapshot.lock.json")
ADMITTED = read(CASE / "case.json")
RECIPE = read(CASE / "recipe.json")


def evidence(stage):
    return read(CASE / SPEC["evidence"][stage])


class InventoryContract(unittest.TestCase):
    def test_scope_matches_registry_case_and_original_tool(self):
        registered = read(ROOT / "registry/tools.json")["tools"]
        [tool] = [t for t in registered if t["id"] == SPEC["tool_id"]]
        [scope] = [s for s in tool["admitted_scope"] if s["case_id"] == SPEC["case_id"]]
        self.assertEqual(tool["id"], ADMITTED["tool_id"])
        self.assertEqual(SPEC["case_id"], ADMITTED["id"])
        self.assertEqual(SPEC["territory"], ADMITTED["municipal_case"]["municipality"])
        self.assertEqual(scope["evidence"], ADMITTED["municipal_case"])
        self.assertEqual(SPEC["operation"], "inventory_by_district")
        self.assertIn(SPEC["operation"], scope["operations"])
        self.assertIn(SPEC["operation"], ADMITTED["mcp_tools"])
        for path in SPEC["evidence"].values():
            self.assertTrue((CASE / path).is_file(), path)

    def test_asset_rights_and_actual_source_queries(self):
        [asset] = ADMITTED["assets"]
        archive = SPEC["archive"]
        self.assertEqual(asset["source_id"], archive["source_id"])
        self.assertEqual(asset["license_status"], "reviewed_for_declared_use")
        self.assertEqual(archive["license"], LOCK["data_license"])
        self.assertEqual(archive["license"], asset["license"])
        self.assertEqual(archive["sha256"], asset["sha256"])
        for key in ("url", "sha256", "bytes"):
            self.assertEqual(asset[key], LOCK[key])
        harvest = evidence("source-admitted")
        self.assertEqual(harvest["snapshot"], archive["snapshot"])
        self.assertEqual(harvest["snapshot"], LOCK["snapshot"])
        self.assertEqual(harvest["acquired_at"], LOCK["acquired_at"])
        self.assertTrue(harvest["complete"])
        self.assertFalse(harvest["failed"])
        for receipt in (harvest, RECIPE):
            self.assertEqual(len(receipt["licenses"]), 2)
            for record in receipt["licenses"]:
                self.assertEqual(record["license"], archive["license"])
                self.assertTrue(record["attribution"] and record["terms"])
        sources = {s["id"]: s["url"] for s in read(ROOT / "registry/sources.json")["sources"]}
        self.assertEqual(set(SPEC["required_sources"]), set(harvest["sources"]))
        for role, source in SPEC["required_sources"].items():
            self.assertIn(source, ADMITTED["source_ids"])
            group = harvest["sources"][role]
            if role == "population":
                self.assertEqual(group["url"], RECIPE["sources"]["population_metadata"])
                self.assertEqual(group["url"], sources[source])
                self.assertIn(group["query_file"], [page["file"] for page in group["pages"]])
            else:
                self.assertTrue(group["complete_pagination"])
                self.assertEqual(group["pages"][0]["url"], RECIPE["sources"][role])
                self.assertTrue(group["pages"][0]["url"].startswith(sources[source]))

    def test_arguments_match_the_exposed_schema(self):
        tools = read(CASE / "evidence/mcp-tools.json")
        [schema] = [t["inputSchema"] for t in tools if t["name"] == SPEC["operation"]]
        self.assertEqual(set(SPEC["arguments"]), set(schema["properties"]))
        for name, spec in SPEC["arguments"].items():
            self.assertEqual(spec["required"], name in schema.get("required", []))
            self.assertEqual(spec["default"], schema["properties"][name]["default"])
        self.assertEqual(schema["properties"]["run_id"]["type"], SPEC["arguments"]["run_id"]["type"])
        kinds = schema["properties"]["service_ids"]["anyOf"]
        self.assertIn({"type": "null"}, kinds)
        self.assertIn({"type": "array", "items": {"type": SPEC["arguments"]["service_ids"]["items"]}}, kinds)
        self.assertEqual(SPEC["arguments"]["service_ids"]["max_distinct"], 100)

    def test_embedded_values_and_integrity_inputs_have_distinct_roles(self):
        prepared = SPEC["prepared"]
        fields = prepared["direct"]
        self.assertEqual(set(fields), {"services.json", "districts.geojson", "units.geojson"})
        self.assertEqual(set(prepared["integrity_only"]),
                         {"rejected.json", "district_ids.tif", "units_metric.gpkg", "districts_metric.gpkg"})
        self.assertEqual(prepared["receipt"], "quality.json")
        population = SPEC["embedded"]["population"]
        self.assertEqual(population, {"file": "districts.geojson", "field": "population_2025",
                                      "year": int(RECIPE["population_year"]), "age": "ALL"})
        self.assertIn(population["field"], fields[population["file"]])
        self.assertEqual(SPEC["embedded"]["district_assignment"],
                         {"file": "units.geojson", "field": "district_id", "predicate": "within"})
        self.assertIn("district_id", fields["units.geojson"])
        self.assertIn("service_ids", fields["units.geojson"])
        self.assertIn("id", fields["services.json"])
        for result in evidence("native-verified")["results"].values():
            self.assertEqual(set(result["quality"]["datasets"]), set(fields) | set(prepared["integrity_only"]))
            self.assertEqual(result["artifacts"], SPEC["artifacts"])

    def test_both_selections_match_native_protocol_and_host_records(self):
        protocol = evidence("mcp-verified")
        self.assertEqual(protocol["status"], "passed")
        self.assertFalse(protocol["failures"])
        self.assertIn(SPEC["operation"], protocol["tools_exercised"])
        native = evidence("native-verified")
        review = evidence("data-prepared")
        windows = evidence("windows-client")
        hosts = evidence("agent-observations")
        for record in (native, review, windows):
            self.assertEqual(record["snapshot"], LOCK["snapshot"])
        self.assertEqual(set(SPEC["reviewed_selections"]), {"library", "health"})
        for label, item in SPEC["reviewed_selections"].items():
            key = str(item["service_id"])
            result = native["results"][key]
            self.assertEqual(result["selected_services"], {key: item["name"]})
            self.assertEqual(result["selected_service_ids"], [item["service_id"]])
            sha = hashlib.sha256((CASE / f"evidence/districts-{label}-20261216.csv").read_bytes()).hexdigest()
            self.assertEqual(windows["tables"][label]["sha256"], sha)
            self.assertEqual(review["reconciliation"]["selections"][label]["native_and_mcp_csv_sha256"], sha)
            [pair] = [p for p in hosts["artifact_comparisons"] if p["service_id"] == item["service_id"]]
            for host in ("codex", "hermes"):
                self.assertEqual(pair["agents"][host]["csv_sha256"], sha)
        self.assertFalse(review["archived_answers"]["hermes"]["library_positive_order_matches"])
        register = read(ROOT / "registry/product-qualification.json")
        [capability] = [c for c in register["capabilities"] if SPEC["case_id"] in c["initial_cases"]]
        self.assertEqual(SPEC["limits"]["product_qualified"], capability["product_qualified"])
        self.assertEqual(SPEC["limits"], {"agent_claims": "review_required", "community_review": "pending",
                                         "calibrated_demand": False, "product_qualified": False})

    def test_replay_binds_the_contract_and_keeps_control_selections_separate(self):
        replay = evidence("operation-replay")
        path = CASE / "operations/inventory_by_district.json"
        self.assertEqual(replay["sha256"]["contract"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(replay["snapshot"], LOCK["snapshot"])
        self.assertEqual(replay["license"], SPEC["archive"]["license"])
        self.assertIs(replay["product_qualified"], False)
        self.assertEqual(replay["new_model_sessions"], 0)
        rows = {r["label"]: r for r in replay["service_id_tests"]}
        self.assertEqual(len(rows), len(replay["service_id_tests"]))
        previous = evidence("data-prepared")["reconciliation"]["selections"]
        for label in ("library", "health", "all"):
            self.assertEqual(rows[label]["csv_sha256"], previous[label]["native_and_mcp_csv_sha256"])
        for label, sent in (("all", []), ("omitted", "omitted"), ("null", None)):
            self.assertEqual(rows[label]["service_ids_sent"], sent)
            self.assertEqual(rows[label]["service_ids"], [])
            self.assertEqual(rows[label]["csv_sha256"], rows["all"]["csv_sha256"])
            self.assertEqual((rows[label]["selected"], rows[label]["unmatched"]), (12423, 26))
        self.assertEqual(rows["union"]["service_ids_sent"], [813, 703, 813])
        self.assertEqual(rows["union"]["service_ids"], [703, 813])
        self.assertEqual(rows["union"]["selected"], 69)
        limit = SPEC["arguments"]["service_ids"]["max_distinct"]
        self.assertEqual(replay["distinct_id_limit"], {"accepted": limit, "submitted_with_duplicate": limit + 1,
                                                       "rejected_distinct": limit + 1})


class InventoryPreview(unittest.TestCase):
    ready = {"case": ADMITTED["id"], "municipality": RECIPE["municipality"], "inputs": "verified",
             "snapshot": LOCK["snapshot"], "prepared": True}

    def test_only_the_two_explicit_service_calls_are_proposed(self):
        for label, number in (("library", 813), ("health", 703)):
            result = plan(self.ready, label, "trial-1")
            self.assertIs(result["executed"], False)
            self.assertEqual(result["proposed_call"], {"name": "inventory_by_district",
                             "arguments": {"service_ids": [number], "run_id": "trial-1"}})

    def test_incomplete_or_different_workspaces_do_not_get_an_inventory_call(self):
        base = {k: self.ready[k] for k in ("case", "municipality")}
        for status, action in (
            (dict(base, inputs="missing", prepared=False), "restore_locked_snapshot"),
            (dict(base, inputs="invalid", prepared=False), "inspect_invalid_sources"),
            (dict(self.ready, prepared=False, blocker="Prepared asset changed"), "check_blocker_and_prepare"),
            (dict(self.ready, snapshot="other"), "review_other_snapshot"),
        ):
            result = plan(status, "health", "trial")
            self.assertEqual(result["next"], action)
            self.assertNotIn("proposed_call", result)

    def test_malformed_or_conflicting_reports_and_unreviewed_selections_fail(self):
        for change in ({"case": "other"}, {"municipality": {"name": "Helsinki"}}, {"prepared": 1},
                       {"inputs": "verified", "snapshot": None}, {"inputs": "invalid"},
                       {"inputs": "unknown"}, {"blocker": "failed"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan(dict(self.ready, **change), "library", "example")
        for name in ("", "../outside", "_first", "a" * 49):
            with self.assertRaises(ValueError):
                plan(self.ready, "library", name)
        with self.assertRaises(ValueError):
            plan(self.ready, "all", "example")
