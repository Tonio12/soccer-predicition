"""Serving: immutable pre-match forecasts plus a compatibility 1X2 projection."""

import time
from datetime import timedelta

import numpy as np

from app.config import settings
from app.modeling.core import (
    baseline,
    expected_counts,
    market_probabilities,
    score_grid,
    weights,
)
from app.modeling.data import feature_values, match_sample, training_rows
from app.modeling.features import features_as_of
from app.models import Forecast, Match, ModelArtifact, Prediction
from app.services.evidence import now_utc, observe_existing_results, utc
from app.services.market_specs import is_stat_family, parse_market
from app.services.quotes import latest_batches, market_consensus

_REFRESH_SECONDS = 20 * 60
_last_refresh = 0.0


def _half_life(family: str) -> float:
    return (
        settings.count_half_life_days
        if is_stat_family(family)
        else settings.prediction_half_life_days
    )


def _min_matches(family: str) -> int:
    return (
        settings.count_min_team_matches
        if is_stat_family(family)
        else settings.prediction_min_team_matches
    )


def _prior(family: str) -> float:
    return settings.count_shrinkage_prior if is_stat_family(family) else 8.0


def _league_floor(family: str) -> int:
    return (
        settings.count_league_min_matches
        if is_stat_family(family)
        else settings.baseline_league_min_matches
    )


def poisson_1x2(lambda_home, lambda_away):
    p = market_probabilities(score_grid(lambda_home, lambda_away), "1x2")
    return p["home"], p["draw"], p["away"]


def p_btts_yes(lambda_home, lambda_away):
    return market_probabilities(score_grid(lambda_home, lambda_away), "btts")["yes"]


def p_over_goals(lambda_home, lambda_away, line):
    probabilities = market_probabilities(
        score_grid(lambda_home, lambda_away), f"goals_ou_{line:g}"
    )
    if probabilities is None:
        raise ValueError("Unsupported goal line")
    return probabilities["over"]


def _promoted_artifact(db, match, family, at, demo, market=None):
    """Newest promoted model that is entitled to serve this market.

    A pooled fit can win the match result while losing the goal totals, so a market
    a model measurably lost does not inherit it. A model promoted with no prospective
    validation at all, such as one evaluated on reconstructed history, still serves;
    its forecasts are labelled unvalidated instead.
    """
    if demo:
        return None
    candidates = (
        db.query(ModelArtifact)
        .filter(
            ModelArtifact.competition_id == match.competition_id,
            ModelArtifact.family == family,
            ModelArtifact.promoted.is_(True),
            ModelArtifact.trained_at <= at,
            ModelArtifact.data_cutoff < at,
        )
        .order_by(ModelArtifact.trained_at.desc())
    )
    if market is None:
        return candidates.first()
    for artifact in candidates:
        validated = (artifact.metrics or {}).get("validated_markets") or []
        if not validated or market in validated:
            return artifact
    return None


def _context(db, match, family, at, demo):
    """Competition archive for research tooling; live forecasts use match_sample."""
    key = (match.competition_id, family, at.isoformat(), demo)
    cache = db.info.setdefault("model_context", {})
    if key not in cache:
        rows = training_rows(db, at, match.competition_id, family, demo)
        cache[key] = rows, _promoted_artifact(db, match, family, at, demo)
    return cache[key]


def _serving_sample(db, match, family, at, demo):
    key = (match.id, family, at.isoformat(), demo, "fixture_sample")
    cache = db.info.setdefault("fixture_samples", {})
    if key not in cache:
        cache[key] = match_sample(db, match, at, family, demo=demo)
    return cache[key]


def league_means(db, match, family, at, demo):
    """Competition-wide (home, away) means to shrink team rates toward.

    None when the competition has too few observed matches to be a better anchor
    than the fixture sample itself.
    """
    key = (match.competition_id, family, at.isoformat(), demo)
    cache = db.info.setdefault("league_means", {})
    if key not in cache:
        rows = training_rows(db, at, match.competition_id, family, demo)
        if len(rows) < _league_floor(family):
            cache[key] = None
        else:
            w = weights(rows, at, _half_life(family))
            cache[key] = (
                (
                    float(np.average([r["home_value"] for r in rows], weights=w)),
                    float(np.average([r["away_value"] for r in rows], weights=w)),
                )
                if w.sum() > 0
                else None
            )
    return cache[key]


