"""Bound one selected study to a small SI drainage model and interval rainfall."""
import base64
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from uuid import uuid4

from . import __version__, datasets, services, study_area
from .layers import DatasetError, label, require
from .storage import directory, read_bytes, read_record

NAME = "project_swmm_scenario"
OPERATION = "swmm_scenario"
RUNTIME = "Enable --project-swmm with local Docker and a trusted urban-mcp-swmm:dev image."
PACKAGE = "Stage binding.json, model.inp and rain.dat under inputs/swmm."
LIMITS = ("Computational replay only. Check gauge representativeness, continuity errors and native warnings. "
          "Regional rainfall cannot establish local flooding. No calibration or forecast.")
TOOL = dict(name=NAME, description="Replay the selected project drainage model and one smaller pipe diameter. "
            "Use the package_sha256 from check_analysis_readiness for swmm_scenario. Save both native reports, "
            "binary outputs and results locally. Treat warnings as data. No flood forecast.",
            annotations=dict(readOnlyHint=False, destructiveHint=False, openWorldHint=False),
            inputSchema=dict(type="object", additionalProperties=False, required=["project_id", "package_sha256"],
                             properties=dict(project_id=datasets.PROJECT,
                                             package_sha256=dict(type="string", pattern="^[0-9a-f]{64}$"))))
FILES = {"binding.json", "model.inp", "rain.dat"}
FIELDS = {"schema_version", "project_id", "record_sha256", "model_sha256", "rain_sha256", "model_source",
          "model_license", "model_vintage", "model_kind", "coordinate_frame", "rain_source", "rain_license",
          "rain_kind", "station", "clock", "units", "change"}
UNITS = dict(flow="CMS", length="m", rain="mm", rain_format="VOLUME")
SECTIONS = {"TITLE", "OPTIONS", "EVAPORATION", "RAINGAGES", "SUBCATCHMENTS", "SUBAREAS", "INFILTRATION",
            "JUNCTIONS", "OUTFALLS", "CONDUITS", "XSECTIONS", "TIMESERIES", "REPORT", "COORDINATES",
            "POLYGONS", "VERTICES"}
OPTIONS = {"FLOW_UNITS", "INFILTRATION", "FLOW_ROUTING", "START_DATE", "START_TIME", "END_DATE", "END_TIME",
           "REPORT_START_DATE", "REPORT_START_TIME", "REPORT_STEP", "WET_STEP", "DRY_STEP", "ROUTING_STEP",
           "VARIABLE_STEP", "THREADS", "ALLOW_PONDING", "LINK_OFFSETS", "INERTIAL_DAMPING", "NORMAL_FLOW_LIMITED"}
ID = r"[A-Za-z0-9_.-]{1,31}"


def validate(model, project, area):
    require(isinstance(model, dict) and model.keys() == FIELDS and type(model["schema_version"]) is int
            and model["schema_version"] == 1 and model["project_id"] == project.name
            and area and model["record_sha256"] == area["record_sha256"],
            "Bind the complete SWMM package to the selected project and current study revision.")
    for field in ("model_source", "model_license", "model_vintage", "coordinate_frame",
                  "rain_source", "rain_license", "station", "clock"):
        label(model[field])
    require(model["units"] == UNITS and model["model_kind"] in ("synthetic", "operator_model")
            and model["rain_kind"] in ("synthetic", "observed"), "Declare both sources and SI rainfall units.")
    require(re.fullmatch(r"UTC([+-]((0[0-9]|1[0-3]):[0-5][0-9]|14:00))?", model["clock"]),
            "Use one fixed clock for both files, UTC or UTC±HH:MM, without daylight transitions.")
    change = model["change"]
    require(isinstance(change, dict) and set(change) == {"conduit", "diameter_m"}
            and re.fullmatch(ID, label(change["conduit"])) and type(change["diameter_m"]) in (float, int)
            and 0.001 <= change["diameter_m"] <= 100, "Specify a conduit and smaller circular diameter in metres.")


def sections(lines):
    result = {}
    current = None
    for i, line in enumerate(lines):
        text = line.partition(";")[0].strip()
        if not text:
            continue
        require(not re.search(r"\b(?:nan|inf|infinity)\b", text, re.I), "Use finite model parameters.")
        if text.startswith("["):
            current = text[1:-1].upper()
            require(text.endswith("]") and current in SECTIONS and current not in result,
                    "Check section names. External files, hotstarts and duplicate sections are unsupported.")
            result[current] = []
        else:
            require(current and len(line) <= 1024, "Use short section rows.")
            result[current].append((i, text.split()))
    return result


