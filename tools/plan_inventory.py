"""Preview one historical Helsinki call from a saved municipal_status response."""
import argparse
import json
from pathlib import Path
import re


CASE = Path(__file__).resolve().parents[1] / "cases/helsinki-service-inventory"


def read(path):
    return json.loads(path.read_bytes())


def plan(status, selection, run_id):
    """Return advice only. The server must recheck inputs when the operator runs the call."""
    spec = read(CASE / "operations/inventory_by_district.json")
    lock = read(CASE / "snapshot.lock.json")
    if any(spec["archive"][key] != lock[key] for key in ("snapshot", "sha256")):
        raise ValueError("Operation and snapshot lock disagree")
    if selection not in spec["reviewed_selections"]:
        raise ValueError("Choose a reviewed inventory selection")
    if not isinstance(run_id, str) or not re.fullmatch(spec["arguments"]["run_id"]["pattern"], run_id):
        raise ValueError("Use a new run ID of 1 to 48 ASCII letters, digits, hyphens or underscores, starting with a letter or digit")
    if (not isinstance(status, dict) or status.get("case") != spec["case_id"]
            or status.get("municipality") != spec["territory"]):
        raise ValueError("Expected the Helsinki municipal_status payload")
    inputs, prepared = status.get("inputs"), status.get("prepared")
    if inputs not in ("missing", "invalid", "verified") or type(prepared) is not bool:
        raise ValueError("Unrecognized input or preparation state")
    if inputs != "verified" and (prepared or "snapshot" in status):
        raise ValueError("Unverified inputs cannot identify a prepared or verified snapshot")
    result = {"case": spec["case_id"], "selection": selection, "executed": False}
    if inputs == "missing":
        return {**result, "next": "restore_locked_snapshot"}
    if inputs == "invalid":
        return {**result, "next": "inspect_invalid_sources"}
    if not isinstance(status.get("snapshot"), str) or not status["snapshot"].strip():
        raise ValueError("Verified inputs require a snapshot identifier")
    if prepared and "blocker" in status:
        raise ValueError("A prepared status with a blocker requires inspection")
    if status["snapshot"] != lock["snapshot"]:
        return {**result, "next": "review_other_snapshot"}
    if not prepared:
        return {**result, "next": "check_blocker_and_prepare"}
    category = spec["reviewed_selections"][selection]
    return {
        **result, "next": "confirm_category_and_run_id", "snapshot": lock["snapshot"],
        "expected_category": category["name"],
        "proposed_call": {"name": spec["operation"],
                          "arguments": {"service_ids": [category["service_id"]], "run_id": run_id}},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", required=True, type=Path, help="JSON payload or inventory status CLI output")
    parser.add_argument("--selection", required=True, choices=("library", "health"))
    parser.add_argument("--run-id", required=True, help="New result name in the chosen workspace")
    args = parser.parse_args()
    try:
        result = plan(read(args.status), args.selection, args.run_id)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"Cannot preview the inventory: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
