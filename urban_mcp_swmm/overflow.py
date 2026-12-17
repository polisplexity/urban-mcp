"""Screen reported overflow without re-running the hydraulic model."""
import json
import math

from . import data, engine


def reported(row):
    """An absent flooding row has no reported peak, duration or volume."""
    listed = row["listed_flooding"]
    volume = float(row["flood_volume_m3"])
    hours = float(row["flood_hours"])
    peak = float(row["peak_flood_rate_m3_s"])
    if (listed not in ("True", "False") or not volume.is_integer()
            or any(not math.isfinite(x) or x < 0 for x in (volume, hours, peak))
            or hours > 72 or (listed == "False" and (volume or hours or peak))):
        raise ValueError("Invalid overflow record for " + row["node_id"])
    if listed == "False":
        return None
    return {"volume_m3": int(volume), "hours": hours, "peak_m3_s": peak}


def screen(baseline, capacity75, threshold_m3=10):
    """Return the union of listed rows and counts over the full paired network."""
    if type(threshold_m3) is not int or threshold_m3 < 1:
        raise ValueError("Use a positive whole number of cubic metres")
    if not baseline or baseline.keys() != capacity75.keys():
        raise ValueError("Expected the same nonempty set of model nodes")
    counts = {key: 0 for key in ("both", "baseline_only", "capacity75_only", "neither")}
    listing = counts.copy()
    rows = []

    def category(a, b):
        if a and b:
            return "both"
        return ("baseline_only" if a else "capacity75_only") if a or b else "neither"

    for node in sorted(baseline):
        a, b = reported(baseline[node]), reported(capacity75[node])
        present = category(a is not None, b is not None)
        above = category(a is not None and a["volume_m3"] >= threshold_m3,
                         b is not None and b["volume_m3"] >= threshold_m3)
        listing[present] += 1
        counts[above] += 1
        if present != "neither":
            rows.append({"node_id": node, "listed": present, "at_or_above": above,
                         "baseline": a, "capacity75": b})
    rows.sort(key=lambda r: -max((r[k] or {}).get("volume_m3", 0) for k in ("baseline", "capacity75")))
    return {"nodes": len(baseline), "threshold_m3": threshold_m3, "listed": listing,
            "at_or_above": counts, "rows": rows}


def review(city, baseline_run_id, scenario_run_id, threshold_m3=10):
    """Use the same validated run tables and balances as compare_swmm_runs."""
    cfg = data.config(city)
    _, a, before = engine._comparison_rows(city, baseline_run_id, "baseline")
    _, b, after = engine._comparison_rows(city, scenario_run_id, "capacity75")
    quality = json.loads((data.root() / "models" / city / "quality.json").read_bytes())
    expected = {"original_model_sha256": cfg["model"]["sha256"],
                "weather_content_sha256": cfg["weather"]["content_sha256"],
                "recipe_sha256": data.sha(data.CASE / "recipe.json"),
                "method_source_sha256": data.sha(engine.__file__)}
    if a["quality"] != quality or b["quality"] != quality or quality["source_binding"] != expected:
        raise ValueError("Runs must match the prepared city, forcing and method")
    data.verify(city)
    result = screen(before, after, threshold_m3)
    if result["nodes"] != sum(quality["counts"][k] for k in ("junctions", "storage", "outfalls")):
        raise ValueError("Unexpected model node count")

    def diagnostics(summary):
        return {"listed_nodes": summary["listed_flooding_nodes"],
                "listed_zero_m3": sum(1 for r in result["rows"] if r[summary["scenario"]] is not None
                                      and r[summary["scenario"]]["volume_m3"] == 0),
                "reported_node_sum_m3": summary["sum_reported_node_flood_volume_m3"],
                "system_flooding_loss_m3": summary["system_flooding_loss_m3"],
                "routing_error_percent": summary["routing_continuity_error_percent"],
                "runoff_error_percent": summary["runoff_continuity_error_percent"],
                "warnings": len(summary["warnings"]), "nodes_sha256": summary["artifacts"]["nodes.csv"]["sha256"]}

    return {"city": city, "baseline_run_id": baseline_run_id, "scenario_run_id": scenario_run_id,
            "wet_day": quality["event"]["wet_day"], "forcing_mm_72h": quality["event"]["forcing_total_mm"],
            "conduit_id": quality["target"]["conduit_id"], "allow_ponding": quality["allow_ponding"],
            "baseline": diagnostics(a), "capacity75": diagnostics(b), **result,
            "reference_threshold_m3": 10, "resolution_m3": 1, "forecast_admitted": False,
            "calibration_revalidated": False, "product_qualified": False,
            "limits": "Historical model and regional hourly rain. Null means unlisted. Listed zero is rounded. "
                      "Thresholds use displayed volumes. Capacity75 means 75% diameter. "
                      "No surface extent, depth, damage or current condition can be inferred."}
