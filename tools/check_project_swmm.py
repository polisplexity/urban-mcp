"""Check an installed project launcher against the original EPA CLI on an invented SI model."""
import argparse
import asyncio
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile

MODEL = b"""[TITLE]
Synthetic inlet
[OPTIONS]
FLOW_UNITS CMS
INFILTRATION HORTON
FLOW_ROUTING DYNWAVE
START_DATE 08/01/2020
START_TIME 00:00:00
REPORT_START_DATE 08/01/2020
REPORT_START_TIME 00:00:00
END_DATE 08/01/2020
END_TIME 02:00:00
REPORT_STEP 00:05:00
WET_STEP 00:01:00
DRY_STEP 00:05:00
ROUTING_STEP 00:00:05
VARIABLE_STEP 0
THREADS 1
[EVAPORATION]
CONSTANT 0.0
[RAINGAGES]
RG VOLUME 0:15 1 TIMESERIES P
[SUBCATCHMENTS]
S1 RG N1 2 75 120 1 0
[SUBAREAS]
S1 0.015 0.15 1 5 25 OUTLET
[INFILTRATION]
S1 76.2 3.81 4 7 0
[JUNCTIONS]
N1 10 1.5 0 0 0
[OUTFALLS]
O1 9 FREE NO
[CONDUITS]
C1 N1 O1 100 0.013 0 0 0 0
[XSECTIONS]
C1 CIRCULAR 0.50 0 0 0 1
[TIMESERIES]
P FILE "rain.dat"
[REPORT]
INPUT NO
CONTROLS NO
SUBCATCHMENTS ALL
NODES ALL
LINKS ALL
"""
RAIN = b"""08/01/2020 00:00 0
08/01/2020 00:15 5
08/01/2020 00:30 12
08/01/2020 00:45 18
08/01/2020 01:00 5
08/01/2020 01:15 0
08/01/2020 01:30 0
08/01/2020 01:45 0
"""


def binding(project_id, study_sha256, inp=MODEL, rain=RAIN):
    return dict(schema_version=1, project_id=project_id, record_sha256=study_sha256,
                model_sha256=sha256(inp).hexdigest(), rain_sha256=sha256(rain).hexdigest(),
                model_source="Invented inlet and outfall", model_license="MIT", model_vintage="Synthetic",
                model_kind="synthetic", coordinate_frame="Local Cartesian", rain_source="Invented event",
                rain_license="MIT", rain_kind="synthetic", station="Synthetic RG", clock="UTC",
                units=dict(flow="CMS", length="m", rain="mm", rain_format="VOLUME"),
                change=dict(conduit="C1", diameter_m=0.25))


