"""Report heating fuel separately from electricity, with paired reference results."""
from math import fsum

from . import engine


def info(run):
    return {
        "reference": "DOE small office, new construction 90.1-2004, Chicago, one story",
        "geometry": "Five occupied zones plus attic, approximately 511 m2",
        "engine": f"EnergyPlus version {engine.VERSION}",
        "weather": "Chicago O'Hare TMY3 725300, typical year, not a historical observation",
        "weather_sha256": engine.WEATHER_SHA,
        "model_sha256": run.model_sha,
        "weekday_percent": run.percent,
        "schedule": "BLDG_LIGHT_SCH weekday 08:00 to 17:00, percent of installed lighting. Reference 90.",
        "hours": len(run.hours),
        "native_warnings": run.warnings,
        "limits": "Reference simulation only. Review low-temperature DX coil and possible frost "
                  "warnings, pump input and unavailable outputs. No calibrated savings, bills or "
                  "lighting quality. End uses overlap facility totals. Gas is fuel input in kWh.",
    }


def peak(rows):
    hour = max(rows, key=lambda r: r["electricity_kwh"])
    return {**{k: hour[k] for k in ("month", "day", "hour_end", "day_type", "dst")},
            "hourly_average_kw": round(hour["electricity_kwh"], 4)}


def totals(rows):
    return {k: round(fsum(r[k] for r in rows), 4) for k in engine.METERS.values()}


def in_month(run, month):
    return [r for r in run.hours if r["month"] == month]


def profile(weekday_percent):
    run = engine.run(weekday_percent)
    months = []
    for month in range(1, 13):
        rows = in_month(run, month)
        months.append(dict(month=month, hours=len(rows), peak=peak(rows), **totals(rows)))
    return dict(info(run), annual=totals(run.hours), months=months)


def compare(weekday_percent):
    engine.validate(weekday_percent)
    reference = engine.run(90)
    scenario = engine.run(weekday_percent)
    a, b = totals(reference.hours), totals(scenario.hours)
    return dict(info(scenario), reference_warnings=reference.warnings,
                reference_model_sha256=reference.model_sha, reference=a, scenario=b,
                scenario_minus_reference_kwh={k: round(b[k] - a[k], 4) for k in a},
                reference_peak=peak(reference.hours), scenario_peak=peak(scenario.hours))


def peak_day(weekday_percent, month):
    engine.require(type(month) is int and 1 <= month <= 12, "month must be 1 through 12")
    run = engine.run(weekday_percent)
    rows = in_month(run, month)
    selected = peak(rows)
    hourly = [dict(hour_end=r["hour_end"], **totals([r]))
              for r in rows if r["day"] == selected["day"]]
    return dict(info(run), peak=selected, hourly=hourly,
                clock="Hour ending 1 to 24, model calendar. DST flag follows native output. "
                      "First maximum hourly average, not instantaneous or billing demand.")
