"""Run one pinned office model. Accept no user-supplied model, files or commands."""
from calendar import monthrange
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import math
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock

ROOT = Path("/opt/ep")
PROGRAM = ROOT / "energyplus-25.2.0"
MODEL = ROOT / "ExampleFiles/RefBldgSmallOfficeNew2004_Chicago.idf"
WEATHER = ROOT / "WeatherData/USA_IL_Chicago-OHare.Intl.AP.725300_TMY3.epw"
MODEL_SHA = "335a1739b7e08748f7aa75900f43c2183d4649ab667cd6dda780275297fcc33d"
WEATHER_SHA = "3cc3dc0c7bcc93e7203e8d9aab657d384315f5a0c86cdede23f792d437a0309f"
VERSION = "25.2.0-cf7368216c"
OPTIONS = (45, 60, 75, 90)
METERS = {
    "Electricity:Facility": "electricity_kwh",
    "NaturalGas:Facility": "gas_kwh",
    "InteriorLights:Electricity": "lighting_kwh",
    "Cooling:Electricity": "cooling_electricity_kwh",
    "Heating:NaturalGas": "heating_gas_kwh",
    "Fans:Electricity": "fans_kwh",
    "InteriorEquipment:Electricity": "equipment_kwh",
}
JOULES_PER_KWH = 3600000
LOCK = Lock()


@dataclass(frozen=True)
class Run:
    percent: int
    model_sha: str
    warnings: int
    hours: list[dict]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate(percent):
    require(type(percent) is int and percent in OPTIONS, "weekday_percent must be 45, 60, 75 or 90")


def schedule(data, percent):
    validate(percent)
    require(sha256(data).hexdigest() == MODEL_SHA, "Unexpected office model")
    original = b"Until: 17:00,0.9,"
    require(data.count(original) == 1, "Expected a unique weekday schedule value")
    replacement = f"Until: 17:00,{percent / 100},".encode("ascii")
    return data.replace(original, replacement, 1)


def completion(end):
    match = re.search(r"EnergyPlus Completed Successfully--\s+(\d+) Warning;\s+0 Severe Errors;", end)
    require(match, "Missing successful native completion or severe errors")
    return int(match.group(1))


def calendar_keys():
    # The model's annual period starts on Sunday and the engine emits 2017 labels.
    return [(m, d, h) for m in range(1, 13)
            for d in range(1, monthrange(2017, m)[1] + 1) for h in range(1, 25)]


def parse_meters(text):
    """Read summed hourly joules and reconcile facility totals to monthly meter rows."""
    header, sep, body = text.partition("End of Data Dictionary")
    require(sep and VERSION in header.splitlines()[0] and "\nEnd of Data\n" in body,
            "Missing or unexpected native meter file")
    hourly, monthly = {}, {}
    for line in header.splitlines():
        match = re.match(r"^(\d+),\d+,([^ ]+) \[J\] !(Hourly|Monthly)\b", line)
        if not match or match[2] not in METERS:
            continue
        destination = hourly if match[3] == "Hourly" else monthly
        destination[match[1]] = METERS[match[2]]
    required = set(METERS.values())
    facility = {"electricity_kwh", "gas_kwh"}
    require(len(hourly) == len(required) and set(hourly.values()) == required and
            set(monthly.values()) == facility, "Meter dictionary mismatch")

    rows, months = [], {}
    current = None
    environments = 0
    for line in body.strip().splitlines():
        if line == "End of Data":
            break
        key, *fields = line.split(",")
        if key == "1":
            environments += 1
            require(fields[0] == "ANNUAL", "Unexpected environment")
        elif key == "2":
            require(float(fields[5]) == 0 and float(fields[6]) == 60, "Incomplete hourly interval")
            current = dict(month=int(fields[1]), day=int(fields[2]), hour_end=int(fields[4]),
                           dst=int(fields[3]), day_type=fields[7].strip())
            rows.append(current)
        elif key == "4":
            month = int(fields[1])
            require(month not in months, "Duplicate monthly interval")
            current = months[month] = {}
        elif key in hourly or key in monthly:
            is_hour = key in hourly
            require(current is not None and ("day" in current) == is_hour, "Unexpected meter interval")
            name = (hourly if is_hour else monthly)[key]
            value = float(fields[0]) / JOULES_PER_KWH
            require(name not in current and math.isfinite(value) and value >= 0, "Invalid meter value")
            current[name] = value

    require(environments == 1 and [(r["month"], r["day"], r["hour_end"]) for r in rows]
            == calendar_keys(), "Expected 8760 ordered hourly intervals")
    require(all(required <= r.keys() for r in rows), "Missing hourly meter")
    require(set(months) == set(range(1, 13)), "Missing monthly interval")
    for m, monthly_row in months.items():
        for name in facility:
            total = math.fsum(r[name] for r in rows if r["month"] == m)
            require(name in monthly_row and math.isclose(total, monthly_row[name], rel_tol=1e-8),
                    "Hourly and monthly facility meters disagree")
    return rows


@lru_cache(maxsize=4)
def simulate(percent):
    model = schedule(MODEL.read_bytes(), percent)
    require(sha256(WEATHER.read_bytes()).hexdigest() == WEATHER_SHA, "Unexpected weather file")
    with TemporaryDirectory() as workspace:
        path = Path(workspace)
        (path / "office.idf").write_bytes(model)
        result = subprocess.run([str(PROGRAM), "--annual", "-w", str(WEATHER), "-d", workspace,
                                 "office.idf"], cwd=workspace, timeout=120, capture_output=True)
        require(result.returncode == 0, "Native solver failed")
        warnings = completion((path / "eplusout.end").read_text())
        hours = parse_meters((path / "eplusout.mtr").read_text())
        return Run(percent, sha256(model).hexdigest(), warnings, hours)


def run(percent):
    validate(percent)
    with LOCK:
        return simulate(percent)
