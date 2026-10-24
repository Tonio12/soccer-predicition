"""Metrics with dates, samples and uncertainty; no invented returns without archived odds."""

import math

import numpy as np


def wilson(successes, n, z=1.96):
    if not n:
        return None
    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [max(0.0, center - half), min(1.0, center + half)]


def rps(p, actual, order=None):
    """Ranked probability score: squared cumulative error over the ordered outcomes."""
    if order is None:
        order = (
            ["home", "draw", "away"]
            if set(p) == {"home", "draw", "away"}
            else sorted(p)
        )
    cumulative_p = cumulative_y = total = 0.0
    for key in order[:-1]:
        cumulative_p += p[key]
        cumulative_y += float(key == actual)
        total += (cumulative_p - cumulative_y) ** 2
    return total / (len(order) - 1)


def probability_metrics(records):
    if not records:
        return {
            "n": 0,
            "log_loss": None,
            "brier": None,
            "rps": None,
            "accuracy": None,
            "calibration": [],
        }
    losses = []
    briers = []
    rpss = []
    hits = 0
    bins = {}
    for r in records:
        p = r["p"]
        y = r["actual"]
        losses.append(-math.log(max(1e-12, p[y])))
        briers.append(sum((v - float(k == y)) ** 2 for k, v in p.items()))
        rpss.append(rps(p, y))
        hits += max(p, key=p.get) == y
        for k, v in p.items():
            slot = bins.setdefault((k, min(9, int(v * 10))), [])
            slot.append((v, int(k == y)))
    calibration = [
        {
            "selection": k,
            "bin": b,
            "n": len(items),
            "predicted": sum(p for p, y in items) / len(items),
            "observed": sum(y for p, y in items) / len(items),
            "observed_95_interval": wilson(sum(y for p, y in items), len(items)),
        }
        for (k, b), items in sorted(bins.items())
    ]
    return {
        "n": len(records),
        "log_loss": float(np.mean(losses)),
        "brier": float(np.mean(briers)),
        "rps": float(np.mean(rpss)),
        "accuracy": hits / len(records),
        "calibration": calibration,
        "start": min(r["date"] for r in records),
        "end": max(r["date"] for r in records),
    }


def paired_loss_interval(records, benchmark="baseline", draws=1000):
    # Resample whole match days: selections from the same event/day are not independent trials.
    days = {}
    for r in records:
        if not r.get(benchmark):
            continue
        delta = -math.log(max(1e-12, r["p"][r["actual"]])) + math.log(
            max(1e-12, r[benchmark][r["actual"]])
        )
        days.setdefault(r["date"][:10], []).append(delta)
    if len(days) < 10:
        return None
    blocks = list(days.values())
    rng = np.random.default_rng(20260915)
    means = []
    for _ in range(draws):
        selected = [blocks[i] for i in rng.integers(0, len(blocks), len(blocks))]
        means.append(sum(map(sum, selected)) / sum(map(len, selected)))
    return [float(x) for x in np.quantile(means, [0.025, 0.975])]


def benchmark_interval(records, benchmark="bookmaker", draws=1000):
    """Paired day-block interval of log loss versus the benchmark.

    Each record carries the benchmark's probabilities under `r[benchmark]`; negative
    values favour the served probabilities.
    """
    return paired_loss_interval(records, benchmark=benchmark, draws=draws)


def selection_metrics(records):
    if not records:
        return {
            "n": 0,
            "roi": None,
            "max_drawdown_units": None,
            "mean_clv": None,
            "roi_95_interval": None,
        }
    returns = np.array([r["return_multiplier"] - 1 for r in records])
    curve = np.r_[0, np.cumsum(returns)]
    peak = np.maximum.accumulate(curve)
    by_day = {}
    for row, value in zip(records, returns):
        by_day.setdefault(row["date"][:10], []).append(value)
    blocks = list(by_day.values())
    rng = np.random.default_rng(42)
    samples = []
    if len(blocks) >= 10:
        for _ in range(1000):
            batch = [blocks[i] for i in rng.integers(0, len(blocks), len(blocks))]
            samples.append(sum(map(sum, batch)) / sum(map(len, batch)))
    clv = [
        r["closing_probability"] * r["odds"] - 1
        for r in records
        if r.get("closing_probability") is not None
    ]
    return {
        "n": len(records),
        "roi": float(returns.mean()),
        "max_drawdown_units": float((peak - curve).max()),
        "mean_clv": float(np.mean(clv)) if clv else None,
        "roi_95_interval": [float(v) for v in np.quantile(samples, [0.025, 0.975])]
        if samples
        else None,
    }
