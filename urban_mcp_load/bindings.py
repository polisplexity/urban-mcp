"""Round-trip each complete profile through two unmodified time-series APIs."""
from functools import lru_cache

import opendssdirect as odd
import pandas as pd
from pandapower.timeseries.data_sources.frame_data import DFData

from . import profiles


def round_trip(watts, minutes):
    """Use only generated numeric column IDs and fixed internal DSS shape names."""
    names = list(watts)
    n = len(watts[names[0]])
    frame = pd.DataFrame({i: [v / 1_000_000 for v in watts[name]] for i, name in enumerate(names)})
    source = DFData(frame)
    mw = source.get_time_step_value(list(range(n)), list(range(len(names))))
    ctx = odd.dss.NewContext()
    # The DSS engine needs a circuit namespace to own load shapes. No power flow is solved.
    ctx.Text.Command("new circuit.profiles")
    shape = ctx.LoadShape
    result = {}
    for i, name in enumerate(names):
        shape.New(f"profile{i}")
        shape.Npts(n)
        shape.HrInterval(minutes / 60)
        shape.UseActual(True)
        shape.PMult([v / 1000 for v in watts[name]])
        kw = shape.PMult()
        profiles.require(shape.Npts() == n == len(kw) and shape.UseActual()
                         and shape.HrInterval() == minutes / 60, "DSS interval mismatch")
        recovered = []
        for j, value in enumerate(watts[name]):
            a, b = float(mw[j, i]) * 1_000_000, kw[j] * 1000
            profiles.require(abs(a - value) < 1e-5 and abs(b - value) < 1e-5, "Load unit mismatch")
            recovered.append(round(b))
        result[name] = recovered
    return result


@lru_cache(maxsize=1)
def reference():
    watts, flags = profiles.reference()
    return round_trip(watts, 60), flags


def supplied(start_utc, interval_minutes, unit, series):
    start, watts = profiles.operator(start_utc, interval_minutes, unit, series)
    recovered = round_trip(watts, interval_minutes)
    result = profiles.summary(start, interval_minutes, recovered,
                              [set() for _ in range(len(next(iter(watts.values()))))], False)
    result.update(source="Caller-supplied mean active power", input_unit=unit,
                  quality="Complete aligned series required. Quality flags are not supplied.")
    return result
