# tests/test_gateway_families.py
"""Regression tests for check_gateway_families without Docker or live network."""
import hashlib, json, sys, unittest
from pathlib import Path

TOOLS = Path(__file__).parent.parent / "tools"
sys.path.insert(0, str(TOOLS))


import check_gateway_families as cgf


class TestExpandTemplate(unittest.TestCase):
    def _exp(self, tpl, group="municipal", qid="QID", run="RID",
             sess="SID", task="TID", prefix=""):
        return cgf._expand_template(tpl, group, qid, run, sess, task, prefix)

    def test_subpath(self):
        uri = self._exp("catalog://workspace/all/{subpath}")
        self.assertIn("prepared", uri)
        self.assertNotIn("{subpath}", uri)

    def test_epsg(self):
        uri = self._exp("catalog://workspace/by-crs/{epsg}")
        self.assertIn("3067", uri)

    def test_query_id(self):
        uri = self._exp("query://result/{query_id}", qid="MYQID")
        self.assertIn("MYQID", uri)

    def test_run_id(self):
        uri = self._exp("pyswmm://runs/{run_id}/summary", group="swmm", run="R42")
        self.assertIn("R42", uri)

    def test_session_id(self):
        uri = self._exp("pyswmm://sessions/{session_id}/status", group="swmm", sess="S99")
        self.assertIn("S99", uri)

    def test_task_id(self):
        uri = self._exp("pyswmm://tasks/{task_id}/status", group="swmm", task="T77")
        self.assertIn("T77", uri)

    def test_city_walking(self):
        uri = self._exp("walking://{city}/manifest", group="walking")
        self.assertIn("amsterdam", uri)

    def test_city_vegetation(self):
        uri = self._exp("vegetation://{city}/manifest", group="vegetation")
        self.assertIn("helsinki", uri)

    def test_metadata_raster_file(self):
        uri = self._exp("metadata://{file}/raster", group="municipal")
        self.assertIn("district_ids", uri)
        self.assertNotIn("{file}", uri)

    def test_metadata_vector_file(self):
        uri = self._exp("metadata://{file}/vector", group="municipal")
        self.assertIn("units", uri)

    def test_vegetation_raster_file(self):
        uri = self._exp("metadata://{file}/raster", group="vegetation")
        self.assertIn("landcover", uri)

    def test_no_placeholders_remain(self):
        for tpl_list in [cgf.CATALOG["municipal"]["templates"],
                         cgf.CATALOG["swmm"]["templates"]]:
            for tpl in tpl_list:
                uri = self._exp(tpl, group="swmm", qid="Q", run="R", sess="S", task="T")
                self.assertNotIn("{", uri, msg=f"Placeholder left in {tpl}: {uri}")


class TestSha(unittest.TestCase):
    def test_known(self):
        data = b"hello"
        expected = hashlib.sha256(data).hexdigest()
        self.assertEqual(cgf._sha(data), expected)

    def test_empty(self):
        self.assertEqual(len(cgf._sha(b"")), 64)

    def test_different_data(self):
        self.assertNotEqual(cgf._sha(b"a"), cgf._sha(b"b"))