def rich_context(db, match, at):
    from app.modeling.team_context import load_history, snapshot

    cache = db.info.setdefault("rich_context", {})
    key = at.isoformat()
    if cache.get("at") != key:
        cache.clear()
        cache.update(at=key, history=load_history(db, at), matches={})
    if match.id not in cache["matches"]:
        cache["matches"][match.id] = snapshot(cache["history"], match, at)
    return cache["matches"][match.id]


def expected_goals(db, match, as_of=None):
    at = utc(as_of or now_utc())
    demo = match.provider == "bootstrap"
    sample = _serving_sample(db, match, "goals", at, demo)
    rows = sample["rows"]
    artifact = _promoted_artifact(db, match, "goals", at, demo)
    if artifact and artifact.parameters.get("kind") == "multi_stat_count_v1":
        from app.modeling.rich_counts import predict

        return predict(artifact.parameters, rich_context(db, match, at)["features"])
    if artifact:
        return expected_counts(
            artifact.parameters,
            match.home_team_id,
            match.away_team_id,
            feature_values(
                rows, match.home_team_id, match.away_team_id, match.kickoff_utc, at
            ),
        )
    return baseline(
        rows,
        at,
        match.home_team_id,
        match.away_team_id,
        settings.prediction_half_life_days,
        league=league_means(db, match, "goals", at, demo),
    )


def calibrated_probabilities(raw, market, calibration, anchor=0.0):
    """Temperature and market blend. `anchor` is the floor on the market weight."""
    if not calibration and not (anchor and market):
        return dict(raw)
    calibration = calibration or {}
    alpha = max(calibration.get("market_weight", 0.0), anchor) if market else 0.0
    temperature = calibration.get("temperature", 1.0)
    mixed = {
        k: (1 - alpha) * v + alpha * market[k] if market else v for k, v in raw.items()
    }
    values = {k: max(v, 1e-12) ** (1 / temperature) for k, v in mixed.items()}
    total = sum(values.values())
    return {k: v / total for k, v in values.items()}


