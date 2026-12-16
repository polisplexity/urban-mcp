"""Replay the pinned synthetic Hello route with the native SUMO executable."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CACHE = ROOT / ".urban-mcp/cases" / HERE.name
CASE = json.loads((HERE / "case.json").read_bytes())
PLAN = json.loads((HERE / CASE["input_inspection"]["evidence"]).read_bytes())["inspection"]["result"]
IMAGE = "urban-mcp-sumo:dev"
LIMITS = {"Memory": 1 << 30, "NanoCpus": 10**9, "PidsLimit": 96,
          "ReadonlyRootfs": True, "NetworkMode": "none"}
BINARY = "/usr/local/lib/python3.12/site-packages/sumo/bin/sumo"
CONFIG = "hello.run.sumocfg"
TIMEOUT = 45


def normalized(trips, stats):
    """Keep model data, including all trip attributes, independent of host timing."""
    if (trips.tag != "tripinfos" or len(trips) != 1 or trips[0].tag != "tripinfo"
            or stats.tag != "statistics" or len({s.tag for s in stats}) != len(stats)):
        raise ValueError("Expected one trip and unique statistics groups")
    trip = dict(trips[0].attrib)
    groups = {s.tag: dict(s.attrib) for s in stats}
    clock = groups.get("performance", {})
    groups["performance"] = {k: clock.get(k) for k in ("begin", "end", "duration")}
    if groups["performance"] != {"begin": "0.00", "end": "10000.00", "duration": "10000.00"}:
        raise ValueError("Incomplete simulation clock")
    if (groups.get("vehicles") != {"loaded": "1", "inserted": "1", "running": "0", "waiting": "0"}
            or groups.get("teleports", {}).get("total") != "0"
            or groups.get("safety", {}).get("collisions") != "0"
            or groups.get("vehicleTripStatistics", {}).get("count") != "1"):
        raise ValueError("Unexpected vehicle counts, teleports or collisions")
    arrival = float(trip.get("arrival", -1))
    if (trip.get("id") != PLAN["vehicle"] or trip.get("vType") != PLAN["type"]
            or trip.get("vaporized") != "" or trip.get("depart") != "1.00"
            or not float(trip["depart"]) < arrival <= PLAN["source_clock_s"]["end"]
            or arrival != float(trip["depart"]) + float(trip.get("duration", -1))):
        raise ValueError("Expected a completed trip by the scheduled vehicle")
    return {"trip": trip, "statistics": groups}


def docker(*args):
    return subprocess.run(["docker", *args], timeout=TIMEOUT, check=True,
                          stdout=subprocess.PIPE).stdout.decode().strip()


def isolated(image, path, argv, mounts, timeout=TIMEOUT):
    """Run only this command. Verify effective limits and reclaim only its container."""
    path.mkdir()
    uid = getattr(os, "getuid", lambda: 0)()
    user = f"{uid}:{os.getgid()}" if uid else "65532:65532"
    options = ["--platform=linux/amd64", "--pull=never", "--read-only", "--network=none",
               "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user", user,
               "--memory=1g", "--cpus=1", "--pids-limit=96", "--tmpfs=/tmp:rw,noexec,nosuid,size=80m"]
    for target, source in mounts.items():
        access = "" if target == "/work" else ",readonly"
        options += ["--mount", f"type=bind,source={source},target={target}{access}"]
    cid = docker("create", *options, "--entrypoint", argv[0], image, *argv[1:])
    try:
        info = json.loads(docker("inspect", "--type=container", cid))[0]
        limits = {k: info["HostConfig"][k] for k in LIMITS}
        writable = {m["Destination"]: m["RW"] for m in info["Mounts"] if m["Type"] == "bind"}
        if (info["Image"] != image or info["Config"]["User"] != user or limits != LIMITS
                or writable != {k: k == "/work" for k in mounts}):
            raise RuntimeError("Container isolation differs from the requested sandbox")
        start = time.monotonic()
        with (path / "stdout.log").open("wb") as out, (path / "stderr.log").open("wb") as err:
            client = subprocess.run(["docker", "start", "--attach", cid], stdout=out, stderr=err,
                                    timeout=timeout)
        elapsed = round(time.monotonic() - start, 3)
        state = json.loads(docker("inspect", "--format", "{{json .State}}", cid))
        if (state["Status"] != "exited" or state["OOMKilled"] or state["Error"]
                or state["ExitCode"] != client.returncode):
            raise RuntimeError("Unexpected Docker failure or incomplete exit")
    finally:
        if docker("inspect", "--format", "{{.State.Running}}", cid) == "true":
            docker("stop", "--time", "2", cid)
        docker("rm", cid)
        if docker("ps", "-aq", "--no-trunc", "--filter", f"id={cid}"):
            raise RuntimeError("Container still present after removal")
    return {"exit_code": client.returncode, "elapsed_s": elapsed, "removed": True}


def prepare(image, folder):
    """Check the native binary, then use the inspector's existing verified render path."""
    version = folder / "version"
    if isolated(image, version, ["sumo", "--version"], {})["exit_code"]:
        raise RuntimeError("Could not identify SUMO")
    engine = (version / "stdout.log").read_text().splitlines()[0]
    digest = folder / "binary"
    if isolated(image, digest, ["sha256sum", BINARY], {})["exit_code"]:
        raise RuntimeError("Could not hash SUMO")
    binary = (digest / "stdout.log").read_text().split()[0]
    if engine != "Eclipse SUMO sumo 1.28.0" or binary != CASE["native_baseline"]["binary_sha256"]:
        raise ValueError("Unexpected SUMO version or executable")
    case_path = "/opt/urban-mcp/cases/sumo-reference-hello"
    mounts = {case_path: HERE, "/opt/urban-mcp/tools/reference_case.py": ROOT / "tools/reference_case.py",
              "/inputs": CACHE / "inputs"}
    render = folder / "render"
    if isolated(image, render, ["python", "-B", case_path + "/binding.py", "render-config"], mounts)["exit_code"]:
        raise RuntimeError("Hello input review or configuration rendering failed")
    config = (render / "stdout.log").read_bytes()
    if hashlib.sha256(config).hexdigest() != PLAN["config_sha256"]:
        raise ValueError("Settings differ from the reviewed input binding")
    (folder / CONFIG).write_bytes(config)
    return {"engine": engine, "binary_sha256": binary, "config_sha256": PLAN["config_sha256"],
            "source_commit": PLAN["source_commit"], "data_class": PLAN["data_class"],
            "experiment": PLAN["experiment_choices"], "native_argv": PLAN["native_argv"]}


