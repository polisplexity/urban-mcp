"""Mesa activation in arrival order. No motion, identities or observed choice data."""
from collections import deque

from mesa import Agent, Model

from .profiles import RULES, profile, schedule, settings, summary


class Visitor(Agent):
    def __init__(self, model, bucket, at):
        super().__init__(model)
        self.bucket = bucket
        self.at = at

    def join(self):
        m = self.model
        for queue in m.lines:
            while queue and queue[0] <= self.at:
                queue.popleft()
        # Consume one bit for every arrival, even when there is no tie.
        choice = m.random.getrandbits(1)
        if m.rule == "shorter_line":
            sizes = [len(q) for q in m.lines]
            if sizes[0] != sizes[1]:
                choice = sizes.index(min(sizes))
        elif m.rule == "shared_line":
            # FCFS in a single line assigns the first available counter.
            free = [q[-1] if q else self.at for q in m.lines]
            choice = free.index(min(free))
        line = m.lines[choice]
        start = line[-1] if line else self.at
        line.append(start + m.service_seconds)
        m.waits[self.bucket].append(start - self.at)
        m.served[choice] += 1


class Counters(Model):
    def __init__(self, arrivals, service_seconds, pattern, seed, rule):
        super().__init__(seed=seed)
        self.rule = rule
        self.service_seconds = service_seconds
        self.lines = [deque(), deque()]
        self.served = [0, 0]
        self.waits = [[] for _ in arrivals]
        for bucket, at in schedule(arrivals, pattern):
            Visitor(self, bucket, at)

    def step(self):
        self.agents.do("join")
        self.running = False


def simulate(arrivals, service_seconds, pattern, seed, rule, detail=True):
    model = Counters(arrivals, service_seconds, pattern, seed, rule)
    model.step()
    if model.steps != 1 or list(map(len, model.waits)) != arrivals or sum(model.served) != sum(arrivals):
        raise RuntimeError("Arrival conservation failed")
    waits = [w for batch in model.waits for w in batch]
    finish = max((q[-1] for q in model.lines if q), default=0)
    result = dict(summary(waits), served_by_counter=model.served,
                  seconds_beyond_horizon=max(0, finish - 900 * len(arrivals)))
    if detail:
        result["by_arrival_quarter"] = [summary(batch) for batch in model.waits]
    return result


def compare(date_cet=None, arrivals=None, service_seconds=60, pattern="spread", seed=1):
    settings(service_seconds, pattern, seed)
    info = profile(date_cet, arrivals)
    rules = {k: simulate(info["arrivals"], service_seconds, pattern, seed, k) for k in RULES}
    return dict(info, service_seconds=service_seconds, pattern=pattern, seed=seed, rules=rules)


def sweep(date_cet=None, arrivals=None, service_seconds=60, pattern="spread"):
    settings(service_seconds, pattern, 1)
    info = profile(date_cet, arrivals)
    series = {}
    for rule in RULES:
        seeds = range(1, 2) if rule == "shared_line" else range(1, 21)
        runs = [simulate(info["arrivals"], service_seconds, pattern, seed, rule, False) for seed in seeds]
        totals = [r["total_wait_seconds"] for r in runs]
        series[rule] = dict(total_wait_seconds=totals, minimum=min(totals), maximum=max(totals),
                            pooled_mean_wait_seconds=round(sum(totals) / (len(runs) * info["total"]), 3)
                            if info["total"] else None)
    return dict(info, service_seconds=service_seconds, pattern=pattern, rules=series,
                design="Seeds 1 through 20 in order for both separate-line rules. "
                       "One deterministic shared-line run. No statistical confidence claim.")
