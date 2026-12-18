# tools/check_gateway_families.py
"""Gateway family probe – resources, templates, prompts (not tool matrix)."""
from __future__ import annotations
import argparse, asyncio, hashlib, json, re, sys, tempfile, urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_unified as base

GROUPS = ["municipal", "walking", "vegetation", "sumo", "swmm"]
CATALOG: dict[str, dict] = {
    "municipal": {
        "prompts": {
            "justify_crs_selection": ["dst_crs"],
            "justify_resampling_method": ["method"],
            "justify_query_extent": ["geometry", "purpose"],
            "municipal_inventory_task": ["service_query"],
        },
        "resources": [
            "urban://helsinki/recipe", "urban://helsinki/quality",
        ],
        "templates": [
            "catalog://workspace/all/{subpath}", "catalog://workspace/by-crs/{epsg}",
            "catalog://workspace/raster/{subpath}", "catalog://workspace/summary/{_dummy}",
            "catalog://workspace/vector/{subpath}", "query://result/{query_id}",
            "reference://compression/available/{kind}", "reference://crs/common/{coverage}",
            "reference://glossary/geospatial/{term}", "reference://resampling/available/{category}",
            "reference://resampling/guide/{method}", "metadata://{file}/format",
            "metadata://{file}/raster", "metadata://{file}/vector",
            "metadata://{file}/bands/{_dummy}", "metadata://{file}/statistics",
        ],
    },
    "walking": {
        "prompts": {
            "municipal_walking_review": ["city"],
        },
        "resources": ["walking://case"],
        "templates": [
            "walking://{city}/manifest", "walking://{city}/graph",
        ],
    },
    "vegetation": {
        "prompts": {
            "justify_crs_selection": ["dst_crs"],
            "justify_resampling_method": ["method"],
            "justify_query_extent": ["geometry", "purpose"],
            "municipal_vegetation_review": ["city"],
        },
        "resources": ["vegetation://case"],
        "templates": [
            "catalog://workspace/all/{subpath}", "catalog://workspace/by-crs/{epsg}",
            "catalog://workspace/raster/{subpath}", "catalog://workspace/summary/{_dummy}",
            "catalog://workspace/vector/{subpath}", "query://result/{query_id}",
            "reference://compression/available/{kind}", "reference://crs/common/{coverage}",
            "reference://glossary/geospatial/{term}", "reference://resampling/available/{category}",
            "reference://resampling/guide/{method}", "metadata://{file}/format",
            "metadata://{file}/raster", "metadata://{file}/vector",
            "metadata://{file}/bands/{_dummy}", "metadata://{file}/statistics",
            "vegetation://{city}/manifest", "vegetation://{city}/quality",
        ],
    },
    "sumo": {
        "prompts": {"municipal_sumo_review": ["city"]},
        "resources": ["sumo://case"],
        "templates": ["sumo://{city}/manifest", "sumo://{city}/quality"],
    },
    "swmm": {
        "prompts": {"municipal_drainage_review": ["city"]},
        "resources": [
            "pyswmm://models", "pyswmm://runtime/status",
        ],
        "templates": [
            "pyswmm://runs/{run_id}/summary", "pyswmm://sessions/{session_id}/status",
            "pyswmm://tasks/{task_id}/status", "pyswmm://runs/{run_id}/report",
            "pyswmm://runs/{run_id}/output", "swmm://cities/{city}/quality",
        ],
    },
}

GDAL_TEMPLATES = [
    "catalog://workspace/all/{subpath}", "catalog://workspace/by-crs/{epsg}",
    "catalog://workspace/raster/{subpath}", "catalog://workspace/summary/{_dummy}",
    "catalog://workspace/vector/{subpath}", "query://result/{query_id}",
    "reference://compression/available/{kind}", "reference://crs/common/{coverage}",
    "reference://glossary/geospatial/{term}", "reference://resampling/available/{category}",
    "reference://resampling/guide/{method}", "metadata://{file}/format",
    "metadata://{file}/raster", "metadata://{file}/vector",
    "metadata://{file}/bands/{_dummy}", "metadata://{file}/statistics",
]