class TestOk(unittest.TestCase):
    def test_error_response(self):
        self.assertFalse(cgf._ok({"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "nf"}}))

    def test_empty_messages(self):
        self.assertFalse(cgf._ok({"result": {"messages": []}}))

    def test_none_messages(self):
        self.assertFalse(cgf._ok({"result": {"messages": None}}))

    def test_valid_messages(self):
        self.assertTrue(cgf._ok({"result": {"messages": [{"role": "user", "content": "x"}]}}))

    def test_valid_contents(self):
        self.assertTrue(cgf._ok({"result": {"contents": [{"uri": "u", "text": "t"}]}}))

    def test_missing_result(self):
        self.assertFalse(cgf._ok({"result": None}))


class TestRejectionCode(unittest.TestCase):
    def test_has_code(self):
        resp = {"error": {"code": -32601, "message": "Method not found"}}
        self.assertEqual(cgf._rejection_code(resp), -32601)

    def test_no_error(self):
        self.assertIsNone(cgf._rejection_code({"result": {}}))

    def test_error_no_code(self):
        self.assertIsNone(cgf._rejection_code({"error": {}}))


class TestCatalogStructure(unittest.TestCase):
    def test_all_groups_present(self):
        self.assertEqual(set(cgf.CATALOG.keys()), set(cgf.GROUPS))

    def test_each_group_has_keys(self):
        for g, spec in cgf.CATALOG.items():
            self.assertIn("prompts", spec, g)
            self.assertIn("resources", spec, g)
            self.assertIn("templates", spec, g)

    def test_no_duplicate_templates_within_group(self):
        for g, spec in cgf.CATALOG.items():
            tpls = spec["templates"]
            self.assertEqual(len(tpls), len(set(tpls)), f"Duplicates in {g} templates")

    def test_vegetation_gdal_prompts_prefixed(self):
        for pname in cgf.VEGE_GDAL_PROMPTS:
            self.assertIn(pname, cgf.CATALOG["vegetation"]["prompts"])

    def test_swmm_has_run_id_template(self):
        tpls = cgf.CATALOG["swmm"]["templates"]
        self.assertTrue(any("{run_id}" in t for t in tpls))

    def test_walking_city_template(self):
        tpls = cgf.CATALOG["walking"]["templates"]
        self.assertTrue(any("{city}" in t for t in tpls))

    def test_prompt_args_coverage(self):
        for g, spec in cgf.CATALOG.items():
            for pname in spec["prompts"]:
                self.assertIn(pname, cgf.PROMPT_ARGS, f"Missing PROMPT_ARGS for {pname}")

    def test_municipal_static_resources(self):
        uris = cgf.CATALOG["municipal"]["resources"]
        self.assertIn("urban://helsinki/recipe", uris)
        self.assertIn("urban://helsinki/quality", uris)


class TestStrictValidation(unittest.TestCase):

    # --- _ok unit tests ---

    def test_ok_none_input(self):
        self.assertFalse(cgf._ok(None))  # type: ignore[arg-type]

    def test_ok_missing_result(self):
        self.assertFalse(cgf._ok({}))

    def test_ok_null_result(self):
        self.assertFalse(cgf._ok({"result": None}))

    def test_ok_empty_contents(self):
        self.assertFalse(cgf._ok({"result": {"contents": []}}))

    def test_ok_null_contents(self):
        self.assertFalse(cgf._ok({"result": {"contents": None}}))

    def test_ok_non_list_contents(self):
        self.assertFalse(cgf._ok({"result": {"contents": "text"}}))

    def test_ok_contents_non_dicts(self):
        self.assertFalse(cgf._ok({"result": {"contents": ["string"]}}))

    def test_ok_error_field(self):
        self.assertFalse(cgf._ok({"result": {"contents": [{"x": 1}]},
                                   "error": {"code": -32600}}))

    def test_ok_isError_true(self):
        self.assertFalse(cgf._ok({"result": {"contents": [{"x": 1}]},
                                   "isError": True}))

    def test_ok_valid_contents(self):
        self.assertTrue(cgf._ok({"result": {"contents": [{"type": "text",
                                                           "text": "hi"}]}}))

    def test_ok_valid_messages(self):
        self.assertTrue(cgf._ok({"result": {"messages": [{"role": "user",
                                                           "content": {}}]}}))

    def test_ok_empty_messages_rejected(self):
        self.assertFalse(cgf._ok({"result": {"messages": []}}))

    def test_full_union_counts(self):
        all_p = {n for g in cgf.GROUPS for n in cgf._catalog_prompts(g)}
        all_r = {r for g in cgf.GROUPS for r in cgf.CATALOG[g]["resources"]}
        all_t = {cgf._tpl_name(t, g)
                 for g in cgf.GROUPS for t in cgf.CATALOG[g]["templates"]}
        self.assertEqual(len(all_p), 11)
        self.assertEqual(len(all_r), 7)
        self.assertEqual(len(all_t), 44)


class TestAliasesAndListings(unittest.TestCase):

    def test_vegetation_gdal_prompts_prefixed(self):
        advertised = cgf._catalog_prompts("vegetation")
        for orig in cgf.VEGE_GDAL_PROMPTS:
            self.assertIn(f"vegetation_{orig}", advertised,
                          f"vegetation_{orig} missing from vegetation prompts")

    def test_municipal_vegetation_review_no_prefix_in_vegetation(self):
        advertised = cgf._catalog_prompts("vegetation")
        self.assertIn("municipal_vegetation_review", advertised)
        self.assertNotIn("vegetation_municipal_vegetation_review", advertised)

    def test_total_prompt_count_11(self):
        total = sum(len(cgf._catalog_prompts(g)) for g in cgf.GROUPS)
        self.assertEqual(total, 11)

    def test_no_duplicates_in_any_group_prompts(self):
        for g in cgf.GROUPS:
            names = cgf._catalog_prompts(g)
            self.assertEqual(len(names), len(set(names)), f"duplicates in {g}")

    def test_gdal_template_prefixed(self):
        for tpl in cgf.GDAL_TEMPLATES:
            pub = cgf._tpl_name(tpl, "vegetation")
            self.assertTrue(pub.startswith("vegetation-"),
                            f"{tpl} should get vegetation- prefix")

    def test_non_gdal_vegetation_template_no_prefix(self):
        base_tpl = "vegetation://query/{query_id}"
        pub = cgf._tpl_name(base_tpl, "vegetation")
        self.assertEqual(pub, base_tpl)

    def test_validate_listings_passes_correct_data(self):
        all_prompts, all_resources, all_templates = [], [], []
        for g in cgf.GROUPS:
            all_prompts.extend(cgf._catalog_prompts(g))
            all_resources.extend(cgf.CATALOG[g]["resources"])
            all_templates.extend(cgf._tpl_name(t, g) for t in cgf.CATALOG[g]["templates"])
        # Should not raise
        cgf.validate_listings(all_prompts, all_resources, all_templates)

    def test_validate_listings_rejects_duplicates(self):
        all_prompts, all_resources, all_templates = [], [], []
        for g in cgf.GROUPS:
            all_prompts.extend(cgf._catalog_prompts(g))
            all_resources.extend(cgf.CATALOG[g]["resources"])
            all_templates.extend(cgf._tpl_name(t, g) for t in cgf.CATALOG[g]["templates"])
        with self.assertRaises(ValueError):
            cgf.validate_listings(all_prompts + [all_prompts[0]], all_resources, all_templates)

    def test_validate_listings_rejects_missing(self):
        all_prompts, all_resources, all_templates = [], [], []
        for g in cgf.GROUPS:
            all_prompts.extend(cgf._catalog_prompts(g))
            all_resources.extend(cgf.CATALOG[g]["resources"])
            all_templates.extend(cgf._tpl_name(t, g) for t in cgf.CATALOG[g]["templates"])
        with self.assertRaises(ValueError):
            cgf.validate_listings(all_prompts[:-1], all_resources, all_templates)

    def test_validate_listings_rejects_extra(self):
        all_prompts, all_resources, all_templates = [], [], []
        for g in cgf.GROUPS:
            all_prompts.extend(cgf._catalog_prompts(g))
            all_resources.extend(cgf.CATALOG[g]["resources"])
            all_templates.extend(cgf._tpl_name(t, g) for t in cgf.CATALOG[g]["templates"])
        with self.assertRaises(ValueError):
            cgf.validate_listings(all_prompts + ["ghost_prompt"], all_resources, all_templates)

    def test_resource_count_7(self):
        total = sum(len(cgf.CATALOG[g]["resources"]) for g in cgf.GROUPS)
        self.assertEqual(total, 7)

    def test_swmm_prompts_no_prefix(self):
        advertised = cgf._catalog_prompts("swmm")
        for name in advertised:
            self.assertFalse(name.startswith("vegetation_"), f"unexpected prefix on {name}")


from unittest.mock import patch
import tempfile


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _make_rpc(fnum: int, *, result=None, error=None) -> bytes:
    doc: dict = {"jsonrpc": "2.0", "id": fnum}
    if error is not None:
        doc["error"] = error
    else:
        doc["result"] = result if result is not None else {}
    return json.dumps(doc).encode()


def _write(path: Path, raw: bytes) -> str:
    path.write_bytes(raw)
    return _sha(raw)


def _build_valid_workspace(root: Path, group: str) -> Path:
    work = root / f"ws_{group}"
    work.mkdir()

    neg3_raw = _make_rpc(3, error={"code": -32602, "message": "unknown"})
    neg4_raw = _make_rpc(4, error={"code": -32602, "message": "unknown"})
    sha3 = _write(work / "rpc_0003.json", neg3_raw)
    sha4 = _write(work / "rpc_0004.json", neg4_raw)

    pnames = cgf._catalog_prompts(group)
    static_uris = cgf.CATALOG[group]["resources"]
    template_uris = [cgf._tpl_name(t, group) for t in cgf.CATALOG[group]["templates"]]

    rows = [
        {"method": "prompts/get", "name": "__unknown_prompt__", "file": "rpc_0003.json",
         "sha256": sha3, "success": False, "rejection_code": -32602},
        {"method": "resources/read", "name": "unknown://does/not/exist", "file": "rpc_0004.json",
         "sha256": sha4, "success": False, "rejection_code": -32602},
    ]

    fid = 10
    for pn in pnames:
        raw = _make_rpc(fid, result={"messages": [{"role": "user", "content": {"type": "text", "text": "hello"}}]})
        sha = _write(work / f"rpc_{fid:04d}.json", raw)
        rows.append({"method": "prompts/get", "name": pn, "file": f"rpc_{fid:04d}.json", "sha256": sha, "success": True})
        fid += 1

    for uri in static_uris:
        raw = _make_rpc(fid, result={"contents": [{"uri": uri, "text": "data"}]})
        sha = _write(work / f"rpc_{fid:04d}.json", raw)
        rows.append({"method": "resources/read", "name": uri, "file": f"rpc_{fid:04d}.json", "sha256": sha, "success": True})
        fid += 1

    for tpl in template_uris:
        # Create a concrete URI by replacing {placeholder} with a value
        import re
        concrete = re.sub(r"\{[^{}]+\}", "example", tpl)
        raw = _make_rpc(fid, result={"contents": [{"uri": concrete, "text": "data"}]})
        sha = _write(work / f"rpc_{fid:04d}.json", raw)
        rows.append({"method": "resources/read", "name": tpl, "file": f"rpc_{fid:04d}.json", "sha256": sha, "success": True})
        fid += 1

    pnames, static_uris, template_uris = [], [], []
    for g in cgf.GROUPS:
        pnames.extend(cgf._catalog_prompts(g))
        static_uris.extend(cgf.CATALOG[g]["resources"])
        template_uris.extend(cgf._tpl_name(t, g) for t in cgf.CATALOG[g]["templates"])
    r7_raw = _make_rpc(7, result={"prompts": [{"name": n} for n in pnames]})
    r8_raw = _make_rpc(8, result={"resources": [{"uri": u} for u in static_uris]})
    r9_raw = _make_rpc(9, result={"resourceTemplates": [{"uriTemplate": t} for t in template_uris]})
    sha7 = _write(work / "rpc_0007.json", r7_raw)
    sha8 = _write(work / "rpc_0008.json", r8_raw)
    sha9 = _write(work / "rpc_0009.json", r9_raw)

    fam = {"group": group, "rows": rows, "listings": {
        "rpc_0007.json": sha7, "rpc_0008.json": sha8, "rpc_0009.json": sha9}}
    (work / "families.json").write_bytes(json.dumps(fam).encode())
    return work


class TestVerify(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def _run(self, work: Path) -> str:
        with patch.object(cgf.base, "CHECKS", self.root):
            return cgf.verify(work)

    def test_valid_first_group(self):
        group = cgf.GROUPS[0]
        work = _build_valid_workspace(self.root, group)
        with patch.object(cgf.base, "CHECKS", self.root):
            result = cgf.verify(work)
        self.assertEqual(result, group)

    def test_symlink_rejected(self):
        group = cgf.GROUPS[0]
        real = _build_valid_workspace(self.root, group)
        link = self.root / "symlink_ws"
        try:
            link.symlink_to(real, target_is_directory=True)
        except OSError as _e:
            if (hasattr(_e, "winerror") and _e.winerror == 1314):
                self.skipTest("symlink privilege not available")
            raise
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(link)

    def test_nested_dir_rejected(self):
        group = cgf.GROUPS[0]
        real = _build_valid_workspace(self.root, group)
        nested = real / "sub"
        nested.mkdir()
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(nested)

    def test_missing_families_json(self):
        work = self.root / "empty_ws"
        work.mkdir()
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(work)

    def test_families_bad_json(self):
        work = self.root / "bad_ws"
        work.mkdir()
        (work / "families.json").write_bytes(b"not json")
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(work)

    def test_families_wrong_keys(self):
        work = self.root / "wk_ws"
        work.mkdir()
        (work / "families.json").write_bytes(json.dumps({"group": cgf.GROUPS[0]}).encode())
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(work)

    def test_invalid_group_name(self):
        work = self.root / "inv_ws"
        work.mkdir()
        (work / "families.json").write_bytes(json.dumps({"group": "FAKE", "rows": [], "listings": {}}).encode())
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(work)

    def test_listing_sha_mismatch(self):
        group = cgf.GROUPS[0]
        work = _build_valid_workspace(self.root, group)
        fam = json.loads((work / "families.json").read_bytes())
        fam["listings"]["rpc_0007.json"] = "a" * 64
        (work / "families.json").write_bytes(json.dumps(fam).encode())
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(work)

    def test_listing_file_missing(self):
        group = cgf.GROUPS[0]
        work = _build_valid_workspace(self.root, group)
        (work / "rpc_0007.json").unlink()
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(work)

    def test_negative_row_wrong_code(self):
        group = cgf.GROUPS[0]
        work = _build_valid_workspace(self.root, group)
        fam = json.loads((work / "families.json").read_bytes())
        fam["rows"][0]["rejection_code"] = -32600
        (work / "families.json").write_bytes(json.dumps(fam).encode())
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(work)

    def test_negative_row_success_true_rejected(self):
        group = cgf.GROUPS[0]
        work = _build_valid_workspace(self.root, group)
        fam = json.loads((work / "families.json").read_bytes())
        fam["rows"][0]["success"] = True
        (work / "families.json").write_bytes(json.dumps(fam).encode())
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(work)

    def test_positive_row_sha_mismatch(self):
        group = cgf.GROUPS[0]
        work = _build_valid_workspace(self.root, group)
        fam = json.loads((work / "families.json").read_bytes())
        fam["rows"][2]["sha256"] = "b" * 64
        (work / "families.json").write_bytes(json.dumps(fam).encode())
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(work)

    def test_duplicate_positive_row_rejected(self):
        group = cgf.GROUPS[0]
        work = _build_valid_workspace(self.root, group)
        fam = json.loads((work / "families.json").read_bytes())
        if len(fam["rows"]) > 3:
            dup = dict(fam["rows"][2])
            dup["file"] = fam["rows"][3]["file"]
            dup["sha256"] = fam["rows"][3]["sha256"]
            fam["rows"][3] = dup
            (work / "families.json").write_bytes(json.dumps(fam).encode())
            with patch.object(cgf.base, "CHECKS", self.root):
                with self.assertRaises(ValueError):
                    cgf.verify(work)

    def test_positive_empty_text_rejected(self):
        group = cgf.GROUPS[0]
        work = _build_valid_workspace(self.root, group)
        fam = json.loads((work / "families.json").read_bytes())
        row = next((r for r in fam["rows"] if r.get("success") and r["method"] == "prompts/get"), None)
        if row:
            bad_raw = _make_rpc(int(row["file"][4:8]),
                                result={"messages": [{"role": "user", "content": {"type": "text", "text": ""}}]})
            new_sha = _write(work / row["file"], bad_raw)
            row["sha256"] = new_sha
            (work / "families.json").write_bytes(json.dumps(fam).encode())
            with patch.object(cgf.base, "CHECKS", self.root):
                with self.assertRaises(ValueError):
                    cgf.verify(work)

    def test_listing_wrong_id_rejected(self):
        group = cgf.GROUPS[0]
        work = _build_valid_workspace(self.root, group)
        fam = json.loads((work / "families.json").read_bytes())
        pnames = cgf._catalog_prompts(group)
        bad_raw = _make_rpc(99, result={"prompts": [{"name": n} for n in pnames]})
        new_sha = _write(work / "rpc_0007.json", bad_raw)
        fam["listings"]["rpc_0007.json"] = new_sha
        (work / "families.json").write_bytes(json.dumps(fam).encode())
        with patch.object(cgf.base, "CHECKS", self.root):
            with self.assertRaises(ValueError):
                cgf.verify(work)


    def test_wrong_uri_in_resources_read(self):
        work = _build_valid_workspace(self.root, cgf.GROUPS[0])
        fam = json.loads((work / "families.json").read_bytes())
        row = next(r for r in fam["rows"] if r.get("success") is True and r.get("method") == "resources/read" and "{" in r.get("name", ""))
        doc = json.loads((work / row["file"]).read_bytes())
        doc["result"]["contents"][0]["uri"] = "unrelated://totally/different"
        digest = _write(work / row["file"], json.dumps(doc).encode())
        row["sha256"] = digest
        (work / "families.json").write_bytes(json.dumps(fam).encode())
        with self.assertRaises(ValueError):
            self._run(work)

    def test_negative_reply_id_wrong_int(self):
        work = _build_valid_workspace(self.root, cgf.GROUPS[0])
        fam = json.loads((work / "families.json").read_bytes())
        row = next(r for r in fam["rows"] if r.get("success") is False)
        doc = json.loads((work / row["file"]).read_bytes())
        correct_id = doc.get("id")
        doc["id"] = correct_id + 999
        digest = _write(work / row["file"], json.dumps(doc).encode())
        row["sha256"] = digest
        (work / "families.json").write_bytes(json.dumps(fam).encode())
        with self.assertRaises(ValueError):
            self._run(work)

    def test_positive_reply_id_float(self):
        work = _build_valid_workspace(self.root, cgf.GROUPS[0])
        fam = json.loads((work / "families.json").read_bytes())
        row = next(r for r in fam["rows"] if r.get("success") is True and r.get("method") != "resources/read")
        doc = json.loads((work / row["file"]).read_bytes())
        correct_id = doc.get("id")
        doc["id"] = float(correct_id)
        digest = _write(work / row["file"], json.dumps(doc).encode())
        row["sha256"] = digest
        (work / "families.json").write_bytes(json.dumps(fam).encode())
        with self.assertRaises(ValueError):
            self._run(work)


    def test_listing_float_id_fails(self):
        work = _build_valid_workspace(self.root, cgf.GROUPS[0])
        fam = json.loads((work / "families.json").read_bytes())
        lfile = next(iter(fam["listings"]))
        doc = json.loads((work / lfile).read_bytes())
        doc["id"] = float(doc["id"])
        digest = _write(work / lfile, json.dumps(doc).encode())
        fam["listings"][lfile] = digest
        (work / "families.json").write_bytes(json.dumps(fam).encode())
        with self.assertRaises(ValueError):
            self._run(work)

    def test_rejection_code_float_fails(self):
        work = _build_valid_workspace(self.root, cgf.GROUPS[0])
        fam = json.loads((work / "families.json").read_bytes())
        row = next(r for r in fam["rows"] if r.get("success") is False)
        row["rejection_code"] = float(row["rejection_code"])
        (work / "families.json").write_bytes(json.dumps(fam).encode())
        with self.assertRaises(ValueError):
            self._run(work)


if __name__ == "__main__":
    unittest.main()