def make_forecast(db, match, market, at, batches=None):
    at = utc(at)
    if match.status != "scheduled" or utc(match.kickoff_utc) <= at:
        return None
    spec = parse_market(market)
    if not spec:
        return None
    family = "goals" if spec.family in ("1x2", "btts", "goals") else spec.family
    demo = match.provider == "bootstrap"
    sample = _serving_sample(db, match, family, at, demo)
    rows = sample["rows"]
    # Count markets stay on the recency baseline. A multi-year fitted artifact
    # would overweight old shot and save rates the current squad no longer has.
    artifact = None if is_stat_family(family) else _promoted_artifact(
        db, match, family, at, demo, market
    )
    # Live product counts only this fixture's team sample, never the league archive.
    if family == "goals":
        counts = [
            sample["coverage"]["home"]["matches"],
            sample["coverage"]["away"]["matches"],
        ]
    else:
        counts = [
            sample["coverage"][side]["fields"].get(family, 0)
            for side in ("home", "away")
        ]
    if not rows:
        return None
    sufficient = min(counts) >= _min_matches(family)
    rich = bool(artifact and artifact.parameters.get("kind") == "multi_stat_count_v1")
    features = (
        rich_context(db, match, at)["features"]
        if rich
        else features_as_of(db, rows, match, at)
    )
    if artifact and any(
        key not in features for key in artifact.parameters.get("coefficients", {})
    ):
        return None
    try:
        if rich:
            from app.modeling.rich_counts import predict, distribution

            lh, la = predict(artifact.parameters, features)
            raw = market_probabilities(
                distribution(artifact.parameters, features), market
            )
        elif artifact:
            lh, la = expected_counts(
                artifact.parameters, match.home_team_id, match.away_team_id, features
            )
            rho = artifact.parameters.get("rho", 0.0)
            alpha = artifact.parameters.get("alpha", 0.0)
        else:
            lh, la = baseline(
                rows,
                at,
                match.home_team_id,
                match.away_team_id,
                _half_life(family),
                prior=_prior(family),
                league=league_means(db, match, family, at, demo),
            )
            rho = alpha = 0.0
        corners_meta = None
        if family == "corners" and not rich:
            from app.services.club_rating import club_strength_delta
            from app.services.corners_form import apply_corner_means

            mixed = apply_corner_means(
                rows,
                at,
                match.home_team_id,
                match.away_team_id,
                (lh, la),
                club_delta=club_strength_delta(db, match, at, demo),
            )
            if mixed[0] is not None:
                lh, la, corners_meta = mixed
        mismatch_meta = {"applied": False}
        if not rich:
            from app.services.count_mismatch import (
                MISMATCH_FAMILIES,
                adjust_count_means,
                mismatch_signal,
            )

            if family in MISMATCH_FAMILIES:
                from app.services.club_rating import club_strength_delta, rating_snapshot

                goal_rows = (
                    rows
                    if family == "goals"
                    else (_serving_sample(db, match, "goals", at, demo).get("rows") or [])
                )
                club_delta = club_strength_delta(db, match, at, demo)
                mismatch = mismatch_signal(
                    features,
                    goal_rows,
                    match.home_team_id,
                    match.away_team_id,
                    club_delta=club_delta,
                )
                lh, la, mismatch_meta = adjust_count_means(lh, la, mismatch, family)
                snapshot = rating_snapshot(db, match, at, demo)
                if snapshot:
                    mismatch_meta["club_rating"] = snapshot
                if mismatch_meta.get("applied"):
                    alpha = max(alpha, float(mismatch_meta["dispersion"]))
        if not rich:
            raw = market_probabilities(score_grid(lh, la, rho, alpha), market)
    except (ValueError, OverflowError):
        return None
    batches = batches if batches is not None else latest_batches(db, match.id, at)
    implied = market_consensus(batches, market)
    calibration = (
        artifact.parameters.get("calibrations", {}).get(market) if artifact else None
    )
    # A liquid pre-match price carries information the fixture sample cannot hold.
    anchor = settings.market_anchor_weight if implied else 0.0
    fitted_weight = (calibration or {}).get("market_weight", 0.0) if implied else 0.0
    probabilities = calibrated_probabilities(raw, implied, calibration, anchor)
    from app.services.evidence_layers import apply_evidence_layers

    probabilities, layers = apply_evidence_layers(
        db,
        match,
        market,
        probabilities,
        at,
        demo=demo,
        sufficient_data=sufficient,
    )
    h2h_evidence = layers.get("h2h") if layers.get("h2h", {}).get("applied") else None
    validated = bool(
        artifact and market in artifact.metrics.get("validated_markets", [])
    )
    # Empirical calibration-bin lower bounds are held-out evidence, not outcome certainty.
    lower = {}
    for selection, p in probabilities.items():
        bounds = (calibration or {}).get("lower_bins", {}).get(selection, {})
        bound = bounds.get(str(min(9, int(p * 10))))
        lower[selection] = (
            min(p, float(bound))
            if bound is not None
            else max(0.0, p - settings.selection_probability_buffer)
        )
    conflict_selection = (layers.get("gates") or {}).get("h2hConflictSelection")
    forecast = Forecast(
        match_id=match.id,
        market=market,
        generated_at=at,
        data_cutoff=at,
        model_version=settings.model_version if artifact is None else artifact.id,
        artifact_id=artifact.id if artifact else None,
        raw=raw,
        market_probabilities=implied,
        calibrated=probabilities,
        lower=lower,
        is_demo=demo,
        evidence={
            "validated": validated,
            "kickoff_utc": utc(match.kickoff_utc).isoformat(),
            "home_team_id": match.home_team_id,
            "away_team_id": match.away_team_id,
            "competition_id": match.competition_id,
            "sufficient_data": sufficient,
            "team_samples": counts,
            "training_matches": len(rows),
            "training_observation_ids": [i for r in rows for i in r["observation_ids"]],
            "context_observation_ids": [i for r in rows for i in r["observation_ids"]],
            "sample_match_ids": sample["match_ids"],
            "selection_policy": {
                "min_ev": settings.selection_min_ev,
                "probability_buffer": settings.selection_probability_buffer,
                "min_team_matches": _min_matches(family),
                "odds_max_age_minutes": settings.odds_max_age_minutes,
                "require_validation": settings.selection_require_validated_model,
                "half_life_days": _half_life(family),
                "prior": _prior(family),
                "history_matches": sample.get("per_team"),
            },
            "quote_ids": [
                q.id
                for (_, m), quotes in batches.items()
                if m == market
                for q in quotes.values()
            ],
            "expected_home": lh,
            "expected_away": la,
            "family": family,
            "corners_form": corners_meta,
            "mismatch": mismatch_meta if mismatch_meta.get("applied") or mismatch_meta.get("skipped") else None,
            "features": {key: features.get(key) for key in artifact.parameters["names"]}
            if rich
            else features,
            "feature_coverage": sample["coverage"],
            "coverage_mode": sample["mode"],
            "evaluation_mode": artifact.metrics.get("evaluation_mode", "prospective")
            if artifact
            else ("corners_form" if corners_meta and corners_meta.get("applied") else "baseline"),
            "uncertainty_method": "held_out_bin_wilson_or_policy_buffer",
            "distribution": "baseline_poisson"
            if not artifact
            else artifact.parameters["kind"],
            "market_anchor": {
                "weight": max(anchor, fitted_weight),
                "fitted": fitted_weight > 0,
                "consensus": implied,
            },
            "layers": layers,
            "head_to_head": h2h_evidence,
            "h2h_conflict_selection": conflict_selection,
        },
    )
    return forecast