PROMPT_ARGS: dict[str, dict] = {
    "justify_crs_selection": {"dst_crs": "EPSG:3067"},
    "justify_resampling_method": {"method": "nearest"},
    "justify_query_extent": {"geometry": "[24.9,60.15,24.98,60.2]", "purpose": "Inspect municipal subset"},
    "municipal_inventory_task": {"service_query": "libraries"},
    "municipal_walking_review": {"city": "amsterdam"},
    "municipal_vegetation_review": {"city": "helsinki"},
    "municipal_sumo_review": {"city": "bologna"},
    "municipal_drainage_review": {"city": "odense"},
}

VEGE_GDAL_PROMPTS = {"justify_crs_selection", "justify_resampling_method", "justify_query_extent"}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _save(work: Path, serial: int, raw: bytes) -> str:
    p = work / f"rpc_{serial:04d}.json"
    p.write_bytes(raw)
    return _sha(raw)


async def _rpc_save(client: base.Client, work: Path, method: str, params: dict) -> tuple[dict, str]:
    client.serial += 1
    sid = client.serial
    msg = base.gateway.encode({"jsonrpc": "2.0", "id": sid, "method": method, "params": params})
    client.process.stdin.write(msg)
    await client.process.stdin.drain()
    raw = await asyncio.wait_for(client.process.stdout.readline(), 120)
    digest = _save(work, sid, raw)
    resp = json.loads(raw)
    if not isinstance(resp, dict):
        raise ValueError("response must be a dict")
    if resp.get("jsonrpc") != "2.0":
        raise ValueError("jsonrpc must be '2.0'")
    if type(resp.get("id")) is not int or type(sid) is bool or resp.get("id") != sid:
        raise ValueError("response id must be exact int matching sid")
    return resp, digest


def _ok(resp: dict) -> bool:
    if not isinstance(resp, dict):
        return False
    if resp.get("error") or resp.get("isError"):
        return False
    result = resp.get("result")
    if not isinstance(result, dict):
        return False
    contents = result.get("contents")
    messages = result.get("messages")
    for candidate in (contents, messages):
        if isinstance(candidate, list) and len(candidate) > 0 and all(isinstance(i, dict) for i in candidate):
            return True
    return False


def _rejection_code(resp: dict) -> int | None:
    err = resp.get("error")
    if err:
        return err.get("code")
    return None


def _expand_template(tpl: str, group: str, query_id: str, run_id: str,
                     session_id: str, task_id: str, prefix: str) -> str:
    vec = "/data/prepared/helsinki/zones.geojson" if group == "vegetation" else "/data/prepared/units.geojson"
    raster = "/data/prepared/helsinki/landcover.tif" if group == "vegetation" else "/data/prepared/district_ids.tif"
    city_map = {"walking": "amsterdam", "vegetation": "helsinki", "sumo": "bologna", "swmm": "odense"}
    city = city_map.get(group, "helsinki")
    file_vec = urllib.parse.quote(vec, safe="")
    file_ras = urllib.parse.quote(raster, safe="")
    t = tpl
    is_vec = "/format" in t or "/vector" in t
    file_enc = file_vec if is_vec else file_ras
    subs = {
        "{subpath}": "prepared", "{epsg}": "3067", "{_dummy}": "current",
        "{kind}": "all", "{coverage}": "all", "{term}": "all",
        "{category}": "all", "{method}": "nearest",
        "{file}": file_enc, "{query_id}": query_id,
        "{run_id}": run_id, "{session_id}": session_id,
        "{task_id}": task_id, "{city}": city,
    }
    for ph, val in subs.items():
        t = t.replace(ph, val)
    return t


async def _get_query_id(client: base.Client, work: Path, group: str) -> str:
    prefix = "vegetation_" if group == "vegetation" else ""
    vec = "/data/prepared/helsinki/zones.geojson" if group == "vegetation" else "/data/prepared/units.geojson"
    q = {"geometry": [24.90, 60.15, 24.98, 60.20], "purpose": "Inspect central Helsinki in a bounded WGS84 window"}
    reason = {
        "intent": "Inspect municipal data on a published grid.",
        "alternatives": [], "confidence": "high",
        "choice": {"method": "Bounding box",
                   "rationale": "Use a bounded window for inspection of published features.",
                   "tradeoffs": "A small sample does not cover a whole municipality."},
    }
    await client(prefix + "store_justification", tool_name="vector_query", domain="spatial_query",
                 prompt_name="justify_query_extent", prompt_args=q, justification=reason)
    result = await client(prefix + "vector_query", uri=vec, output="/data/query.geojson", **q)
    return result["metadata"]["id"]


