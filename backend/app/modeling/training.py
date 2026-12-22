"""Chronological model selection, separate calibration, final untouched holdout."""

import hashlib
import math
import time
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
    weights,
)
from app.modeling.data import standings_rows, training_rows
from app.modeling.evaluation import paired_loss_interval, probability_metrics
from app.modeling.features import features_as_of
from app.modeling.standings import standings_features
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

    refits ={}
    def refit(recipe, history, cutoff):
        if cutoff not in refits:
            refits[cutoff] = fit_model(
                history,
                cutoff,
                recipe["kind"],
                recipe["half_life"],
                features=tuple(recipe["coefficients"]),
            )
        return refits[cutoff]
    def forecast_rows(parameters, block, market, training, refit_day=None):
        output = []
        fitted_at = None
        for row in block:
            cutoff = row["kickoff"] - timedelta(minutes=1)
            available = [
                r
                for r in training
                if r["available_at"] <= cutoff and r["kickoff"] < cutoff
            ]
            if not available:
                continue
            stale = fitted_at is None or (cutoff - fitted_at).days >= refit_day
            if stale and refit_day:
                parameters = refit(parameters, available, cutoff)
                fitted_at = cutoff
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
        calibration_records = forecast_rows(parameters, calibrate, market, rows, 28)
        config = fit_calibration(calibration_records)
        # Bin bounds use untouched test evidence; not the calibration-fit rows.
        records = forecast_rows(parameters, test, market, rows, 28)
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
        report["market_benchmark_n"] = report["market"]["n"]
        for item in report["calibration"]:
            if item["n"] >= 30:
                config["lower_bins"].setdefault(item["selection"], {})[
                    str(item["bin"])
                ] = item["observed_95_interval"][0]
        parameters["calibrations"][market] = config
        interval = report["loss_difference_95"]
        market_interval = report["market_loss_difference_95"]
        # Promotion always requires held-out evidence against the baseline. The quoted
        # market benchmark is judged only where enough priced fixtures were archived.
        beats_baseline = (
            report["n"] >= settings.min_validation_matches
            and interval
            and interval[1] < 0
        )
        if (
            report["market"]["n"] >= settings.min_validation_matches
            and market_interval
        ):
            benchmark = "passed" if market_interval[1] < 0 else "failed"
        else:
            benchmark = "unavailable"
        report["market_benchmark"] = benchmark
        if beats_baseline and (
            benchmark == "passed"
            or (
                benchmark == "unavailable"
                and not settings.promotion_require_market_benchmark
            )
        ):
            validated.append(market)
        reports[market] = report
    calibrations = parameters["calibrations"]
    parameters = refit(parameters, rows, at)
    parameters["calibrations"] = calibrations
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
            "fit_cutoff": at.isoformat(),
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


def _pooled_blocks(db, family, at):
    """Chronological blocks over every competition at once."""
    rows = training_rows(db, at, None, family)
    if len(rows) < 600:
        raise ValueError(
            f"pooled/{family}: need at least 600 observed matches, have {len(rows)}"
        )
    dates = sorted({r["kickoff"].date() for r in rows})
    boundaries = [dates[int(len(dates) * f)] for f in (0.5, 0.65, 0.8)]
    test = [r for r in rows if r["kickoff"].date() >= boundaries[2]]
    calibrate_dates = [
        r for r in rows if boundaries[1] <= r["kickoff"].date() < boundaries[2]
    ]
    tune_dates = [
        r for r in rows if boundaries[0] <= r["kickoff"].date() < boundaries[1]
    ]
    if min(map(len, (tune_dates, calibrate_dates, test))) < 30:
        raise ValueError("Insufficient distinct chronological blocks")
    fit_at = min(r["kickoff"] for r in tune_dates) - timedelta(minutes=1)
    tune_end = min(r["kickoff"] for r in calibrate_dates) - timedelta(minutes=1)
    calibration_end = min(r["kickoff"] for r in test) - timedelta(minutes=1)
    # Each stage sees only what had been observed by its own cutoff.
    train = training_rows(db, fit_at, None, family)
    tune = [
        r
        for r in training_rows(db, tune_end, None, family)
        if boundaries[0] <= r["kickoff"].date() < boundaries[1]
    ]
    calibrate = [
        r
        for r in training_rows(db, calibration_end, None, family)
        if boundaries[1] <= r["kickoff"].date() < boundaries[2]
    ]
    if len(train) < 300 or not tune or len(calibrate) < 30:
        raise ValueError(
            "Historical availability does not support a pooled backtest. Import a "
            "timestamped archive or collect forward observations."
        )
    # Table standing is a difference between two sides, so it means the same thing in
    # every competition and can be shared by a pooled fit. Each row is scored from its
    # own competition's results, as they stood before that kickoff.
    competition_of = dict(db.query(Match.id, Match.competition_id))
    by_competition = {}
    for row in standings_rows(db):
        by_competition.setdefault(row["competition"], []).append(row)
    for row in train + tune + calibrate + test:
        row["features"] = standings_features(
            by_competition.get(competition_of.get(row["id"]), ()),
            row["home"],
            row["away"],
            row["kickoff"],
            row["kickoff"] - timedelta(minutes=1),
        )
    return rows, train, tune, calibrate, test, boundaries, fit_at


