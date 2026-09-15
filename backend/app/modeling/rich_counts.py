"""Regularized multi-stat count models with chronological research evaluation.

Artifacts are JSON, not executable pickles. All lines derive from one joint grid.
"""

import math
from datetime import timedelta
from types import SimpleNamespace

import numpy as np
from scipy.optimize import minimize

from app.modeling.core import baseline, market_probabilities, score_grid
from app.modeling.evaluation import probability_metrics
from app.modeling.team_context import load_history, snapshot
from app.modeling.training import DEFAULT_MARKETS, actual_outcome
from app.models import ModelArtifact
from app.services.evidence import now_utc


def matrix(records, names, medians, scales):
    values = np.array(
        [
            [r.get(k) if r.get(k) is not None else np.nan for k in names]
            for r in records
        ],
        dtype=float,
    )
    missing = ~np.isfinite(values)
    values = np.where(missing, medians, values)
    return np.column_stack(
        (
            np.ones(len(records)),
            np.clip((values - medians) / scales, -8, 8),
            missing.astype(float),
        )
    )


def fit(records, outcomes, penalty=30):
    names = sorted({k for row in records for k, v in row.items() if v is not None})
    # At least half the training fixtures must measure a field; missingness remains a feature.
    names = [
        k
        for k in names
        if sum(row.get(k) is not None for row in records) >= len(records) * 0.5
    ]
    values = np.array(
        [
            [r.get(k) if r.get(k) is not None else np.nan for k in names]
            for r in records
        ],
        float,
    )
    medians = np.nanmedian(values, axis=0)
    scales = np.nanstd(values, axis=0)
    scales = np.where(scales < 1e-6, 1, scales)
    x = matrix(records, names, medians, scales)
    y = np.asarray(outcomes, float)
    initial = np.zeros((x.shape[1], 2))
    initial[0] = np.log(np.maximum(y.mean(axis=0), 0.1))

    def objective(flat):
        beta = flat.reshape(x.shape[1], 2)
        eta = x @ beta
        mu = np.exp(np.clip(eta, -12, 8))
        loss = (mu - y * eta).sum() + penalty * np.square(beta[1:]).sum()
        gradient = x.T @ (mu - y)
        gradient[1:] += 2 * penalty * beta[1:]
        return float(loss), gradient.ravel()

    result = minimize(
        objective,
        initial.ravel(),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": 250, "ftol": 1e-8},
    )
    if not result.success or not np.isfinite(result.fun):
        raise ValueError("Multi-stat count fit did not converge")
    coefficients = result.x.reshape(x.shape[1], 2)
    return {
        "kind": "multi_stat_count_v1",
        "names": names,
        "medians": medians.tolist(),
        "scales": scales.tolist(),
        "weights": coefficients.tolist(),
        "alpha": 0.0,
        "rho": 0.0,
        "temperature": 1.0,
        "penalty": penalty,
        "training_matches": len(records),
        "calibrations": {},
    }


def predict(parameters, features):
    x = matrix(
        [features],
        parameters["names"],
        np.array(parameters["medians"]),
        np.array(parameters["scales"]),
    )
    means = np.exp(np.clip(x @ np.array(parameters["weights"]), -8, math.log(99)))
    return tuple(float(v) for v in means[0])


def distribution(parameters, features):
    h, a = predict(parameters, features)
    grid = score_grid(h, a, alpha=parameters.get("alpha", 0))
    grid = np.power(grid, 1 / parameters.get("temperature", 1))
    return grid / grid.sum()