async def probe_group(group: str) -> Path:
    base.CHECKS.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="families-" + group + "-", dir=base.CHECKS))
    base.provision(group, work)
    rows: list[dict] = []

    with (work / "stderr.log").open("wb") as log:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-B", base.__file__, "--serve", work.name, cwd=base.ROOT,
            stdin=-1, stdout=-1, stderr=log, limit=64 * 1024 * 1024)
        client = base.Client(proc, work)
        try:
            await client.rpc("initialize",
                             protocolVersion=base.gateway.VERSION,
                             clientInfo={"name": "check", "version": "1"},
                             capabilities={})
            await client.rpc("notifications/initialized")

            # Negative probes first
            neg_prompt, neg_dig = await _rpc_save(client, work, "prompts/get",
                                                  {"name": "__unknown_prompt__", "arguments": {}})
            neg_res, neg_res_dig = await _rpc_save(client, work, "resources/read",
                                                   {"uri": "unknown://does/not/exist"})
            neg_p_code = _rejection_code(neg_prompt)
            neg_r_code = _rejection_code(neg_res)
            rows.append({"method": "prompts/get", "name": "__unknown_prompt__",
                         "file": f"rpc_{client.serial - 1:04d}.json",
                         "sha256": neg_dig, "success": False,
                         "rejection_code": neg_p_code})
            rows.append({"method": "resources/read", "name": "unknown://does/not/exist",
                         "file": f"rpc_{client.serial:04d}.json",
                         "sha256": neg_res_dig, "success": False,
                         "rejection_code": neg_r_code})

            # Prerequisites
            if group == "municipal":
                await client("harvest_municipal_sources", mode="snapshot")
                await client("prepare_municipal_data")
            elif group == "walking":
                await client("harvest_walking_data", city="amsterdam", mode="snapshot")
                await client("walking_graph_info", city="amsterdam")
            elif group == "vegetation":
                await client("harvest_vegetation_data", city="helsinki", mode="snapshot")
                await client("prepare_vegetation_data", city="helsinki")
            elif group == "sumo":
                await client("harvest_sumo_data", city="bologna", mode="snapshot")
                await client("prepare_sumo_case", city="bologna")
            elif group == "swmm":
                await client("harvest_swmm_data", city="odense", mode="snapshot")
                await client("prepare_swmm_case", city="odense")

            # Lists
            pl_resp, _ = await _rpc_save(client, work, "prompts/list", {})
            rl_resp, _ = await _rpc_save(client, work, "resources/list", {})
            tl_resp, _ = await _rpc_save(client, work, "resources/templates/list", {})

            listed_prompts = [p["name"] for p in (pl_resp.get("result") or {}).get("prompts", [])]
            listed_resources = [r["uri"] for r in (rl_resp.get("result") or {}).get("resources", [])]
            listed_templates = [t["uriTemplate"] for t in (tl_resp.get("result") or {}).get("resourceTemplates", [])]

            if type(neg_p_code) is not int or neg_p_code != -32602:
                raise ValueError(f"neg_p_code must be -32602")
            if type(neg_r_code) is not int or neg_r_code != -32602:
                raise ValueError(f"neg_r_code must be -32602")
            validate_listings(listed_prompts, listed_resources, listed_templates)

            originals = list(CATALOG[group]["prompts"].keys())
            advertised = _catalog_prompts(group)

            if group in ("municipal", "vegetation"):
                query_id = await _get_query_id(client, work, group)
            else:
                query_id = ""

            # --- prompts/get ---
            for original, adv in zip(originals, advertised, strict=True):
                args = PROMPT_ARGS.get(original, {})
                resp, sha = await _rpc_save(
                    client, work, "prompts/get", {"name": adv, "arguments": args}
                )
                fname = f"rpc_{client.serial:04d}.json"
                ok = _ok(resp) and bool((resp.get("result") or {}).get("messages"))
                rows.append({"method": "prompts/get", "name": adv,
                             "file": fname, "sha256": sha, "success": ok})

            # --- resources/read static ---
            for uri in CATALOG[group]["resources"]:
                resp, sha = await _rpc_save(
                    client, work, "resources/read", {"uri": uri}
                )
                fname = f"rpc_{client.serial:04d}.json"
                ok = _ok(resp) and bool((resp.get("result") or {}).get("contents"))
                rows.append({"method": "resources/read", "name": uri,
                             "file": fname, "sha256": sha, "success": ok})

            # --- templates ---
            raw_templates = CATALOG[group]["templates"]

            if group == "swmm":
                run_id = (await client("simulation_run", input_path="odense/inspection.inp"))["run_id"]
                ordinary = [t for t in raw_templates
                            if "{session_id}" not in t and "{task_id}" not in t]
                session_tpls = [t for t in raw_templates if "{session_id}" in t]
                task_tpls = [t for t in raw_templates if "{task_id}" in t]

                for tpl in ordinary:
                    expanded = _expand_template(tpl, group, query_id, run_id, "", "", "")
                    pub_name = _tpl_name(tpl, group)
                    if pub_name != tpl:
                        expanded = f"vegetation-{expanded}"
                    resp, sha = await _rpc_save(
                        client, work, "resources/read", {"uri": expanded}
                    )
                    fname = f"rpc_{client.serial:04d}.json"
                    ok = _ok(resp) and bool((resp.get("result") or {}).get("contents"))
                    rows.append({"method": "resources/read", "name": pub_name,
                                 "file": fname, "sha256": sha, "success": ok})

                session_id = ""
                try:
                    session_id = (await client("simulation_create",
                                               input_path="odense/inspection.inp"))["session_id"]
                    await client("simulation_start", session_id=session_id)
                    for tpl in session_tpls:
                        expanded = _expand_template(tpl, group, query_id, run_id, session_id, "", "")
                        pub_name = _tpl_name(tpl, group)
                        resp, sha = await _rpc_save(
                            client, work, "resources/read", {"uri": expanded}
                        )
                        fname = f"rpc_{client.serial:04d}.json"
                        ok = _ok(resp) and bool((resp.get("result") or {}).get("contents"))
                        rows.append({"method": "resources/read", "name": pub_name,
                                     "file": fname, "sha256": sha, "success": ok})
                finally:
                    if session_id:
                        await client("simulation_stop", session_id=session_id)
                        await client("simulation_close", session_id=session_id)

                task_id = ""
                try:
                    task_id = (await client("simulation_run_start",
                                            input_path="odense/baseline.inp"))["task_id"]
                    for tpl in task_tpls:
                        expanded = _expand_template(tpl, group, query_id, run_id, "", task_id, "")
                        pub_name = _tpl_name(tpl, group)
                        resp, sha = await _rpc_save(
                            client, work, "resources/read", {"uri": expanded}
                        )
                        fname = f"rpc_{client.serial:04d}.json"
                        ok = _ok(resp) and bool((resp.get("result") or {}).get("contents"))
                        rows.append({"method": "resources/read", "name": pub_name,
                                     "file": fname, "sha256": sha, "success": ok})
                finally:
                    if task_id:
                        await client("simulation_task_cancel", task_id=task_id)
            else:
                for tpl in raw_templates:
                    expanded = _expand_template(tpl, group, query_id, "", "", "", "")
                    pub_name = _tpl_name(tpl, group)
                    if pub_name != tpl:
                        expanded = f"vegetation-{expanded}"
                    resp, sha = await _rpc_save(
                        client, work, "resources/read", {"uri": expanded}
                    )
                    fname = f"rpc_{client.serial:04d}.json"
                    ok = _ok(resp) and bool((resp.get("result") or {}).get("contents"))
                    rows.append({"method": "resources/read", "name": pub_name,
                                 "file": fname, "sha256": sha, "success": ok})

            families_data = {
                "group": group,
                "rows": rows,
                "listings": {
                    fn: _sha((work / fn).read_bytes())
                    for fn in ("rpc_0007.json", "rpc_0008.json", "rpc_0009.json")
                },
            }
            (work / "families.json").write_bytes(
                json.dumps(families_data, ensure_ascii=False).encode()
            )

        finally:
            proc.stdin.close()
            await asyncio.wait_for(proc.wait(), 30)
    return work


