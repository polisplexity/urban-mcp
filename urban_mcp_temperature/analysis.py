"""Paired descriptive statistics using the source date and hour as a joint key."""
from calendar import monthrange
from datetime import date

from .source import Table


def header(table, month):
    if type(month) is not int or not 1 <= month <= 12:
        raise ValueError("month must be an integer from 1 to 12")
    return {
        "source": table.label, "period": f"2024-{month:02d}", "unit": "degC",
        "clock": "FECHA and HORA 1 to 24 as published, including 24 on the same date.",
        "limits": "Point observations only. Missingness may bias results. No spatial or causal inference.",
    }


def slots(month, hour=None):
    if hour is not None and (type(hour) is not int or not 1 <= hour <= 24):
        raise ValueError("hour must be a label from 1 to 24")
    return [(date(2024, month, day), h)
            for day in range(1, monthrange(2024, month)[1] + 1)
            for h in ([hour] if hour else range(1, 25))]


def catalog(table: Table, month):
    info = header(table, month)
    keys = slots(month)
    present = [table.rows[k] for k in keys if k in table.rows]
    return dict(info, expected_per_station=len(keys), absent_rows=len(keys) - len(present),
                observations={code: sum(r[i] is not None for r in present)
                              for i, code in enumerate(table.codes)})


def paired(table, month, left, right, hour):
    if left not in table.codes or right not in table.codes or left == right:
        raise ValueError("Use two distinct codes from temperature_stations")
    i, j = table.codes.index(left), table.codes.index(right)
    keys = slots(month, hour)
    gaps = dict(absent_rows=0, missing_left_only=0, missing_right_only=0, missing_both=0)
    pairs = []
    days = set()
    for key in keys:
        if key not in table.rows:
            gaps["absent_rows"] += 1
            continue
        row = table.rows[key]
        a, b = row[i], row[j]
        if a is None and b is None:
            gaps["missing_both"] += 1
        elif a is None:
            gaps["missing_left_only"] += 1
        elif b is None:
            gaps["missing_right_only"] += 1
        else:
            pairs.append((a, b))
            days.add(key[0])

    n = len(pairs)
    differences = sorted(a - b for a, b in pairs)

    def average(values):
        return round(sum(values) / (10 * n), 4) if n else None

    def percentile(p):
        return differences[(n * p - 1) // 100] / 10 if n else None

    return dict(hour=hour, expected=len(keys), paired=n, days_with_pairs=len(days), **gaps,
                coverage_pct=round(100 * n / len(keys), 2),
                left_mean=average(a for a, _ in pairs), right_mean=average(b for _, b in pairs),
                mean_difference=average(differences), p10=percentile(10), p90=percentile(90),
                left_warmer=sum(d > 0 for d in differences), tied=differences.count(0),
                right_warmer=sum(d < 0 for d in differences))


def context(table, month, left, right):
    return dict(header(table, month), left=left, right=right,
                method="Matched slots only. Left minus right. Nearest-rank P10 and P90 describe "
                       "observed differences, not confidence limits. Hours are correlated.")


def compare(table: Table, month, left, right, hour=None):
    return dict(context(table, month, left, right), result=paired(table, month, left, right, hour))


def profile(table: Table, month, left, right):
    return dict(context(table, month, left, right),
                by_hour=[paired(table, month, left, right, h) for h in range(1, 25)])