def train_reconstructed(db, competition, family="goals", activate=False):
    at = now_utc()
    history = load_history(db, at)
    rows = []
    for r in history:
        if r["competition"] != competition or any(
            family not in r["values"][s] for s in ("home", "away")
        ):
            continue
        match = SimpleNamespace(
            id=r["id"],
            home_team_id=r["home"],
            away_team_id=r["away"],
            kickoff_utc=r["kickoff"],
        )
        context = snapshot(
            history, match, r["kickoff"] - timedelta(minutes=60), reconstructed=True
        )
        if min(context["coverage"][s]["matches"] for s in ("home", "away")) < 5:
            continue
        rows.append(
            {
                **r,
                "features": context["features"],
                "home_value": r["values"]["home"][family],
                "away_value": r["values"]["away"][family],
            }
        )
    if len(rows) < 120:
        raise ValueError(
            f"{competition}/{family}: need 120 usable historical fixtures; have {len(rows)}"
        )
    dates = sorted({r["kickoff"].date() for r in rows})
    bounds = [dates[int(len(dates) * fraction)] for fraction in (0.55, 0.7, 0.85)]
    parts = [
        [
            r
            for r in rows
            if (i == 0 or r["kickoff"].date() >= bounds[i - 1])
            and (i == 3 or r["kickoff"].date() < bounds[i])
        ]
        for i in range(4)
    ]
    train, tune, calibration, test = parts
    if min(map(len, parts)) < 15:
        raise ValueError(
            "Insufficient distinct chronological blocks for multi-stat training"
        )
    # Keep labels sufficiently old at each boundary too, not just the features.
    train = [
        r
        for r in train
        if r["kickoff"] + timedelta(hours=4) < tune[0]["kickoff"] - timedelta(hours=1)
    ]
    tune = [
        r
        for r in tune
        if r["kickoff"] + timedelta(hours=4)
        < calibration[0]["kickoff"] - timedelta(hours=1)
    ]
    calibration = [
        r
        for r in calibration
        if r["kickoff"] + timedelta(hours=4) < test[0]["kickoff"] - timedelta(hours=1)
    ]
    if min(map(len, (train, tune, calibration, test))) < 15:
        raise ValueError("Insufficient rows after applying label availability lag")
    markets = DEFAULT_MARKETS[family]
    target = markets[0]

    def evaluate(parameters, block):
        output = []
        for row in block:
            probabilities = market_probabilities(
                distribution(parameters, row["features"]), target
            )
            output.append(
                {
                    "p": probabilities,
                    "actual": actual_outcome(row, target),
                    "date": row["kickoff"].isoformat(),
                }
            )
        return probability_metrics(output)["log_loss"]

    candidates = []
    experiments = []
    # Test baseline performance separately; feature candidates use goals-only,
    # performance statistics, then full statistics/H2H. No arbitrary weighting.
    for group in ("goals_only", "performance", "all_stats_h2h"):

        def select(features, group=group):
            if group == "all_stats_h2h":
                return features
            terms = (
                ("goals", "strength", "rest", "matches")
                if group == "goals_only"
                else (
                    "goals",
                    "shots",
                    "corners",
                    "possession",
                    "pass",
                    "xg",
                    "strength",
                    "rest",
                    "matches",
                )
            )
            return {
                k: v
                for k, v in features.items()
                if any(term in k for term in terms) and "h2h" not in k
            }

        for penalty in (10.0, 100.0):
            try:
                parameters = fit(
                    [select(r["features"]) for r in train],
                    [[r["home_value"], r["away_value"]] for r in train],
                    penalty,
                )
                # Evaluate both Poisson and overdispersed count candidates.
                for alpha in (0.0,) if family == "goals" else (0.0, 0.1, 0.3):
                    candidate = {**parameters, "alpha": alpha}
                    loss = evaluate(candidate, tune)
                    candidates.append((loss, candidate, group))
                    experiments.append(
                        {
                            "features": group,
                            "penalty": penalty,
                            "alpha": alpha,
                            "tuning_log_loss": loss,
                        }
                    )
            except ValueError:
                continue
    if not candidates:
        raise ValueError("No multi-stat candidate converged")
    _, parameters, group = min(candidates, key=lambda c: c[0])
    # One temperature for the full distribution, preserving ordering across lines.
    parameters = dict(parameters)
    temperatures = []
    for temperature in (0.8, 1.0, 1.2, 1.5):
        parameters["temperature"] = temperature
        temperatures.append((evaluate(parameters, calibration), temperature))
    parameters["temperature"] = min(temperatures)[1]
    reports = {}
    for market in markets:
        predictions = []
        benchmarks = []
        for r in test:
            predictions.append(
                {
                    "p": market_probabilities(
                        distribution(parameters, r["features"]), market
                    ),
                    "actual": actual_outcome(r, market),
                    "date": r["kickoff"].isoformat(),
                }
            )
            past = [
                {**h, "available_at": h["kickoff"] + timedelta(hours=4)}
                for h in rows
                if h["kickoff"] + timedelta(hours=4) < r["kickoff"] - timedelta(hours=1)
            ]
            h, a = baseline(
                past, r["kickoff"] - timedelta(hours=1), r["home"], r["away"]
            )
            benchmarks.append(
                {**predictions[-1], "p": market_probabilities(score_grid(h, a), market)}
            )
        reports[market] = {
            "model": probability_metrics(predictions),
            "baseline": probability_metrics(benchmarks),
        }
    artifact = ModelArtifact(
        id=f"multi-{family}-{competition}-{at.strftime('%Y%m%dT%H%M%S%f')}",
        competition_id=competition,
        family=family,
        trained_at=at,
        data_cutoff=at,
        parameters=parameters,
        promoted=activate,
        metrics={
            "evaluation_mode": "reconstructed_4h_lag",
            "validated_markets": [],
            "selected_feature_group": group,
            "assumptions": "Final corrected historical statistics; assumed 4h post-kickoff availability. Not a prospective or bookmaker-return backtest.",
            "split_dates": [str(d) for d in bounds],
            "split_counts": [len(p) for p in (train, tune, calibration, test)],
            "experiments": experiments,
            "markets": reports,
            "training_observation_ids": [
                i for r in train for i in r["observation_ids"]
            ],
            "training_stat_ids": [i for r in train for i in r["stat_ids"]],
        },
    )
    db.add(artifact)
    db.commit()
    return artifact