def _catalog_prompts(group: str) -> list[str]:
    prompts = CATALOG[group]["prompts"]
    result = []
    for original in prompts:
        if group == "vegetation" and original in VEGE_GDAL_PROMPTS:
            result.append(f"vegetation_{original}")
        else:
            result.append(original)
    return result


def _tpl_name(tpl: str, group: str) -> str:
    if group == "vegetation" and tpl in GDAL_TEMPLATES:
        return f"vegetation-{tpl}"
    return tpl


def validate_listings(
    listed_prompts: list[str],
    listed_resources: list[str],
    listed_templates: list[str],
) -> None:
    def _check(label: str, listed: list[str], expected: list[str], count: int) -> None:
        if len(listed) != len(set(listed)):
            raise ValueError(f"{label}: duplicates in listed")
        if len(expected) != len(set(expected)):
            raise ValueError(f"{label}: duplicates in expected")
        listed_set = set(listed)
        expected_set = set(expected)
        missing = expected_set - listed_set
        extra = listed_set - expected_set
        if missing or extra:
            raise ValueError(f"{label}: drift missing={missing} extra={extra}")
        if len(listed) != count:
            raise ValueError(f"{label}: expected {count} got {len(listed)}")

    all_prompts: list[str] = []
    all_resources: list[str] = []
    all_templates: list[str] = []
    for g in GROUPS:
        all_prompts.extend(_catalog_prompts(g))
        all_resources.extend(CATALOG[g]["resources"])
        all_templates.extend(_tpl_name(t, g) for t in CATALOG[g]["templates"])

    _check("prompts", listed_prompts, all_prompts, 11)
    _check("resources", listed_resources, all_resources, 7)
    _check("templates", listed_templates, all_templates, 44)


