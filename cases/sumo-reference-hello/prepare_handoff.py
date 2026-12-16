"""Prepare isolated Hello client files without starting a model or changing any host."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CACHE = ROOT / ".urban-mcp/cases" / HERE.name
SKILL = ROOT / "skills/prepare-urban-case/SKILL.md"
TASK = HERE / "agent-task.md"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_bytes((json.dumps(value, indent=2) + "\n").encode())


def snapshot(revision, local_changes, image_id):
    case = json.loads((HERE / "case.json").read_bytes())
    evidence = json.loads((HERE / case["agent_handoff"]["evidence"]).read_bytes())
    if sha(TASK) != evidence["task_sha256"]:
        raise ValueError("The task differs from the protocol rehearsal")
    return {
        "case": case["id"], "revision": revision, "local_changes": local_changes,
        "image_id": image_id,
        "source_commit": case["source_commit"], "rights": case["license_review"],
        "sha256": {p.name: sha(p) for p in (
            TASK, SKILL, HERE / "compose.yaml", HERE / "case.json", HERE / "handoff.py", Path(__file__),
            HERE / "binding.py", HERE / "trip.py", HERE / "native.py", HERE / "verify_binding.py",
            ROOT / "tools/reference_case.py", ROOT / "urban_mcp_sumo/compat.py",
            ROOT / "adapters/sumo/Dockerfile", ROOT / "adapters/sumo/runtime.lock.txt",
            HERE / case["asset_evidence"], HERE / case["native_baseline"]["evidence"],
            HERE / case["input_inspection"]["evidence"], HERE / case["mcp_execution"]["evidence"],
            HERE / case["agent_handoff"]["evidence"],
        )},
    }


def client_config(label):
    return {"mcpServers": {"urban_mcp_hello": {
        "command": "docker",
        "args": ["compose", "-f", str(HERE / "compose.yaml"), "run", "--rm", "--no-deps",
                 "--pull", "never", "-T", "exercise", label],
    }}}


def prepare(output, revision, local_changes, image_id=None):
    """Keep the operator record outside the four empty agent workspaces."""
    record = snapshot(revision, local_changes, image_id)
    record.update(prepared_utc=datetime.now(timezone.utc).isoformat(), sessions={})
    output.mkdir(parents=True, exist_ok=True)
    batch = Path(tempfile.mkdtemp(prefix="hello-", dir=output))
    for label in "ABCD":
        folder = batch / label
        (folder / "workspace").mkdir(parents=True)
        skill = folder / "prepare-urban-case" / SKILL.name
        skill.parent.mkdir()
        skill.write_bytes(SKILL.read_bytes())
        (folder / TASK.name).write_bytes(TASK.read_bytes())
        client = folder / "mcp.json"
        write_json(client, client_config(label))
        record["sessions"][label] = {
            "client_sha256": sha(client), "observed_utc": None,
            "host": None, "host_version": None, "model": None, "model_version": None,
            "transport": None, "skill_supported": None, "skill_loaded": None,
            "instructions_used": None, "trace_sha256": None, "answer_sha256": None,
            "artifact_review": None, "task_review": None, "prose_review": None,
        }
    write_json(batch / "operator.json", record)
    return batch


def check(batch, revision, local_changes, image_id):
    saved = json.loads((batch / "operator.json").read_bytes())
    for key, value in snapshot(revision, local_changes, image_id).items():
        if saved[key] != value:
            raise ValueError(f"Exercise environment changed: {key}")
    for label in "ABCD":
        folder = batch / label
        client = folder / "mcp.json"
        if (sha(client) != saved["sessions"][label]["client_sha256"]
                or json.loads(client.read_bytes()) != client_config(label)
                or sha(folder / TASK.name) != sha(TASK)
                or sha(folder / "prepare-urban-case" / SKILL.name) != sha(SKILL)):
            raise ValueError(f"Exercise packet changed: {label}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", type=Path, metavar="BATCH", help="Verify the existing packet and local setup")
    args = parser.parse_args()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    changed = subprocess.check_output(["git", "status", "--porcelain", "--", "cases/sumo-reference-hello",
                                       "skills/prepare-urban-case", "tools/reference_case.py",
                                       "urban_mcp_sumo/compat.py", "adapters/sumo"], cwd=ROOT)
    image = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}",
                                     "urban-mcp-sumo:dev"], text=True, timeout=30).strip()
    subprocess.run([sys.executable, "-B", "tools/reference_case.py", "--check-local"],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    if args.check:
        check(args.check, revision, bool(changed), image)
        print("Exercise setup verified. No host observation recorded by this check.")
    else:
        print(prepare(CACHE / "handoffs", revision, bool(changed), image))


if __name__ == "__main__":
    main()