def _pooled_grids(db, parameters, block, training, competition_of, half_life):
    """Fitted and served-fallback distributions per fixture, shared across markets."""
    by_competition = {}
    for row in training:
        by_competition.setdefault(competition_of.get(row["id"]), []).append(row)
    out = []
    for row in block:
        cutoff = row["kickoff"] - timedelta(minutes=1)
        peers = [
            r
            for r in by_competition.get(competition_of.get(row["id"]), ())
            if r["available_at"] <= cutoff and r["kickoff"] < cutoff
        ]
        if not peers:
            continue
        league = None
        if len(peers) >= settings.baseline_league_min_matches:
            w = weights(peers, cutoff, half_life)
            if w.sum() > 0:
                league = (
                    float(np.average([r["home_value"] for r in peers], weights=w)),
                    float(np.average([r["away_value"] for r in peers], weights=w)),
                )
        try:
            lh, la = expected_counts(
                parameters, row["home"], row["away"], row.get("features")
            )
            fitted = score_grid(lh, la, parameters["rho"], parameters["alpha"])
            served = baseline(
                peers, cutoff, row["home"], row["away"], half_life, league=league
            )
        except (ValueError, OverflowError):
            continue
        if not served:
            continue
        out.append(
            {
                "row": row,
                "fitted": fitted,
                "baseline": score_grid(*served),
                "batches": latest_batches(db, row["id"], cutoff),
            }
        )
    return out


def _pooled_records(grids, market):
    records = []
    for item in grids:
        raw = market_probabilities(item["fitted"], market)
        benchmark = market_probabilities(item["baseline"], market)
        if not raw or not benchmark:
            continue
        records.append(
            {
                "id": item["row"]["id"],
                "date": item["row"]["kickoff"].isoformat(),
                "raw": raw,
                "p": raw,
                "actual": actual_outcome(item["row"], market),
                "baseline": benchmark,
                "market": market_consensus(item["batches"], market),
            }
        )
    return records


def train_pooled(db, family="goals", as_of=None, half_lives=(90.0, 180.0, 365.0)):
    """Fit one model across every competition, then write it per competition.

    A single league offers roughly two hundred held-out fixtures, too few to separate
    a fitted model from the baseline at 95%. Pooling multiplies the evidence, and
    teams meeting in continental competition keep the ratings comparable.
    """
    at = utc(as_of or now_utc())
    rows, train, tune, calibrate, test, boundaries, fit_at = _pooled_blocks(
        db, family, at
    )
    competition_of = dict(db.query(Match.id, Match.competition_id))
    markets = DEFAULT_MARKETS[family]
    target = markets[0]
    kinds = (
        ["poisson", "dixon_coles"]
        if family == "goals"
        else ["poisson", "negative_binomial"]
    )
    # Only offer a feature set the training block actually carries; a side new to the
    # competition has no table standing, and an absent feature must not become a zero.
    feature_sets = [()]
    for names in (("ppg_delta",), ("ppg_delta", "gd_delta"), ("position_delta",)):
        if sum(
            all(name in r["features"] for name in names) for r in train
        ) >= 0.8 * len(train):
            feature_sets.append(names)
    candidates = []
    for kind in kinds:
        for half_life in half_lives:
            for feature_set in feature_sets:
                try:
                    parameters = fit_model(
                        train, fit_at, kind, half_life, features=feature_set
                    )
                    grids = _pooled_grids(
                        db, parameters, tune, train, competition_of, half_life
                    )
                    score = probability_metrics(_pooled_records(grids, target))[
                        "log_loss"
                    ]
                except (ValueError, OverflowError):
                    continue
                if score is not None:
                    candidates.append((score, half_life, parameters))
    if not candidates:
        raise ValueError("No pooled candidate converged with usable validation")
    _, half_life, parameters = min(candidates, key=lambda item: item[0])
    parameters["calibrations"] = {}
    calibration_grids = _pooled_grids(
        db, parameters, calibrate, train, competition_of, half_life
    )
    test_grids = _pooled_grids(db, parameters, test, train, competition_of, half_life)
    reports = {}
    validated = []
    for market in markets:
        config = fit_calibration(_pooled_records(calibration_grids, market))
        records = _pooled_records(test_grids, market)
        for record in records:
            record["p"] = apply_calibration(record["raw"], record["market"], config)
        report = probability_metrics(records)
        report["baseline"] = probability_metrics(
            [dict(r, p=r["baseline"]) for r in records]
        )
        report["market"] = probability_metrics(
            [dict(r, p=r["market"]) for r in records if r["market"]]
        )
        report["loss_difference_95"] = paired_loss_interval(records)
        report["market_loss_difference_95"] = paired_loss_interval(records, "market")
        report["market_benchmark_n"] = report["market"]["n"]
        for item in report["calibration"]:
            if item["n"] >= 30:
                config["lower_bins"].setdefault(item["selection"], {})[
                    str(item["bin"])
                ] = item["observed_95_interval"][0]
        parameters["calibrations"][market] = config
        interval = report["loss_difference_95"]
        market_interval = report["market_loss_difference_95"]
        if (
            report["market"]["n"] >= settings.min_validation_matches
            and market_interval
        ):
            benchmark = "passed" if market_interval[1] < 0 else "failed"
        else:
            benchmark = "unavailable"
        report["market_benchmark"] = benchmark
        if (
            report["n"] >= settings.min_validation_matches
            and interval
            and interval[1] < 0
            and (
                benchmark == "passed"
                or (
                    benchmark == "unavailable"
                    and not settings.promotion_require_market_benchmark
                )
            )
        ):
            validated.append(market)
        reports[market] = report
    fingerprint = hashlib.sha256(
        repr([(r["id"], r["observation_ids"]) for r in rows]).encode()
    ).hexdigest()
    competitions = sorted({competition_of[r["id"]] for r in rows if r["id"] in competition_of})
    metrics = {
        "validated_markets": validated,
        "markets": reports,
        "dataset_hash": fingerprint,
        "training_observation_ids": [i for r in train for i in r["observation_ids"]],
        "fit_cutoff": fit_at.isoformat(),
        "split_dates": [str(d) for d in boundaries],
        "candidate_count": len(candidates),
        "test_used_for_selection": False,
        "training_scope": "pooled",
        "pooled_competitions": competitions,
        "pooled_half_life": half_life,
        "feature_experiments": [list(f) for f in feature_sets],
        "selected_features": sorted(parameters.get("coefficients") or {}),
        "evaluation_mode": "prospective",
        "promotion_note": "Predictive validation does not establish profitable selection performance.",
    }
    artifacts = []
    stamp = at.strftime("%Y%m%dT%H%M%S%f")
    for competition in competitions:
        artifact = ModelArtifact(
            id=f"{family}-pooled-{competition}-{stamp}",
            competition_id=competition,
            family=family,
            trained_at=at,
            data_cutoff=max(r["available_at"] for r in rows),
            parameters=parameters,
            metrics=metrics,
            promoted=False,
        )
        db.add(artifact)
        artifacts.append(artifact)
    db.commit()
    return artifacts