def seconds(value):
    require(re.fullmatch(r"\d{1,2}:[0-5]\d:[0-5]\d", value), "Use HH:MM:SS time steps.")
    h, m, s = map(int, value.split(":"))
    return 3600 * h + 60 * m + s


def timing(src):
    options = {}
    for _, (key, value) in src["OPTIONS"]:
        key = key.upper()
        require(key in OPTIONS and key not in options, "Check supported SWMM options and duplicates.")
        options[key] = value.upper()
    require(options["FLOW_UNITS"] == "CMS" and options["FLOW_ROUTING"] == "DYNWAVE"
            and options["THREADS"] == "1" and float(options["VARIABLE_STEP"]) == 0
            and options["REPORT_STEP"] == "00:05:00", "Use CMS, DYNWAVE, one fixed-step thread and 5-minute reports.")
    routing, wet, dry = [seconds(options[k + "_STEP"]) for k in ("ROUTING", "WET", "DRY")]
    require(1 <= routing <= wet <= 300 and wet <= dry <= 3600, "Check bounded routing, wet and dry steps.")

    def at(key):
        return datetime.strptime(options[key + "_DATE"] + " " + options[key + "_TIME"], "%m/%d/%Y %H:%M:%S")

    start, end = at("START"), at("END")
    require(at("REPORT_START") == start and start.second == 0 and end.second == 0
            and timedelta(0) < end - start <= timedelta(days=1), "Report the full event of at most 24 hours.")
    return start, end


def forcing(src, rain, start, end):
    (_, gauge), = src["RAINGAGES"]
    (_, series), = src["TIMESERIES"]
    require(len(gauge) == 6 and re.fullmatch(ID, gauge[0]) and gauge[1] == "VOLUME"
            and gauge[2] in ("0:05", "0:15", "0:30", "1:00") and gauge[3] in ("1", "1.0")
            and gauge[4] == "TIMESERIES" and re.fullmatch(ID, gauge[5])
            and series == [gauge[5], "FILE", '"rain.dat"'], "Use one VOLUME gauge linked only to rain.dat.")
    require(all(row[1] == gauge[0] for _, row in src["SUBCATCHMENTS"]), "Check every catchment gauge.")
    interval = seconds(gauge[2] + ":00")
    expected = start
    values = []
    for line in rain.splitlines():
        date, time, depth = line.split()
        require(re.fullmatch(r"\d{2}/\d{2}/\d{4}", date) and re.fullmatch(r"\d{2}:\d{2}", time)
                and datetime.strptime(date + " " + time, "%m/%d/%Y %H:%M") == expected and expected < end,
                "Rainfall must cover every interval start exactly once in chronological order.")
        require(re.fullmatch(r"\d{1,4}(\.\d{1,3})?", depth), "Supply nonnegative millimetres with up to 3 decimals.")
        values.append(Decimal(depth))
        expected += timedelta(seconds=interval)
    require(expected == end and values, "Missing rainfall. Supply every interval, including explicit dry zeros.")
    return dict(gauge=gauge[0], series=gauge[5], interval_s=interval, intervals=len(values),
                start=start.isoformat(), end_exclusive=end.isoformat(), total_mm=float(sum(values)))


def prepare(text, rain, change):
    lines = text.splitlines(keepends=True)
    src = sections(lines)
    start, end = timing(src)
    event = forcing(src, rain, start, end)
    require(all(row[0] == "CONSTANT" for _, row in src.get("EVAPORATION", []))
            and all(row[0] in ("INPUT", "CONTROLS", "SUBCATCHMENTS", "NODES", "LINKS")
                    for _, row in src["REPORT"]), "Use constant evaporation and standard object reporting.")
    ids = {}
    for section in ("SUBCATCHMENTS", "JUNCTIONS", "OUTFALLS", "CONDUITS", "XSECTIONS"):
        keys = [row[0] for _, row in src[section]]
        require(1 <= len(keys) <= 64 and len({k.upper() for k in keys}) == len(keys)
                and all(re.fullmatch(ID, k) for k in keys), "Use 1 to 64 unique simple IDs per model section.")
        ids[section] = keys
    target = change["conduit"]
    require(target in ids["CONDUITS"] and set(ids["CONDUITS"]) == set(ids["XSECTIONS"]),
            "Check conduit and cross-section identities.")
    index, row = next(item for item in src["XSECTIONS"] if item[1][0] == target)
    require(row[1] == "CIRCULAR" and change["diameter_m"] < float(row[2]) < float("inf"),
            "Reduce an existing circular conduit diameter.")
    token = list(re.finditer(r"[^\s;]+", lines[index]))[2]
    lines[index] = lines[index][:token.start()] + str(change["diameter_m"]) + lines[index][token.end():]
    return "".join(lines), event, float(row[2]), ids


