"""Chronological model selection, separate calibration, final untouched holdout."""

import hashlib
import math
from datetime import timedelta

import numpy as np
from scipy.optimize import minimize

from app.config import settings
from app.modeling.core import (
    baseline,
    expected_counts,
    fit_model,
    market_probabilities,
    score_grid,
)
from app.modeling.data import training_rows
from app.modeling.evaluation import paired_loss_interval, probability_metrics
from app.modeling.features import features_as_of
from app.models import Match, ModelArtifact
from app.services.evidence import now_utc, utc
from app.services.market_specs import parse_market
from app.services.quotes import latest_batches, market_consensus

DEFAULT_MARKETS = {
    "goals": ["1x2", "btts", "goals_ou_1.5", "goals_ou_2.5", "goals_ou_3.5"],
    "corners": [
        "corners_ou_8.5",
        "corners_ou_9.5",
        "corners_ou_10.5",
        "corners_home_ou_4.5",
        "corners_away_ou_4.5",
        "corners_most",
    ],
    "shots": [
        "shots_ou_22.5",
        "shots_home_ou_10.5",
        "shots_away_ou_10.5",
        "shots_most",
    ],
    "shots_on_target": [
        "shots_on_target_ou_8.5",
        "shots_on_target_home_ou_3.5",
        "shots_on_target_away_ou_3.5",
    ],
    "goal_kicks": ["goal_kicks_ou_15.5"],
    "saves": [
        "saves_ou_5.5",
        "saves_home_ou_2.5",
        "saves_home_ou_3.5",
        "saves_away_ou_2.5",
        "saves_away_ou_3.5",
    ],
    "offsides": [
        "offsides_ou_3.5",
        "offsides_home_ou_1.5",
        "offsides_away_ou_1.5",
    ],
}


def actual_outcome(row, market):
    spec = parse_market(market)
    h, a = row["home_value"], row["away_value"]
    if market == "1x2" or spec.scope == "most":
        return "home" if h > a else "away" if a > h else "draw"
    if market == "btts":
        return "yes" if h > 0 and a > 0 else "no"
    value = h if spec.scope == "home" else a if spec.scope == "away" else h + a
    return "over" if value > spec.line else "under"


def apply_calibration(raw, market, config):
    from app.services.poisson import calibrated_probabilities

    return calibrated_probabilities(raw, market, config)


def fit_calibration(records):
    if len(records) < 30:
        return {"market_weight": 0.0, "temperature": 1.0, "lower_bins": {}}
    with_market = sum(r.get("market") is not None for r in records)

    def loss(x):
        config = {"market_weight": float(x[0]), "temperature": float(x[1])}
        return np.mean(
            [
                -math.log(
                    max(
                        1e-12,
                        apply_calibration(r["raw"], r.get("market"), config)[
                            r["actual"]
                        ],
                    )
                )
                for r in records
            ]
        )

    result = minimize(
        loss,
        [0.0, 1.0],
        bounds=[(0, 0.8) if with_market >= 30 else (0, 0), (0.5, 3)],
        method="L-BFGS-B",
    )
    if not result.success:
        return {"market_weight": 0.0, "temperature": 1.0, "lower_bins": {}}
    return {
        "market_weight": float(result.x[0]),
        "temperature": float(result.x[1]),
        "lower_bins": {},
    }


