"""Expanding-window research replay with a frozen model per test month."""

from datetime import timedelta

from app.modeling.core import (
    baseline,
    expected_counts,
    fit_model,
    market_probabilities,
    score_grid,
)
from app.modeling.data import training_rows
from app.modeling.evaluation import paired_loss_interval, probability_metrics
from app.modeling.training import DEFAULT_MARKETS, actual_outcome
from app.services.evidence import now_utc
from app.services.quotes import latest_batches, market_consensus


def walk_forward(db, competition, family="goals", window_days=30, min_train=100):
    rows = training_rows(db, now_utc(), competition, family)
    if not rows:
        return {"folds": [], "reason": "No observed results/statistics", "models": {}}
    kinds = (
        ("poisson", "dixon_coles")
        if family == "goals"
        else ("poisson", "negative_binomial")
    )
    start = rows[0]["kickoff"] + timedelta(days=180)
    end = rows[-1]["kickoff"]
    records = {}
    folds = []
    while start <= end:
        stop = start + timedelta(days=window_days)
        train = training_rows(db, start, competition, family)
        test = [r for r in rows if start <= r["kickoff"] < stop]
        if len(train) < min_train or not test:
            start = stop
            continue
        fold = {
            "from": start.isoformat(),
            "to": stop.isoformat(),
            "train": len(train),
            "test": len(test),
            "fit_failures": [],
        }
        for kind in kinds:
            try:
                parameters = fit_model(train, start, kind)
            except ValueError:
                fold["fit_failures"].append(kind)
                continue
            for row in test:
                decision = row["kickoff"] - timedelta(minutes=1)
                try:
                    lh, la = expected_counts(parameters, row["home"], row["away"])
                    grid = score_grid(lh, la, parameters["rho"], parameters["alpha"])
                except ValueError:
                    continue
                bh, ba = baseline(train, decision, row["home"], row["away"])
                base_grid = score_grid(bh, ba)
                batches = latest_batches(db, row["id"], decision)
                for market in DEFAULT_MARKETS[family]:
                    p = market_probabilities(grid, market)
                    records.setdefault(kind + "/" + market, []).append(
                        {
                            "id": row["id"],
                            "date": row["kickoff"].isoformat(),
                            "actual": actual_outcome(row, market),
                            "p": p,
                            "baseline": market_probabilities(base_grid, market),
                            "market": market_consensus(batches, market),
                        }
                    )
        folds.append(fold)
        start = stop
    models = {
        key: {
            "model": probability_metrics(value),
            "baseline": probability_metrics([dict(r, p=r["baseline"]) for r in value]),
            "market": probability_metrics(
                [dict(r, p=r["market"]) for r in value if r["market"]]
            ),
            "loss_difference_95": paired_loss_interval(value),
        }
        for key, value in records.items()
    }
    return {
        "competition": competition,
        "family": family,
        "folds": folds,
        "models": models,
        "reason": None
        if folds
        else "No chronological training windows have sufficient originally available observations",
        "purpose": "Research comparison only; no promotion, hypothetical profit claims or future data in training",
    }
