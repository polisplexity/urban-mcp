"""Compare a disposable project over installed MCP stdio with direct SUMO CLI runs."""
import argparse
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from check_launcher import answer, client_session, require


# Build the fixture locally with the pinned tool. No municipal data or mounted directories.
FIXTURE = """
import json, subprocess, sys, tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    subprocess.run(["netgenerate", "--grid", "--grid.number", "3", "--grid.length", "100", "--tls.set", "B1",
                    "--no-turnarounds", "true", "-o", "grid.xml"], cwd=tmp, check=True, stdout=subprocess.DEVNULL)
    net = (folder / "grid.xml").read_text()
    routes = ET.Element("routes")
    for i, depart in enumerate([0, 0, 50, 90, 119, 119]):
        vehicle = ET.SubElement(routes, "vehicle", id=f"v{i}", depart=str(depart), color="red", departSpeed="0")
        ET.SubElement(vehicle, "route", edges="A1B1 B1C1")
    demand = ET.tostring(routes, encoding="unicode")
    (folder / "routes.xml").write_text(demand)
    output = dict(net=net, demand=demand)
    for key in ("baseline", "changed"):
        if key == "changed":
            tree = ET.fromstring(net)
            tree.find("./edge[@id='B1C1']/lane").set("speed", "4")
            ET.ElementTree(tree).write(folder / "grid.xml")
        subprocess.run(["sumo", "-n", "grid.xml", "-r", "routes.xml", "--begin", "0", "--end", "120",
                        "--seed", "37", "--step-length", "1", "--time-to-teleport", sys.argv[1],
                        "--tripinfo-output", "trips.xml", "--tripinfo-output.write-unfinished",
                        "--tripinfo-output.write-undeparted", "--statistic-output", "stats.xml"],
                       cwd=tmp, check=True, stdout=subprocess.DEVNULL)
        stats = ET.parse(folder / "stats.xml")
        output[key] = dict(teleports=int(stats.find("teleports").get("total")),
                           trips={row.get("id"): row.attrib for row in ET.parse(folder / "trips.xml").findall("tripinfo")})
    print(json.dumps(output))
"""


def fixture(context, teleport_s=300):
    cmd = ["docker", "--context", context]
    endpoint = subprocess.check_output(cmd + ["context", "inspect", "--format", "{{.Endpoints.docker.Host}}", context],
                                       timeout=10, text=True).strip()
    require(endpoint.startswith(("npipe:////./pipe/", "unix:///")), "Use local Docker.")
    return json.loads(subprocess.check_output(cmd + [
        "run", "--rm", "--network", "none", "--pull", "never", "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        "--memory", "1g", "--cpus", "1", "--pids-limit", "64", "--entrypoint", "python",
        "urban-mcp-sumo:dev", "-I", "-B", "-c", FIXTURE, str(teleport_s)], timeout=45))


def verify(root, result, expected, teleported=()):
    export = result["export"]
    folder = root / export["directory"]
    manifest = (folder / "manifest.json").read_bytes()
    data = (folder / "trips.json").read_bytes()
    require(sha256(manifest).hexdigest() == export["manifest_sha256"]
            and sha256(data).hexdigest() == export["sha256"]["trips.json"], "Changed output digest")
    details = json.loads(data)
    rows = details["rows"]
    for key in ("baseline", "changed"):
        actual = rows[key]
        native = expected[key]["trips"]
        quality = result["quality"][key]
        require(actual.keys() == native.keys() and quality["scheduled"] == 6, "Scheduled cohort differs")
        require(quality["teleports"] == expected[key]["teleports"] == len(teleported)
                and quality["teleports_reconciled"] and quality["censored"] >= 2
                and set(details["teleport_ids"][key]) == set(teleported),
                "Check incomplete trips and teleports")
        for vehicle, trip in native.items():
            depart, arrival = float(trip["depart"]), float(trip["arrival"])
            state = "undeparted" if depart < 0 else "unfinished" if arrival < 0 else "arrived"
            row = actual[vehicle]
            require(row["state"] == state and row["teleported"] == (vehicle in teleported)
                    and row["arrival_s"] == (arrival if arrival >= 0 else None)
                    and row["depart_s"] == (depart if depart >= 0 else None)
                    and row["insertion_delay_s"] == (float(trip["departDelay"]) if depart >= 0 else None)
                    and row["duration_s"] == (float(trip["duration"]) if arrival >= 0 else None),
                    "Native trip differs")
    pairs = [(float(row["arrival"]), float(expected["changed"]["trips"][key]["arrival"]))
             for key, row in expected["baseline"]["trips"].items() if key not in teleported]
    deltas = [b-a for a, b in pairs if min(a, b) >= 0]
    require(result["compared_pairs"] == len(deltas) and result["mean_scheduled_to_arrival_delta_s"]
            == sum(deltas) / len(deltas) > 0, "Paired change differs")
    print(json.dumps({k: result[k] for k in ("quality", "compared_pairs", "mean_scheduled_to_arrival_delta_s")}))