def train_candidate(db, competition, family="goals", as_of=None):
    at = utc(as_of or now_utc())
    rows = training_rows(db, at, competition, family)
    if len(rows) < 150:
        raise ValueError(
            f"{competition}/{family}: need at least 150 observed matches, have {len(rows)}"
        )
    dates = sorted({r["kickoff"].date() for r in rows})
    boundaries = [dates[int(len(dates) * f)] for f in (0.5, 0.65, 0.8)]
    train = [r for r in rows if r["kickoff"].date() < boundaries[0]]
    tune = [r for r in rows if boundaries[0] <= r["kickoff"].date() < boundaries[1]]
    calibrate = [
        r for r in rows if boundaries[1] <= r["kickoff"].date() < boundaries[2]
    ]
    test = [r for r in rows if r["kickoff"].date() >= boundaries[2]]
    if min(map(len, (train, tune, calibrate, test))) < 15:
        raise ValueError("Insufficient distinct chronological blocks")
    tune_end = min(r["kickoff"] for r in calibrate) - timedelta(minutes=1)
    calibration_end = min(r["kickoff"] for r in test) - timedelta(minutes=1)
    fit_at = min(r["kickoff"] for r in tune) - timedelta(minutes=1)
    # Reconstruct each stage from its own observations, including pre-correction values.
    train = training_rows(db, fit_at, competition, family)
    tune = [
        r
        for r in training_rows(db, tune_end, competition, family)
        if boundaries[0] <= r["kickoff"].date() < boundaries[1]
    ]
    calibrate = [
        r
        for r in training_rows(db, calibration_end, competition, family)
        if boundaries[1] <= r["kickoff"].date() < boundaries[2]
    ]
    if len(train) < 30:
        raise ValueError(
            "Historical availability does not support this backtest. Collect forward observations or import a timestamped archive."
        )
    if not tune or len(calibrate) < 30:
        raise ValueError(
            "Insufficient labels available before calibration/test cutoffs"
        )
    for row in train + tune + calibrate + test:
        match = db.get(Match, row["id"])
        row["features"] = features_as_of(
            db, rows, match, row["kickoff"] - timedelta(minutes=1)
        )
    kinds = (
        ["poisson", "dixon_coles"]
        if family == "goals"
        else ["poisson", "negative_binomial"]
    )
    feature_sets = [(), ("rest_delta",)]
    for name in ("xg_delta", "lineup_delta"):
        if sum(name in r["features"] for r in train) >= 0.8 * len(train):
            feature_sets.append(("rest_delta", name))
    markets = DEFAULT_MARKETS[family]
    target = markets[0]

    def forecast_rows(parameters, block, market, training):
        output = []
        for row in block:
            cutoff = row["kickoff"] - timedelta(minutes=1)
            available = [
                r
                for r in training
                if r["available_at"] <= cutoff and r["kickoff"] < cutoff
            ]
            if not available:
                continue
            try:
                lh, la = expected_counts(
                    parameters, row["home"], row["away"], row["features"]
                )
                raw = market_probabilities(
                    score_grid(lh, la, parameters["rho"], parameters["alpha"]), market
                )
                bh, ba = baseline(available, cutoff, row["home"], row["away"])
            except ValueError:
                continue
            benchmark = market_probabilities(score_grid(bh, ba), market)
            market_p = market_consensus(latest_batches(db, row["id"], cutoff), market)
            output.append(
                {
                    "id": row["id"],
                    "date": row["kickoff"].isoformat(),
                    "raw": raw,
                    "p": raw,
                    "actual": actual_outcome(row, market),
                    "baseline": benchmark,
                    "market": market_p,
                }
            )
        return output

    candidates = []
    for kind in kinds:
        for half_life in (90.0, 180.0, 365.0):
            for feature_set in feature_sets:
                try:
                    parameters = fit_model(
                        train, fit_at, kind, half_life, features=feature_set
                    )
                    records = forecast_rows(parameters, tune, target, train)
                    score = probability_metrics(records)["log_loss"]
                    if score is not None:
                        candidates.append((score, parameters))
                except ValueError:
                    continue
    if not candidates:
        raise ValueError("No candidate converged with usable validation predictions")
    _, parameters = min(candidates, key=lambda x: x[0])
    parameters["calibrations"] = {}
    reports = {}
    validated = []
    for market in markets:
        calibration_records = forecast_rows(parameters, calibrate, market, train)
        config = fit_calibration(calibration_records)
        # Bin bounds use untouched test evidence; not the calibration-fit rows.
        records = forecast_rows(parameters, test, market, train)
        for r in records:
            r["p"] = apply_calibration(r["raw"], r["market"], config)
        report = probability_metrics(records)
        report["baseline"] = probability_metrics(
            [dict(r, p=r["baseline"]) for r in records]
        )
        report["market"] = probability_metrics(
            [dict(r, p=r["market"]) for r in records if r["market"]]
        )
        report["loss_difference_95"] = paired_loss_interval(records)
        report["market_loss_difference_95"] = paired_loss_interval(records, "market")
        for item in report["calibration"]:
            if item["n"] >= 30:
                config["lower_bins"].setdefault(item["selection"], {})[
                    str(item["bin"])
                ] = item["observed_95_interval"][0]
        parameters["calibrations"][market] = config
        interval = report["loss_difference_95"]
        market_interval = report["market_loss_difference_95"]
        # Promotion requires independent predictive evidence and a quoted market benchmark.
        if (
            report["n"] >= settings.min_validation_matches
            and report["market"]["n"] >= settings.min_validation_matches
            and interval
            and interval[1] < 0
            and market_interval
            and market_interval[1] < 0
        ):
            validated.append(market)
        reports[market] = report
    fingerprint = hashlib.sha256(
        repr([(r["id"], r["observation_ids"]) for r in rows]).encode()
    ).hexdigest()
    identifier = f"{family}-{competition}-{at.strftime('%Y%m%dT%H%M%S%f')}"
    artifact = ModelArtifact(
        id=identifier,
        competition_id=competition,
        family=family,
        trained_at=at,
        data_cutoff=max(r["available_at"] for r in rows),
        parameters=parameters,
        metrics={
            "validated_markets": validated,
            "markets": reports,
            "dataset_hash": fingerprint,
            "training_observation_ids": [
                i for r in train for i in r["observation_ids"]
            ],
            "fit_cutoff": fit_at.isoformat(),
            "split_dates": [str(d) for d in boundaries],
            "candidate_count": len(candidates),
            "test_used_for_selection": False,
            "feature_experiments": [list(f) for f in feature_sets],
            "promotion_note": "Predictive validation does not establish profitable selection performance.",
        },
        promoted=False,
    )
    db.add(artifact)
    db.commit()
    return artifact


def promote(db, artifact_id):
    artifact = db.get(ModelArtifact, artifact_id)
    if not artifact or not artifact.metrics.get("validated_markets"):
        raise ValueError(
            "No markets passed held-out model and bookmaker benchmark gates"
        )
    artifact.promoted = True
    db.commit()
    return artifact