def train_missing(db, family="goals", budget_seconds=None, as_of=None):
    """Fit and promote a model for competitions that still serve the baseline fallback.

    Runs on the background worker under a wall-clock budget, so a start-up never waits
    on a full sweep and a slow competition cannot starve the rest.
    """
    from sqlalchemy import func

    budget = budget_seconds or settings.training_budget_seconds
    started = time.monotonic()
    promoted = {
        artifact.competition_id
        for artifact in db.query(ModelArtifact).filter(
            ModelArtifact.family == family, ModelArtifact.promoted.is_(True)
        )
    }
    counts = dict(
        db.query(Match.competition_id, func.count(Match.id))
        .filter(Match.status == "finished", Match.provider == "football-data")
        .group_by(Match.competition_id)
        .all()
    )
    outcome = {}
    for competition, count in sorted(counts.items(), key=lambda item: -item[1]):
        if competition in promoted or count < 150:
            continue
        if time.monotonic() - started > budget:
            outcome[competition] = "skipped: training budget exhausted"
            continue
        try:
            artifact = train_candidate(db, competition, family, as_of)
            promote(db, artifact.id)
            outcome[competition] = f"promoted {artifact.id}"
        except (ValueError, OverflowError) as exc:
            db.rollback()
            outcome[competition] = f"not promoted: {exc}"
    # A single league rarely resolves a small edge, so fall back to the pooled fit for
    # whatever is still unserved. Only the markets it validated will be served.
    target = DEFAULT_MARKETS[family][0]
    served = {
        artifact.competition_id
        for artifact in db.query(ModelArtifact).filter(
            ModelArtifact.family == family, ModelArtifact.promoted.is_(True)
        )
        if target in ((artifact.metrics or {}).get("validated_markets") or [target])
    }
    unserved = [
        competition
        for competition, count in counts.items()
        if count >= 150 and competition not in served
    ]
    if not unserved:
        return outcome
    if time.monotonic() - started > budget:
        outcome["pooled"] = "skipped: training budget exhausted"
        return outcome
    try:
        artifacts = train_pooled(db, family, as_of)
        markets = set()
        for artifact in artifacts:
            promote(db, artifact.id)
            markets.update(artifact.metrics.get("validated_markets", []))
        outcome["pooled"] = f"promoted {len(artifacts)} competitions for {sorted(markets)}"
    except (ValueError, OverflowError) as exc:
        db.rollback()
        outcome["pooled"] = f"not promoted: {exc}"
    return outcome


def promote(db, artifact_id):
    artifact = db.get(ModelArtifact, artifact_id)
    if not artifact or not artifact.metrics.get("validated_markets"):
        raise ValueError(
            "No markets passed held-out model and bookmaker benchmark gates"
        )
    artifact.promoted = True
    db.commit()
    return artifact