async def exercise(cli, storage, context):
    expected = fixture(context)
    env = dict(os.environ, URBAN_MCP_DOCKER_CONTEXT=context)
    env.pop("URBAN_MCP_MODULES", None)
    params = [cli, "--projects-root", storage, "--project-sumo", "setup", "--client", "json"]
    entry = json.loads(subprocess.check_output(params, env=env))["mcpServers"]["urban_mcp"]
    version = subprocess.check_output([cli, "version"], env=env, text=True).split()[1]
    async with client_session(entry, env, version, storage, timeout=110) as (rpc, names):
        require("project_sumo_scenario" in names and "run_sumo_scenario" not in names, "Check isolation")
        created = answer(await rpc("tools/call", name="create_project", arguments={"name": "Synthetic"}))
        pid = created["project"]["project_id"]

        async def call(name, **fields):
            return answer(await rpc("tools/call", name=name, arguments=dict(project_id=pid, **fields)))

        async def inspect():
            result = await call("check_analysis_readiness", operation="sumo_scenario")
            return result["operations"]["sumo_scenario"]

        await call("select_project")
        ring = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]
        area = dict(name="Synthetic", source_id="Synthetic test", crs="EPSG:4326", units="degree",
                    geometry=dict(type="Polygon", coordinates=[ring]))
        saved = (await call("set_study_area", boundary=area))["study_area"]
        root = storage / pid
        folder = root / "inputs/sumo"
        folder.mkdir()
        (folder / "model.net.xml").write_bytes(expected["net"].encode())
        require(not (await inspect())["ready"], "Incomplete package accepted")
        model = dict(schema_version=1, project_id=pid, record_sha256=saved["record_sha256"], kind="synthetic",
                     source_id="Generated test grid and six synthetic departures", license="Example only",
                     vintage="Synthetic", coordinate_frame="Local Cartesian",
                     units=dict(distance="m", speed="m/s", time="s"), signal_ids=["B1"], seed=37, end_s=120,
                     teleport_s=300, change=dict(edge="B1C1", speed_m_s=4),
                     network_sha256=sha256(expected["net"].encode()).hexdigest(),
                     demand_sha256=sha256(expected["demand"].encode()).hexdigest())
        demand = folder / "demand.rou.xml"
        invalid = expected["demand"].replace("A1B1 B1C1", "unknown B1C1").encode()
        demand.write_bytes(invalid)
        bad = dict(model, demand_sha256=sha256(invalid).hexdigest())
        (folder / "binding.json").write_bytes(json.dumps(bad).encode())
        rejected = await inspect()
        require(not rejected["ready"] and rejected["blockers"][0]["code"] == "native_preflight",
                "A route using a missing edge should fail in native SUMO")
        (folder / "binding.json").write_bytes(json.dumps(model).encode())
        demand.write_bytes(expected["demand"].encode())
        ready = await inspect()
        require(ready["ready"] and ready["interpretation_blockers"] and not list((root / "outputs").iterdir()),
                str(ready.get("blockers")))
        result = answer(await rpc("tools/call", **ready["next_call"]))
        require(result["quality"] == ready["preflight"]["quality"] and not result["forecast_admitted"],
                "Dry and published replays differ")
        verify(root, result, expected)
        # Shorten the teleport threshold deliberately to exercise log/statistic reconciliation.
        stressed = fixture(context, 3)
        (folder / "binding.json").write_bytes(json.dumps(dict(model, teleport_s=3)).encode())
        require((await rpc("tools/call", **ready["next_call"])).get("isError"), "Stale package accepted")
        ready = await inspect()
        stress = answer(await rpc("tools/call", **ready["next_call"]))
        require(stress["teleport_excluded_pairs"] == 2 and stress["censored_pairs"] == 3,
                "Expected two completed teleport exclusions and three censored pairs")
        verify(root, stress, stressed, ("v0", "v1", "v3"))
        demand.write_bytes(b"<routes/>")
        require((await rpc("tools/call", **ready["next_call"])).get("isError"), "Changed inputs accepted")
        print("Passed native, installed stdio, incomplete package, full trips and drift checks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("--context", required=True)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.work) as tmp:
        asyncio.run(exercise(args.cli.resolve(), Path(tmp).resolve(), args.context))
