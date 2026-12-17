"""Bounded arrival profiles and explicit assumptions for the two-counter experiment."""
from urban_mcp_sensor import counts

RULES = ("random_line", "shorter_line", "shared_line")
SCOPE = ("Synthetic queues at two identical counters starting empty. "
         "No measured queues, calibrated behavior or staffing recommendation.")


def profile(date_cet=None, arrivals=None):
    if (date_cet is None) == (arrivals is None):
        raise ValueError("Choose exactly one of date_cet and arrivals")
    if date_cet is not None:
        source = counts.day(date_cet)
        rows = source["rows"][28:40]
        arrivals = [r["count"] for r in rows]
        info = dict(origin="Hamburg count pattern", date_cet=date_cet, local_time="07:00–10:00 CET",
                    **{k: source[k] for k in ("source", "station", "stream", "license", "snapshot")})
        info["credit"] = source["credit"] + " Morning counts used as synthetic arrivals."
    else:
        info = dict(origin="supplied scenario counts", local_time=None)
    if not isinstance(arrivals, list) or not 1 <= len(arrivals) <= 16:
        raise ValueError("Supply 1 to 16 consecutive quarter hours")
    if any(type(n) is not int or not 0 <= n <= 200 for n in arrivals) or sum(arrivals) > 800:
        raise ValueError("Use integer counts from 0 to 200, at most 800 total, without gaps")
    return dict(info, arrivals=arrivals, total=sum(arrivals), scope=SCOPE)


def settings(service_seconds, pattern, seed):
    if type(service_seconds) is not int or not 5 <= service_seconds <= 180:
        raise ValueError("Service time must be 5 to 180 whole seconds")
    if pattern not in ("spread", "batch"):
        raise ValueError("Choose spread or batch for arrivals")
    if type(seed) is not int or not 1 <= seed <= 10000:
        raise ValueError("Seed must be an integer from 1 to 10000")


def schedule(arrivals, pattern):
    for index, n in enumerate(arrivals):
        for j in range(n):
            offset = 0 if pattern == "batch" else (2 * j + 1) * 900 // (2 * n)
            yield index, index * 900 + offset


def summary(waits):
    n = len(waits)
    return dict(arrivals=n, waited=sum(w > 0 for w in waits),
                total_wait_seconds=sum(waits),
                mean_wait_seconds=round(sum(waits) / n, 3) if n else None,
                p95_wait_seconds=sorted(waits)[(95 * n - 1) // 100] if n else None,
                maximum_wait_seconds=max(waits, default=None))