def verify(work: Path) -> str:
    base_checks = base.CHECKS.resolve()
    if work.is_symlink():
        raise ValueError("work must not be a symlink")
    work = work.resolve()
    if work.parent != base_checks:
        raise ValueError("work not immediately under base.CHECKS")
    if work.is_symlink() or not work.is_dir():
        raise ValueError("work must be a real directory")

    fam_path = work / "families.json"
    if not fam_path.is_file() or fam_path.is_symlink():
        raise ValueError("families.json missing or not a regular file")

    raw_fam = fam_path.read_bytes()
    try:
        fam = json.loads(raw_fam)
    except Exception:
        raise ValueError("families.json is not valid JSON")

    if not isinstance(fam, dict) or set(fam.keys()) != {"group", "rows", "listings"}:
        raise ValueError("families.json wrong keys")

    group = fam["group"]
    if group not in GROUPS:
        raise ValueError("group not in GROUPS")

    rows = fam["rows"]
    listings = fam["listings"]

    if not isinstance(rows, list):
        raise ValueError("rows must be a list")
    if not isinstance(listings, dict):
        raise ValueError("listings must be a dict")

    # Validate listings filenames and structure
    expected_listing_files = {"rpc_0007.json", "rpc_0008.json", "rpc_0009.json"}
    if set(listings.keys()) != expected_listing_files:
        raise ValueError("listings keys must be exactly rpc_0007.json rpc_0008.json rpc_0009.json")

    _listing_number = {"rpc_0007.json": 7, "rpc_0008.json": 8, "rpc_0009.json": 9}
    listing_results = {}
    for lfile, expected_sha in listings.items():
        lpath = work / lfile
        if not lpath.is_file() or lpath.is_symlink():
            raise ValueError("listing file not regular file")
        raw = lpath.read_bytes()
        actual_sha = _sha(raw)
        if actual_sha != expected_sha:
            raise ValueError("listing file sha256 mismatch")
        try:
            doc = json.loads(raw)
        except Exception:
            raise ValueError("listing file not valid JSON")
        if doc.get("jsonrpc") != "2.0":
            raise ValueError("jsonrpc must be 2.0")
        fnum = _listing_number[lfile]
        if not isinstance(doc.get("id"), int) or doc.get("id") != fnum:
            raise ValueError("response id must equal file number")
        if not isinstance(doc.get("result"), dict):
            raise ValueError("listing result must be a dict")
        has_result = "result" in doc
        has_error = "error" in doc
        if has_result == has_error:
            raise ValueError("response must have exactly one of result or error")
        if not has_result:
            raise ValueError("listing response must be success")
        listing_results[lfile] = doc["result"]

    # Extract listing arrays
    r7 = listing_results["rpc_0007.json"]
    r8 = listing_results["rpc_0008.json"]
    r9 = listing_results["rpc_0009.json"]

    if not isinstance(r7.get("prompts"), list):
        raise ValueError("rpc_0007 result.prompts must be a list")
    if not isinstance(r8.get("resources"), list):
        raise ValueError("rpc_0008 result.resources must be a list")
    if not isinstance(r9.get("resourceTemplates"), list):
        raise ValueError("rpc_0009 result.resourceTemplates must be a list")

    for item in r7["prompts"]:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item.get("name"):
            raise ValueError("malformed item in prompts array")
    prompt_names = [p["name"] for p in r7["prompts"]]
    for item in r8["resources"]:
        if not isinstance(item, dict) or not isinstance(item.get("uri"), str) or not item.get("uri"):
            raise ValueError("malformed item in resources array")
    static_uris = [r["uri"] for r in r8["resources"]]
    for item in r9["resourceTemplates"]:
        if not isinstance(item, dict) or not isinstance(item.get("uriTemplate"), str) or not item.get("uriTemplate"):
            raise ValueError("malformed item in resourceTemplates array")
    template_uris = [t["uriTemplate"] for t in r9["resourceTemplates"]]

    validate_listings(prompt_names, static_uris, template_uris)

    # Validate rows
    _file_re = re.compile(r"rpc_[0-9]{4}[.]json$")
    neg_expected = [
        ("prompts/get", "__unknown_prompt__", "rpc_0003.json"),
        ("resources/read", "unknown://does/not/exist", "rpc_0004.json"),
    ]
    static_uris = CATALOG[group]["resources"]
    template_uris = [_tpl_name(t, group) for t in CATALOG[group]["templates"]]

    catalog_methods_names = (
        [("prompts/get", n) for n in _catalog_prompts(group)]
        + [("resources/read", u) for u in static_uris]
        + [("resources/read", u) for u in template_uris]
    )
    expected_pos_set = set(catalog_methods_names)
    if len(expected_pos_set) != len(catalog_methods_names):
        raise ValueError("duplicate entries in expected positive set")

    row_keys = {"method", "name", "file", "sha256", "success"}
    neg_keys = row_keys | {"rejection_code"}

    seen_pos = set()
    pos_ids = []
    neg_index = 0

    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("row must be a dict")
        is_neg = i < 2
        expected_keys = neg_keys if is_neg else row_keys
        if set(row.keys()) != expected_keys:
            raise ValueError("row has wrong keys")
        fname = row["file"]
        if not _file_re.fullmatch(fname):
            raise ValueError("file name does not match rpc_[0-9]{4}.json")
        fpath = work / fname
        if not fpath.is_file() or fpath.is_symlink():
            raise ValueError("row file not regular file")
        raw = fpath.read_bytes()
        actual_sha = _sha(raw)
        if actual_sha != row["sha256"]:
            raise ValueError("row sha256 mismatch")
        try:
            doc = json.loads(raw)
        except Exception:
            raise ValueError("row file not valid JSON")
        if doc.get("jsonrpc") != "2.0":
            raise ValueError("row jsonrpc must be 2.0")
        has_result = "result" in doc
        has_error = "error" in doc
        if has_result == has_error:
            raise ValueError("row response must have exactly one of result or error")
        if type(doc.get("id")) is not int or doc.get("id") != int(fname[4:8]):
            raise ValueError("reply id must be int matching filename")
        if is_neg:
            em, en, ef = neg_expected[neg_index]
            neg_index += 1
            if row["method"] != em or row["name"] != en or row["file"] != ef:
                raise ValueError("negative row identity mismatch")
            if row["success"] is not False:
                raise ValueError("negative row success must be false")
            if not isinstance(row["rejection_code"], int) or row["rejection_code"] != -32602:
                raise ValueError("rejection_code must be -32602")
            if not has_error:
                raise ValueError("negative row must have error")
            if not isinstance(doc.get("error"), dict):
                raise ValueError("negative row error must be a dict")
            if not isinstance(doc["error"].get("code"), int) or doc["error"].get("code") != -32602:
                raise ValueError("negative row error.code must be -32602")
        else:
            if row["success"] is not True:
                raise ValueError("positive row success must be true")
            if not has_result:
                raise ValueError("positive row must have result")
            fnum = int(fname[4:8])
            if doc.get("id") != fnum:
                raise ValueError("positive row id must equal file number")
            if fnum <= 9:
                raise ValueError("positive row id must be > 9")
            pos_ids.append(fnum)
            mn = (row["method"], row["name"])
            if mn in seen_pos:
                raise ValueError("duplicate positive row")
            seen_pos.add(mn)
            if mn not in expected_pos_set:
                raise ValueError("unexpected positive row method/name")
            method = row["method"]
            if method == "prompts/get":
                msgs = doc["result"].get("messages", [])
                if not msgs or not isinstance(msgs, list):
                    raise ValueError("prompts/get result.messages missing")
                txt = msgs[0].get("content", {}).get("text", "")
                if not isinstance(txt, str) or not txt.strip():
                    raise ValueError("prompts/get messages[0].content.text empty")
            elif method == "resources/read":
                conts = doc["result"].get("contents", [])
                if not conts or not isinstance(conts, list):
                    raise ValueError("resources/read result.contents missing")
                txt = conts[0].get("text", "")
                if not isinstance(txt, str) or not txt.strip():
                    raise ValueError("resources/read contents[0].text empty")
                uri_val = conts[0].get("uri", "")
                if not uri_val:
                    raise ValueError("resources/read contents[0].uri empty")
                name_val = row["name"]
                if name_val in static_uris:
                    if uri_val != name_val:
                        raise ValueError("static URI mismatch in contents")
                else:
                    if not isinstance(uri_val, str) or not uri_val or "{" in uri_val:
                        raise ValueError("resource URI does not match any template")
                    tpl = next((t for t in template_uris if _match_template(t, name_val)), None)
                    if tpl is None or not _match_template(name_val, uri_val):
                        raise ValueError("resource URI does not match any template")

    if pos_ids != sorted(set(pos_ids)) or any(x <= 0 for x in pos_ids):
        raise ValueError("positive row ids must be strictly increasing")
    if seen_pos != expected_pos_set:
        raise ValueError("positive rows do not cover full expected set")
    return group