ORACLE = """
import json, subprocess, sys, tempfile
from pathlib import Path
from swmm_api import read_rpt_file
from pyswmm import Output
from swmm.toolkit.shared_enum import SystemAttribute

model, rain = json.load(sys.stdin)
results = {}
for key, diameter in [('baseline', '0.50'), ('changed', '0.25')]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path / 'model.inp').write_bytes(model.replace('CIRCULAR 0.50', 'CIRCULAR ' + diameter).encode())
        (path / 'rain.dat').write_bytes(rain.encode())
        subprocess.run(['runswmm', 'model.inp', 'model.rpt', 'model.out'], cwd=path, check=True,
                       stdout=subprocess.DEVNULL, timeout=30)
        r = read_rpt_file(path / 'model.rpt', encoding='cp1252')
        with Output(str(path / 'model.out')) as output:
            series = {t.isoformat(): value for t, value in output.system_series(SystemAttribute.OUTFALL_FLOWS).items()}
            rates = {t.isoformat(): value for t, value in output.system_series(SystemAttribute.RAINFALL).items()}
        table = r.node_flooding_summary
        nodes = {}
        for node, row in r.node_depth_summary.iterrows():
            listed = table is not None and node in table.index
            nodes[node] = dict(listed_flooding=listed, max_depth_m=row['Maximum_Depth_Meters'],
                               flood_volume_m3=table.at[node,'Total_Flood_Volume_10^6 ltr']*1000 if listed else 0,
                               peak_flood_rate_m3_s=table.at[node,'Maximum_Rate_CMS'] if listed else 0,
                               hours_flooded=table.at[node,'Hours_Flooded'] if listed else 0)
        outfalls = {n:dict(total_m3=row['Total_Volume_10^6 ltr']*1000,max_flow_m3_s=row['Max_Flow_CMS'])
                    for n,row in r.outfall_loading_summary.iterrows()}
        results[key] = dict(nodes=nodes, outfalls=outfalls, series=series, rates=rates,
                            runoff=r.runoff_quantity_continuity['Continuity Error (%)'],
                            routing=r.flow_routing_continuity['Continuity Error (%)'],
                            rain=r.runoff_quantity_continuity['Total Precipitation']['Depth_mm'],
                            loss=r.flow_routing_continuity['Flooding Loss']['Volume_10^6 ltr']*1000)
print(json.dumps(results, allow_nan=False))
"""


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def native(cmd):
    endpoint = subprocess.check_output(cmd + ["context", "inspect", "--format", "{{.Endpoints.docker.Host}}", cmd[-1]],
                                       timeout=10, text=True).strip()
    require(endpoint.startswith(("unix:///", "npipe:////./pipe/")), "Use a local engine")
    return json.loads(subprocess.check_output(cmd + [
        "run", "--init", "--rm", "-i", "--network", "none", "--pull", "never", "--read-only",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--tmpfs", "/tmp:rw,noexec,nosuid,size=96m",
        "--tmpfs", "/.config:rw,noexec,nosuid,size=1m,mode=1777", "--memory", "1g", "--cpus", "1",
        "--pids-limit", "64", "--entrypoint", "python", "urban-mcp-swmm:dev", "-I", "-B", "-c", ORACLE],
        input=json.dumps([MODEL.decode(), RAIN.decode()]).encode(), timeout=85))


def check_bundle(project, result, expected):
    export = result["export"]
    root = project / export["directory"]
    manifest = (root / "manifest.json").read_bytes()
    require(sha256(manifest).hexdigest() == export["manifest_sha256"], "Manifest digest mismatch")
    require(json.loads(manifest)["result_id"] == result["result_id"], "Wrong result identity")
    for file, digest in export["sha256"].items():
        require(sha256((root / file).read_bytes()).hexdigest() == digest, "Changed output")
    for key, oracle in expected.items():
        row = result["scenarios"][key]
        detail = json.loads((root / (key + ".json")).read_bytes())
        require(detail["nodes"] == oracle["nodes"] and detail["outfalls"] == oracle["outfalls"], "Report rows differ")
        require(row["system_flooding_loss_m3"] == oracle["loss"] and row["precipitation_mm"] == oracle["rain"] == 40,
                "Rainfall or routing loss differs")
        for field in ("runoff", "routing"):
            value = row[field + "_error_percent"]
            require(value != 0 and abs(value - oracle[field]) <= 0.00051, "Invalid pre-close continuity balance")
        require(detail["sampled_rain_mm_h"] == oracle["rates"] and max(oracle["rates"].values()) == 72,
                "Native rainfall samples differ")
        series = detail["outfall_flow_m3_s"]
        require(series.keys() == oracle["series"].keys() and len(series) == 24
                and all(math.isclose(v, oracle["series"][t], rel_tol=1e-5, abs_tol=1e-6) for t, v in series.items()),
                "Native binary mismatch")
        print(key, "loss m3", oracle["loss"], "periods", len(series), "routing %", row["routing_error_percent"])