def _coverage_copy(evidence):
    coverage = evidence.get("feature_coverage") or {}
    samples = evidence.get("team_samples") or [0, 0]

    def side(block, fallback):
        if not block:
            return f"{fallback} recent matches"
        fields = block.get("fields") or {}
        return (
            f"{block.get('matches', fallback)} recent matches · "
            f"shots {fields.get('shots', 0)} · corners {fields.get('corners', 0)}"
        )

    home = side(coverage.get("home"), samples[0] if len(samples) > 0 else 0)
    away = side(coverage.get("away"), samples[1] if len(samples) > 1 else 0)
    return (
        f"Home: {home}; away: {away}. From this fixture's team sample. "
        "Missing fields stay missing."
    )


def _projection(forecast):
    p = forecast.calibrated
    e = forecast.evidence
    return Prediction(
        match_id=forecast.match_id,
        home=p["home"],
        draw=p["draw"],
        away=p["away"],
        predicted_outcome=max(p, key=p.get),
        generated_at=forecast.generated_at,
        model_version=forecast.model_version,
        is_demo=forecast.is_demo,
        factors=[
            {
                "label": "Expected goals",
                "explanation": (
                    f"{e['expected_home']:.2f} home · {e['expected_away']:.2f} away, "
                    f"from this fixture's {e['training_matches']}-match team sample."
                ),
                "source": "Demo sample"
                if forecast.is_demo
                else "Recent team results for this fixture",
            },
            {
                "label": "Model status",
                "explanation": "Chronologically validated model."
                if e["validated"]
                else (
                    "Multi-stat model; evaluated on reconstructed history, not prospectively validated."
                    if e.get("evaluation_mode") == "reconstructed_4h_lag"
                    else "Baseline from this fixture's recent team sample. Not a historical accuracy claim."
                ),
            },
            {
                "label": "Evidence layers",
                "explanation": _layers_copy(e.get("layers")),
            },
            {
                "label": "Data coverage",
                "explanation": _coverage_copy(e),
            },
        ],
    )