def _match_template(template: str, uri: str) -> bool:
    import re as _re
    parts = _re.split(r"\{[^{}]+\}", template)
    escaped = [_re.escape(urllib.parse.unquote(p)) for p in parts]
    pattern = "(.+)".join(escaped)
    pattern = "^" + pattern + "$"
    m = _re.match(pattern, uri)
    if not m:
        return False
    return all(g for g in m.groups())


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", nargs=5, metavar="WORKSPACE")
    args = parser.parse_args()
    if args.verify:
        works = []
        for name in args.verify:
            if not re.fullmatch(r'[A-Za-z0-9._-]+', name) or name in (".", ".."):
                parser.error("invalid workspace name")
            works.append(base.CHECKS / name)
        seen_groups: dict[str, str] = {}
        all_ok = True
        for w in works:
            try:
                g = verify(w)
                if g in seen_groups:
                    print(f"FAIL duplicate group {g}", file=sys.stderr)
                    all_ok = False
                else:
                    seen_groups[g] = w.name
                    rp = json.loads((w / "families.json").read_bytes())
                    nr = len(rp["rows"])
                    nl = len(rp["listings"])
                    print(f"OK {w.name} group={g} rows={nr} listings={nl}")
            except Exception as exc:
                print(f"FAIL {w.name}: {exc}", file=sys.stderr)
                all_ok = False
        if set(seen_groups.keys()) != set(GROUPS):
            print("FAIL groups not exactly once each", file=sys.stderr)
            all_ok = False
        sys.exit(0 if all_ok else 1)
    else:
        async with asyncio.TaskGroup() as tg:
            tasks = {g: tg.create_task(probe_group(g)) for g in GROUPS}
        all_ok = True
        for g, t in tasks.items():
            w = t.result()
            try:
                verify(w)
                print(f"OK {w.name}")
            except Exception as exc:
                print(f"FAIL {w.name}: {exc}", file=sys.stderr)
                all_ok = False
        sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    asyncio.run(main())
