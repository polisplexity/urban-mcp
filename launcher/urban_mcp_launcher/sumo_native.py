"""Fixed entry point inside the isolated SUMO image. No host paths or operator CLI flags."""
from hashlib import sha256
import json
from pathlib import Path
import re
import resource
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def run(folder, model, network, demand):
    (folder / "model.net.xml").write_bytes(network)
    (folder / "demand.rou.xml").write_bytes(demand)
    command = ["sumo", "--net-file", "model.net.xml", "--route-files", "demand.rou.xml",
               "--xml-validation", "never", "--xml-validation.net", "never", "--route-steps", "0",
               "--begin", "0", "--end", str(model["end_s"]), "--step-length", "1",
               "--seed", str(model["seed"]), "--time-to-teleport", str(model["teleport_s"]),
               "--tripinfo-output", "trips.xml", "--tripinfo-output.write-unfinished", "true",
               "--tripinfo-output.write-undeparted", "true", "--statistic-output", "stats.xml",
               "--aggregate-warnings", "-1", "--error-log", "warnings.log", "--no-step-log", "true"]
    subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=True, timeout=30)
    stats = ET.parse(folder / "stats.xml")
    trips = ET.parse(folder / "trips.xml")
    log = (folder / "warnings.log").read_text(encoding="utf8")
    warnings = log.splitlines()
    if len(log) > 131072:
        raise ValueError("Excessive warnings")
    return dict(trips=[t.attrib for t in trips.findall("tripinfo")],
                teleports=int(stats.find("teleports").attrib["total"]),
                collisions=int(stats.find("safety").attrib["collisions"]),
                emergency_stops=int(stats.find("safety").attrib["emergencyStops"]),
                teleport_ids=re.findall(r"Teleporting vehicle '([^']+)'", log),
                warnings=warnings, network_sha256=sha256(network).hexdigest(),
                demand_sha256=sha256(demand).hexdigest())


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_FSIZE, (8388608, 8388608))
    version = subprocess.check_output(["sumo", "--version"], timeout=5).decode().splitlines()[0]
    if not re.search(r"\bsumo 1\.28\.0\b", version):
        raise ValueError("Unexpected native version")
    payload = json.load(sys.stdin)
    with tempfile.TemporaryDirectory() as temp:
        result = {}
        for key in ("baseline", "changed"):
            folder = Path(temp) / key
            folder.mkdir()
            result[key] = run(folder, payload, payload[key].encode(), payload["demand"].encode())
        print(json.dumps(dict(result, version=version), allow_nan=False))
