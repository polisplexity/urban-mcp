"""Report the works comparison by scheduled departure, preserving unmatched trips."""
from collections import Counter
import csv
import json
from statistics import fmean


def group_departures(schedule, rows, start, stop, minutes):
    """Use half-open intervals in model time, including empty and short final intervals."""
    if type(minutes) is not int or not 1 <= minutes <= 30:
        raise ValueError("interval_minutes must be an integer from 1 to 30")
    width = minutes * 60
    bins = {s: [] for s in range(start, stop, width)}
    seen = set()
    for row in rows:
        key = row["vehicle_id"]
        if key in seen or key not in schedule:
            raise ValueError("Duplicate or unexpected vehicle ID")
        seen.add(key)
        t = schedule[key]
        if not start <= t < stop:
            raise ValueError("Departure outside the evaluation window")
        bins[start + int((t - start) // width) * width].append(row)
    if seen != schedule.keys():
        raise ValueError("Missing scheduled vehicles")
    return [summarize(batch, s, min(s + width, stop)) for s, batch in bins.items()]


def summarize(batch, start, end):
    states = [Counter(r[name] for r in batch) for name in ("baseline_state", "works_state")]
    complete = [r for r in batch if r["matched_arrived"] == "True"]
    eligible = [r for r in complete if r["teleport_warning_either_run"] == "False"]
    values = [float(r["scheduled_to_arrival_delta_s"]) for r in eligible]

    def mean(field):
        return round(fmean(float(r[field]) for r in eligible), 6) if eligible else None

    return {
        "from_s": start, "until_s": end, "scheduled": len(batch),
        "baseline_states": dict(sorted(states[0].items())), "works_states": dict(sorted(states[1].items())),
        "excluded_incomplete": len(batch) - len(complete),
        "excluded_completed_with_teleport": len(complete) - len(eligible),
        "eligible": len(eligible), "increased_over_30s": sum(v > 30 for v in values),
        "decreased_over_30s": sum(v < -30 for v in values),
        "mean_elapsed_delta_s": mean("scheduled_to_arrival_delta_s"),
        "mean_insertion_delta_s": mean("insertion_delay_delta_s"),
        "mean_in_network_delta_s": mean("in_network_duration_delta_s"),
    }


def check_pair(row, a, b):
    matched = a["state"] == b["state"] == "arrived"
    teleport = "True" in (a["teleport_warning_seen"], b["teleport_warning_seen"])
    eligible = matched and not teleport
    expected = {"baseline_state": a["state"], "works_state": b["state"], "matched_arrived": str(matched),
                "teleport_warning_either_run": str(teleport), "eligible_paired_comparison": str(eligible)}
    for field, source in (("scheduled_to_arrival_delta_s", "arrival"), ("insertion_delay_delta_s", "departDelay"),
                          ("in_network_duration_delta_s", "duration")):
        expected[field] = str(round(float(b[source]) - float(a[source]), 8)) if eligible else ""
    expected["increased_over_30s"] = str(float(expected["scheduled_to_arrival_delta_s"]) > 30) if eligible else ""
    if any(row[k] != value for k, value in expected.items()):
        raise ValueError("Comparison row disagrees with the paired trips")


def profile(city, baseline_id, scenario_id, interval_minutes=5):
    """Read completed comparisons only. Do not run SUMO or overwrite the original receipts."""
    from . import data, engine

    cfg = data.config(city)
    for key in (baseline_id, scenario_id):
        data.token(key)
    folders = [data.root() / "results" / city / key for key in (baseline_id, scenario_id)]
    source = folders[1] / "comparison.csv"
    report = json.loads((folders[1] / "comparison.json").read_bytes())
    if (report["city"], report["baseline_id"], report["scenario_id"]) != (city, baseline_id, scenario_id):
        raise ValueError("Comparison belongs to a different run pair")
    if report["comparison_sha256"] != data.sha(source):
        raise ValueError("Comparison CSV changed")
    _, quality, _ = engine.prepared(city)
    schedule = {r["vehicle_id"]: r["scheduled_depart"] for r in engine.read_schedule(city) if r["corridor_cohort"]}
    cohorts = []
    for folder, scenario, side in zip(folders, ("baseline", "works30"), ("baseline", "works"), strict=True):
        summary = json.loads((folder / "summary.json").read_bytes())
        if (summary["city"] != city or summary["run_id"] != folder.name or summary["scenario"] != scenario
                or summary["seed"] != data.recipe()["seed"] or summary["begin"] != cfg["begin"]
                or summary["end"] != cfg["end"] or summary["model_quality"] != report[side + "_model_quality"]
                or any(summary[k] != quality[k] for k in ("target_edge", "input_manifest_sha256", "implementation_sha256"))):
            raise ValueError("Run does not match prepared source, method, scenario or comparison")
        cohort = engine._comparison_cohort(folder, summary)
        if (cohort.keys() != schedule.keys()
                or any(float(r["scheduled_depart"]) != schedule[k] for k, r in cohort.items())):
            raise ValueError("Scheduled corridor demand changed")
        cohorts.append(cohort)
    with source.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        check_pair(row, *(c[row["vehicle_id"]] for c in cohorts))
    start, stop = cfg["cohort_begin"], cfg["cohort_end"]
    windows = group_departures(schedule, rows, start, stop, interval_minutes)
    total = summarize(rows, start, stop)
    keys = {"scheduled": "scheduled_corridor_cohort", "eligible": "eligible_paired_comparison",
            "excluded_incomplete": "excluded_censored_pairs",
            "excluded_completed_with_teleport": "excluded_teleport_identified_completed_pairs",
            "increased_over_30s": "increased_over_30s", "decreased_over_30s": "decreased_over_30s"}
    if (any(total[k] != report[field] for k, field in keys.items())
            or report["target_edge_id"] != quality["target_edge"]["id"]):
        raise ValueError("Comparison totals or selected link changed")
    return {
        "city": city, "baseline_id": baseline_id, "scenario_id": scenario_id,
        "target_edge_id": report["target_edge_id"], "interval_minutes": interval_minutes,
        "comparison_sha256": report["comparison_sha256"], "input_manifest_sha256": quality["input_manifest_sha256"],
        "seed": quality["seed"], "scheduled_demand": quality["scheduled_vehicles"],
        "evaluation_departures": quality["evaluation_window_vehicles"], "corridor_total": total, "windows": windows,
        "baseline_model_quality": report["baseline_model_quality"], "works_model_quality": report["works_model_quality"],
        "limits": "Scheduled model seconds, start inclusive and end exclusive. Published routes do not establish "
                  "actual traversals. Works minus baseline. Eligible elapsed times include insertion delay. "
                  "Exclude incomplete pairs first, then completed pairs with a teleport warning. "
                  "Historical simulation only. No new calibration or current forecast.",
    }