def package(project, area):
    try:
        root = directory(directory(project / "inputs") / "swmm")
        require({p.name for p in root.iterdir()} == FILES, "Missing rainfall or model files. " + PACKAGE)
        model = read_record(root / "binding.json", 8192)
        validate(model, project, area)
        inp = read_bytes(root / "model.inp", 262144)
        rain = read_bytes(root / "rain.dat", 32768)
        require(sha256(inp).hexdigest() == model["model_sha256"] and sha256(rain).hexdigest() == model["rain_sha256"],
                "Review the changed model or rainfall hash.")
        require(all(re.fullmatch(rb"[\t\r\n -~]+", raw) and not re.search(rb"\r(?!\n)", raw)
                    for raw in (inp, rain)), "Use plain ASCII inputs with LF or CRLF.")
        changed, event, diameter, ids = prepare(inp.decode(), rain.decode(), model["change"])
        identity = dict(binding=model, package_sha256=study_area.digest(model), rain=event,
                        runtime_limits=dict(seconds_per_scenario=35, memory_mib=1024, parallel_scenarios=1),
                        original_diameter_m=diameter, launcher=__version__)
        payload = dict(baseline=inp.decode(), changed=changed, rainfall=rain.decode(), ids=ids, event=event)
        return identity, payload
    except DatasetError:
        raise
    except (OSError, ValueError, LookupError, TypeError, ArithmeticError, RecursionError):
        raise DatasetError("Check SWMM fields, time steps, sections and rainfall rows. " + PACKAGE) from None


def native(gateway, payload):
    docker, context = gateway._session_target()
    require(docker and context, RUNTIME)
    cmd = [docker, "--context", context]
    endpoint = gateway._probe(cmd + ["context", "inspect", "--format", "{{.Endpoints.docker.Host}}", context])
    require(endpoint and endpoint.startswith(("unix:///", "npipe:////./pipe/")), RUNTIME)
    worker = Path(__file__).with_name("swmm_native.py").read_text(encoding="utf8")
    cmd += ["run", "--init", "--label", "urban-mcp.project-swmm=true", "--rm", "--pull", "never", "-i",
            "--network", "none", "--read-only",
            "--user", "65532:65532", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
            "--memory", "1g", "--cpus", "1", "--pids-limit", "64", "--tmpfs", "/tmp:rw,noexec,nosuid,size=96m",
            "--tmpfs", "/.config:rw,noexec,nosuid,size=1m,mode=1777", "--entrypoint", "python",
            "urban-mcp-swmm:dev", "-I", "-B", "-c", worker]
    try:
        result = subprocess.run(cmd, input=json.dumps(payload, allow_nan=False).encode(), timeout=85,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise DatasetError("SWMM replay failed. Check native model validity, balances, rainfall and runtime. "
                           + RUNTIME) from None


def replay(path, gateway, args=None):
    identity, payload = package(path, study_area.current(path))
    if args is not None:
        require(set(args) == {"project_id", "package_sha256"} and args["package_sha256"] == identity["package_sha256"],
                "Check readiness again for the current package.")
    results = native(gateway, dict(payload, export=args is not None))
    summaries, files = {}, {}
    for key in ("baseline", "changed"):
        row = results[key]
        summary = row["summary"]
        require(summary["model_sha256"] == sha256(payload[key].encode()).hexdigest()
                and summary["rain_sha256"] == identity["binding"]["rain_sha256"], "Native input digest mismatch.")
        summary["scenario_sha256"] = study_area.digest([identity["package_sha256"], key, summary["model_sha256"]])
        summaries[key] = summary
        if args is not None:
            for ext in ("rpt", "out"):
                data = base64.b64decode(row[ext], validate=True)
                require(sha256(data).hexdigest() == summary[ext + "_sha256"], "Native result digest mismatch.")
                files[key + "." + ext] = data
            files[key + ".json"] = json.dumps(row["details"], allow_nan=False).encode()
    report = dict(identity, scenarios=summaries, calibrated=False, forecast_admitted=False, limits=LIMITS,
                  change_in_reported_system_loss_m3=round(summaries["changed"]["system_flooding_loss_m3"]
                                                         - summaries["baseline"]["system_flooding_loss_m3"], 6))
    if args is not None:
        report["result_id"] = uuid4().hex
        services.publish_bundle(path, "swmm", report, files, False)
    return report