def _layers_copy(layers):
    if not isinstance(layers, dict):
        return "Baseline probabilities only; supporting stats and H2H were not applied."
    support = layers.get("support") or {}
    h2h = layers.get("h2h") or {}
    form = layers.get("form") or {}
    parts = []
    if form.get("applied"):
        weights = form.get("weights") or {}
        parts.append(
            "form "
            + ", ".join(f"{name} {value:g}" for name, value in weights.items())
        )
    if support.get("applied") and not form.get("applied"):
        parts.append(f"support weight {support.get('weight', 0):g}")
    elif support.get("skipped") and not form.get("applied"):
        parts.append(f"support skipped ({support['skipped']})")
    if h2h.get("applied"):
        parts.append(f"H2H weight {h2h.get('weight', 0):g}")
    elif h2h.get("skipped"):
        parts.append(f"H2H skipped ({h2h['skipped']})")
    conflict = (layers.get("gates") or {}).get("h2hConflictSelection")
    if conflict:
        parts.append(f"conflict tip capped/withheld ({conflict})")
    return " · ".join(parts) if parts else "Baseline only."


def predict_match(db, match, is_demo=False):
    forecast = make_forecast(db, match, "1x2", now_utc())
    return _projection(forecast) if forecast else None


def latest_forecast(db, match_id, market, as_of=None):
    at = as_of or now_utc()
    return (
        db.query(Forecast)
        .filter(
            Forecast.match_id == match_id,
            Forecast.market == market,
            Forecast.generated_at <= at,
        )
        .order_by(Forecast.generated_at.desc(), Forecast.id.desc())
        .first()
    )


def market_model_p(db, match, market, selection):
    forecast = latest_forecast(db, match.id, market)
    return forecast.calibrated.get(selection) if forecast else None


def refresh_predictions(db, is_demo=False, full=False, match_ids=None):
    global _last_refresh
    at = now_utc()
    db.info["model_context"] = {}
    db.info["fixture_samples"] = {}
    db.info["league_means"] = {}
    observe_existing_results(db)
    count = 0
    matches = (
        db.query(Match)
        .filter(
            Match.status == "scheduled",
            Match.kickoff_utc > at,
            Match.kickoff_utc <= at + timedelta(days=14),
        )
        .all()
    )
    if match_ids is not None:
        matches = [match for match in matches if match.id in match_ids]
    for match in matches:
        batches = latest_batches(db, match.id, at)
        markets = {"1x2"} | {market for _, market in batches}
        for market in sorted(markets):
            forecast = make_forecast(db, match, market, at, batches)
            if not forecast:
                continue
            db.add(forecast)
            if market == "1x2":
                projection = _projection(forecast)
                current = db.get(Prediction, match.id)
                if current:
                    for field in (
                        "home",
                        "draw",
                        "away",
                        "predicted_outcome",
                        "generated_at",
                        "model_version",
                        "is_demo",
                        "factors",
                    ):
                        setattr(current, field, getattr(projection, field))
                else:
                    db.add(projection)
            count += 1
    db.commit()
    if match_ids is None:
        _last_refresh = time.monotonic()
    return count


def refresh_upcoming_predictions(db, is_demo=False, force=False, match_ids=None):
    from app.services.apifootball import ingest_api_football_odds
    from app.services.match_data import (
        collect_match_data,
        recent_attempt,
        record_attempt,
    )

    if not force:
        if match_ids is None and time.monotonic() - _last_refresh < _REFRESH_SECONDS:
            return 0
        if match_ids is not None and all(
            recent_attempt(db, "match-refresh:" + mid, _REFRESH_SECONDS / 3600)
            for mid in match_ids
        ):
            return 0
    collect_match_data(db, match_ids)
    ingest_api_football_odds(db, force=bool(match_ids), match_ids=match_ids)
    count = refresh_predictions(db, is_demo, match_ids=match_ids)
    for mid in match_ids or []:
        record_attempt(db, "match-refresh:" + mid, "refreshed")
    db.commit()
    return count
