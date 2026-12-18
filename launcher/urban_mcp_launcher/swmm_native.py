"""Fixed Linux container entry point for paired project replays using the pinned PySWMM worker."""
import base64
from datetime import datetime, timedelta
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import resource
import signal
import sys
import tempfile


def check(ok):
    if not ok:
        raise ValueError("Invalid or incomplete native evidence")


def measurements(folder, payload, name):
    from pyswmm import Output
    from pyswmm_mcp.worker import _run_simulation
    from swmm.toolkit.shared_enum import SystemAttribute
    from swmm_api import read_rpt_file

    inp, rain = folder / "model.inp", folder / "rain.dat"
    rpt, out = folder / "model.rpt", folder / "model.out"
    inp.write_bytes(payload[name].encode())
    rain.write_bytes(payload["rainfall"].encode())
    # The installed adapter captures these balances after swmm_end, before swmm_close.
    meta = _run_simulation(inp, rpt, out)
    event = payload["event"]
    check(meta["engine_version"] == "5.2.4" and meta["system_units"] == "SI" and meta["flow_units"] == "CMS"
          and meta["start_time"] == event["start"] and meta["end_time"] == event["end_exclusive"])
    text = rpt.read_text(encoding="cp1252")
    check("Analysis ended on:" in text and not re.search(r"^\s*ERROR\b", text, re.M))
    warnings = [line.strip() for line in text.splitlines() if line.strip().startswith("WARNING")]
    report = read_rpt_file(rpt, encoding="cp1252")
    runoff, routing = report.runoff_quantity_continuity, report.flow_routing_continuity
    precipitation = runoff["Total Precipitation"]["Depth_mm"]
    check(abs(precipitation - event["total_mm"]) <= 0.00051)
    for key, printed in (("runoff_error", runoff), ("flow_routing_error", routing)):
        check(math.isfinite(meta[key]) and abs(meta[key] - printed["Continuity Error (%)"]) <= 0.00051)
    ids = payload["ids"]
    depth = report.node_depth_summary
    flooding = report.node_flooding_summary
    check(flooding is not None or "No nodes were flooded." in text)
    listed = {} if flooding is None else flooding.to_dict(orient="index")
    check(set(depth.index) == set(ids["JUNCTIONS"] + ids["OUTFALLS"]) and set(listed) <= set(depth.index))
    check(meta["counts"] == dict(nodes=len(depth), links=len(ids["CONDUITS"]),
                                 subcatchments=len(ids["SUBCATCHMENTS"])))
    nodes = {}
    for key in depth.index:
        row = listed.get(key)
        nodes[key] = dict(listed_flooding=row is not None, max_depth_m=float(depth.loc[key, "Maximum_Depth_Meters"]),
                          flood_volume_m3=float(row["Total_Flood_Volume_10^6 ltr"]) * 1000 if row else 0,
                          peak_flood_rate_m3_s=float(row["Maximum_Rate_CMS"]) if row else 0,
                          hours_flooded=float(row["Hours_Flooded"]) if row else 0)
    table = report.outfall_loading_summary
    outfalls = {key: dict(total_m3=float(table.loc[key, "Total_Volume_10^6 ltr"]) * 1000,
                          max_flow_m3_s=float(table.loc[key, "Max_Flow_CMS"])) for key in ids["OUTFALLS"]}
    with Output(str(out)) as binary:
        check(binary.units["system"] == "SI" and binary.units["flow"] == "CMS")
        values = binary.system_series(SystemAttribute.OUTFALL_FLOWS)
        start = datetime.fromisoformat(event["start"])
        count = event["intervals"] * event["interval_s"] // 300
        check(list(values) == [start + timedelta(minutes=5 * (i + 1)) for i in range(count)])
        series = {t.isoformat(): value for t, value in values.items()}
        rain_rates = binary.system_series(SystemAttribute.RAINFALL)
        check(rain_rates.keys() == values.keys())
        sampled_rain = {t.isoformat(): value for t, value in rain_rates.items()}
    summary = dict(engine=meta["engine_version"], counts=meta["counts"], precipitation_mm=precipitation,
                   runoff_error_percent=meta["runoff_error"], routing_error_percent=meta["flow_routing_error"],
                   warning_count=len(warnings), warning_sample=[w[:240] for w in warnings[:5]],
                   system_flooding_loss_m3=routing["Flooding Loss"]["Volume_10^6 ltr"] * 1000,
                   listed_flooding_nodes=len(listed), binary_periods=len(series),
                   sampled_peak_outfall_flow_m3_s=max(series.values()),
                   model_sha256=sha256(inp.read_bytes()).hexdigest(), rain_sha256=sha256(rain.read_bytes()).hexdigest(),
                   rpt_sha256=sha256(rpt.read_bytes()).hexdigest(), out_sha256=sha256(out.read_bytes()).hexdigest())
    result = dict(summary=summary)
    details = dict(nodes=nodes, outfalls=outfalls, warnings=warnings, outfall_flow_m3_s=series,
                   sampled_rain_mm_h=sampled_rain)
    json.dumps(details, allow_nan=False)
    if payload["export"]:
        result.update(details=details,
                      rpt=base64.b64encode(rpt.read_bytes()).decode(), out=base64.b64encode(out.read_bytes()).decode())
    return result


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_FSIZE, (4194304, 4194304))
    channel = os.dup(1)
    os.dup2(2, 1)
    model = json.load(sys.stdin)
    results = {}
    for scenario in ("baseline", "changed"):
        signal.alarm(35)
        with tempfile.TemporaryDirectory() as temp:
            results[scenario] = measurements(Path(temp), model, scenario)
        signal.alarm(0)
    with os.fdopen(channel, "w") as stream:
        json.dump(results, stream, allow_nan=False)