def replay(folder):
    image = docker("image", "inspect", "--format", "{{.Id}}", IMAGE)
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("Cannot pin a local image ID")
    binding = prepare(image, folder)
    runs = {}
    results = []
    for name in ("baseline", "missing_config", "repeat"):
        work = folder / name / "work"
        work.mkdir(parents=True)
        if hasattr(os, "getuid") and os.getuid() == 0:
            os.chown(work, 65532, 65532)
        (work / CONFIG).write_bytes((folder / CONFIG).read_bytes())
        argv = list(binding["native_argv"])
        if name == "missing_config":
            argv[2] = "/work/missing.sumocfg"
        run = isolated(image, folder / name / "logs", argv, {
            "/inputs": CACHE / "inputs", "/work": work, "/work/" + CONFIG: folder / CONFIG})
        runs[name] = run
        stderr = (folder / name / "logs/stderr.log").read_text()
        outputs = {p.name for p in work.iterdir()} - {CONFIG}
        if name == "missing_config":
            expected = "Could not access configuration '/work/missing.sumocfg'"
            if run["exit_code"] != 1 or expected not in stderr or outputs:
                raise ValueError("Expected SUMO to reject the missing configuration without results")
            run["error"] = "missing.sumocfg"
            continue
        if run["exit_code"] or stderr.strip() or outputs != {"tripinfo.xml", "statistics.xml"}:
            raise ValueError(f"Unexpected native outcome in {name}")
        results.append(normalized(ET.parse(work / "tripinfo.xml").getroot(),
                                  ET.parse(work / "statistics.xml").getroot()))
    if results[0] != results[1]:
        raise ValueError("Model outputs differ after recovery")
    return {"case": CASE["id"], "binding": binding, "image_id": image, "limits": LIMITS,
            "timeout_s": TIMEOUT, "runs": runs, "repeat_equal": True, "result": results[0]}


def comparable(record):
    """Image assembly and host time vary. The engine bytes and model results must match."""
    runs = {name: {k: v for k, v in run.items() if k != "elapsed_s"}
            for name, run in record["runs"].items()}
    return {**record, "image_id": None, "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare with the reviewed native result")
    args = parser.parse_args()
    runs = CACHE / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="native-", dir=runs))
    print(f"Local artifacts: {folder}", file=sys.stderr)
    record = replay(folder)
    text = json.dumps(record, indent=2)
    (folder / "receipt.json").write_bytes((text + "\n").encode())
    if args.check:
        expected = json.loads((HERE / CASE["native_baseline"]["evidence"]).read_bytes())
        if comparable(record) != comparable(expected):
            raise ValueError("Native replay differs from the reviewed result")
    print(text)


if __name__ == "__main__":
    main()