async def exercise(cli, storage, context):
    from check_launcher import answer, client_session

    cmd = ["docker", "--context", context]
    expected = native(cmd)
    env = dict(os.environ, URBAN_MCP_DOCKER_CONTEXT=context)
    env.pop("URBAN_MCP_MODULES", None)
    params = [cli, "--projects-root", storage, "--project-swmm", "setup", "--client", "json"]
    entry = json.loads(subprocess.check_output(params, env=env))["mcpServers"]["urban_mcp"]
    version = subprocess.check_output([cli, "version"], env=env, text=True).split()[1]

    def containers():
        return set(subprocess.check_output(cmd + ["ps", "-aq", "--filter", "label=urban-mcp.project-swmm=true"],
                                           timeout=10, text=True).splitlines())

    before = containers()
    async with client_session(entry, env, version, storage, timeout=110) as (rpc, names):
        require("project_swmm_scenario" in names and "project_sumo_scenario" not in names, "Unexpected catalog")

        async def call(tool, **args):
            return answer(await rpc("tools/call", name=tool, arguments=args))

        async def inspect(pid):
            status = await call("check_analysis_readiness", project_id=pid, operation="swmm_scenario")
            return status["operations"]["swmm_scenario"]

        async def setup():
            pid = (await call("create_project", name="Drainage check"))["project"]["project_id"]
            await call("select_project", project_id=pid)
            ring = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]
            area = dict(name="Synthetic", source_id="Synthetic", crs="EPSG:4326", units="degree",
                        geometry=dict(type="Polygon", coordinates=[ring]))
            saved = (await call("set_study_area", project_id=pid, boundary=area))["study_area"]
            folder = storage / pid / "inputs/swmm"
            folder.mkdir()
            (folder / "binding.json").write_bytes(json.dumps(binding(pid, saved["record_sha256"])).encode())
            (folder / "model.inp").write_bytes(MODEL)
            return pid, folder, saved["record_sha256"]

        first, folder, study = await setup()
        blocked = await inspect(first)
        require(not blocked["ready"] and "rain" in str(blocked["blockers"]), "Missing forcing accepted")
        (folder / "rain.dat").write_bytes(RAIN)
        broken = MODEL.replace(b"C1 N1 O1", b"C1 N1 missing")
        (folder / "model.inp").write_bytes(broken)
        (folder / "binding.json").write_bytes(json.dumps(binding(first, study, broken)).encode())
        failure = await inspect(first)
        require(not failure["ready"] and failure["blockers"][0]["code"] == "native_preflight", "Invalid link accepted")
        (folder / "model.inp").write_bytes(MODEL)
        (folder / "binding.json").write_bytes(json.dumps(binding(first, study)).encode())
        ready = await inspect(first)
        require(ready["ready"] and ready["interpretation_blockers"] and not list((storage / first / "outputs").iterdir()),
                str(ready["blockers"]))
        second, other, _ = await setup()
        require(not (await inspect(second))["ready"], "Substituted rainfall from another project")
        require((await rpc("tools/call", **ready["next_call"])).get("isError"), "Cross-project run")
        (other / "rain.dat").write_bytes(RAIN)
        second_ready = await inspect(second)
        require(second_ready["ready"] and second_ready["next_call"] != ready["next_call"], "Missing project binding")
        wrong = dict(ready["next_call"]["arguments"], project_id=second)
        require((await rpc("tools/call", name="project_swmm_scenario", arguments=wrong)).get("isError"),
                "Cross-project package accepted")
        await call("select_project", project_id=first)
        result = answer(await rpc("tools/call", **ready["next_call"]))
        require(not result["forecast_admitted"] and not result["calibrated"] and not
                list((storage / second / "outputs").iterdir()), "Interpretation or storage leak")
        check_bundle(storage / first, result, expected)
        require(result["scenarios"]["baseline"]["scenario_sha256"] != result["scenarios"]["changed"]["scenario_sha256"]
                and result["change_in_reported_system_loss_m3"] == 296, "Wrong comparison identity or loss")
        (folder / "rain.dat").write_bytes(RAIN.replace(b"12", b"13"))
        require((await rpc("tools/call", **ready["next_call"])).get("isError"), "Stale rain accepted")
    require(not containers() - before, "Unexpected surviving SWMM container")
    print("Passed EPA CLI vs installed stdio, coverage, native rejection, isolation and cleanup.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("--context", required=True)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.work) as tmp:
        asyncio.run(exercise(args.cli.resolve(), Path(tmp).resolve(), args.context))
