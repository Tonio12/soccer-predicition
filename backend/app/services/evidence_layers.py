"""Layered evidence on top of the family baseline before selection.

L1 = family matchup (baseline / artifact) — produced by make_forecast.
L2 = goals over/under form mixer (GPG, goals conceded, last-five line hits, xG)
     or shots/xG support for 1x2 / BTTS.
L3 = head-to-head residual blend + conflict cap.
L4 = gates recorded for catalog withhold (never inflate probabilities).
"""

from __future__ import annotations

from app.config import settings
from app.modeling.core import baseline, market_probabilities, score_grid
from app.modeling.data import match_sample
from app.services.goals_ou_form import apply_goals_ou_form_layer, is_goals_total
from app.services.h2h import (
    blend_probabilities,
    fixture_context,
    h2h_count_market,
    h2h_supported_market,
    load_meetings,
)
from app.services.market_specs import parse_market


def _normalize(probs: dict[str, float]) -> dict[str, float]:
    total = sum(probs.values())
    if total <= 0:
        return dict(probs)
    return {key: value / total for key, value in probs.items()}


def _mix(base: dict[str, float], other: dict[str, float], weight: float) -> dict[str, float]:
    if weight <= 0:
        return dict(base)
    mixed = {
        key: (1.0 - weight) * value + weight * other.get(key, 1.0 / len(base))
        for key, value in base.items()
    }
    return _normalize(mixed)


def _field_coverage(sample: dict, field: str) -> tuple[int, int]:
    coverage = sample.get("coverage") or {}
    home = (coverage.get("home") or {}).get("fields", {}).get(field, 0)
    away = (coverage.get("away") or {}).get("fields", {}).get(field, 0)
    return int(home or 0), int(away or 0)


def _support_goal_rates(db, match, at, demo: bool):
    """Shot/xG-implied goal means from the same fixture sample. None if too thin."""
    from app.services.poisson import league_means

    return support_goal_rates(
        match_sample(db, match, at, "xg", demo=demo),
        match_sample(db, match, at, "shots", demo=demo),
        match_sample(db, match, at, "goals", demo=demo).get("rows") or [],
        match.home_team_id,
        match.away_team_id,
        at,
        league_xg=lambda: league_means(db, match, "xg", at, demo),
        league_shots=lambda: league_means(db, match, "shots", at, demo),
    )


def support_goal_rates(
    xg: dict,
    shots: dict,
    goal_rows: list[dict],
    home_id: str,
    away_id: str,
    at,
    *,
    league_xg=None,
    league_shots=None,
):
    """Pure core of the support rates: xG means, else shots times sample conversion.

    `league_xg` and `league_shots` are callables so a caller only pays for the league
    means it actually needs.
    """
    xg_home, xg_away = _field_coverage(xg, "xg")
    if min(xg_home, xg_away) >= settings.support_min_team_fields and xg.get("rows"):
        rates = baseline(
            xg["rows"],
            at,
            home_id,
            away_id,
            settings.count_half_life_days,
            prior=settings.count_shrinkage_prior,
            league=league_xg() if league_xg else None,
        )
        if rates:
            return (
                float(rates[0]),
                float(rates[1]),
                {
                    "source": "xg",
                    "homeFields": xg_home,
                    "awayFields": xg_away,
                },
            )

    shot_home, shot_away = _field_coverage(shots, "shots")
    if min(shot_home, shot_away) < settings.support_min_team_fields or not shots.get(
        "rows"
    ):
        return None

    shot_rates = baseline(
        shots["rows"],
        at,
        home_id,
        away_id,
        settings.count_half_life_days,
        prior=settings.count_shrinkage_prior,
        league=league_shots() if league_shots else None,
    )
    if not shot_rates:
        return None

    shot_totals = []
    goal_totals = []
    shot_by_id = {row["id"]: row for row in shots["rows"]}
    for row in goal_rows:
        paired = shot_by_id.get(row["id"])
        if not paired:
            continue
        shots_sum = float(paired["home_value"]) + float(paired["away_value"])
        goals_sum = float(row["home_value"]) + float(row["away_value"])
        if shots_sum > 0:
            shot_totals.append(shots_sum)
            goal_totals.append(goals_sum)
    if len(shot_totals) < settings.support_min_team_fields:
        return None
    conversion = sum(goal_totals) / sum(shot_totals)
    if not (0.02 <= conversion <= 0.35):
        return None
    return (
        float(shot_rates[0]) * conversion,
        float(shot_rates[1]) * conversion,
        {
            "source": "shots",
            "homeFields": shot_home,
            "awayFields": shot_away,
            "conversion": round(conversion, 4),
        },
    )


def apply_support_layer(
    db,
    match,
    market: str,
    probabilities: dict[str, float],
    at,
    *,
    demo: bool = False,
) -> tuple[dict[str, float], dict]:
    """L2: soft mix toward shot/xG-implied probs for goals-family markets only."""
    spec = parse_market(market)
    layer = {"applied": False, "weight": 0.0, "skipped": None}
    if not spec:
        layer["skipped"] = "unsupported_market"
        return dict(probabilities), layer
    goals_market = market in {"1x2", "btts"} or (
        spec.family == "goals" and spec.scope == "total"
    )
    if not goals_market:
        layer["skipped"] = "not_goals_family"
        return dict(probabilities), layer

    support = _support_goal_rates(db, match, at, demo)
    if not support:
        layer["skipped"] = "insufficient_support_coverage"
        return dict(probabilities), layer

    lh_s, la_s, meta = support
    try:
        support_probs = market_probabilities(score_grid(lh_s, la_s), market)
    except (ValueError, OverflowError):
        layer["skipped"] = "support_grid_failed"
        return dict(probabilities), layer
    if not support_probs:
        layer["skipped"] = "support_probs_unavailable"
        return dict(probabilities), layer

    min_fields = min(meta["homeFields"], meta["awayFields"])
    coverage_factor = min_fields / (min_fields + 5.0)
    weight = min(settings.support_blend_max_weight, coverage_factor)
    mixed = _mix(probabilities, support_probs, weight)
    layer.update(
        {
            "applied": True,
            "weight": round(weight, 3),
            "skipped": None,
            "source": meta["source"],
            "expectedHome": round(lh_s, 3),
            "expectedAway": round(la_s, 3),
            "homeFields": meta["homeFields"],
            "awayFields": meta["awayFields"],
            "conversion": meta.get("conversion"),
            "rates": {key: round(value, 3) for key, value in support_probs.items()},
        }
    )
    return mixed, layer


def apply_h2h_layer(
    db,
    match,
    market: str,
    probabilities: dict[str, float],
    at=None,
) -> tuple[dict[str, float], dict]:
    """L3: H2H residual blend (scoreline markets, or count markets with meeting stats)."""
    layer = {"applied": False, "weight": 0.0, "skipped": None, "conflict": None}
    if not h2h_supported_market(market) and not h2h_count_market(market):
        layer["skipped"] = "market_without_h2h"
        return dict(probabilities), layer

    meetings = load_meetings(db, match, at)
    if not meetings:
        layer["skipped"] = "no_meetings"
        return dict(probabilities), layer

    context = fixture_context(db, match)
    spec = parse_market(market)
    max_weight = (
        settings.goals_ou_h2h_blend_max_weight
        if spec and spec.family == "goals" and spec.scope == "total"
        else None
    )
    blended, evidence = blend_probabilities(
        probabilities, meetings, market, context, max_weight=max_weight, at=at
    )
    if not evidence:
        layer["skipped"] = "insufficient_h2h_sample"
        return dict(probabilities), layer

    layer.update(
        {
            "applied": True,
            "weight": evidence.get("weight", 0.0),
            "skipped": None,
            "meetings": evidence.get("meetings"),
            "rates": evidence.get("rates"),
            "conflict": evidence.get("conflict"),
            "residual": True,
            "note": "H2H is a residual on top of the team sample; meetings are not re-weighted inside L1.",
        }
    )
    return blended, layer


def apply_evidence_layers(
    db,
    match,
    market: str,
    probabilities: dict[str, float],
    at,
    *,
    demo: bool = False,
    sufficient_data: bool = True,
) -> tuple[dict[str, float], dict]:
    """Run L2 → form (totals) → L3 and return adjusted probabilities plus evidence."""
    baseline_tip = max(probabilities, key=probabilities.get)
    form_layer = {"applied": False, "skipped": "not_goals_total", "weights": {}}
    if is_goals_total(market):
        working, form_layer = apply_goals_ou_form_layer(
            db, match, market, probabilities, at, demo=demo
        )
        xg_meta = form_layer.get("xg") or {}
        support_layer = {
            "applied": bool(xg_meta.get("applied")),
            "weight": form_layer.get("weights", {}).get("xg", 0.0),
            "skipped": xg_meta.get("skipped"),
            "source": xg_meta.get("source"),
            "expectedHome": xg_meta.get("expectedHome"),
            "expectedAway": xg_meta.get("expectedAway"),
            "homeFields": xg_meta.get("homeFields"),
            "awayFields": xg_meta.get("awayFields"),
            "conversion": xg_meta.get("conversion"),
            "foldedIntoForm": True,
        }
    else:
        working, support_layer = apply_support_layer(
            db, match, market, probabilities, at, demo=demo
        )
    final_probs, h2h_layer = apply_h2h_layer(db, match, market, working, at)
    conflict = (h2h_layer.get("conflict") or {}) if h2h_layer else {}
    conflict_selection = conflict.get("selection")
    gates = {
        "sufficientData": bool(sufficient_data),
        "h2hConflictSelection": conflict_selection,
        "inflated": False,
    }
    layers = {
        "baseline": {
            "tip": baseline_tip,
            "probability": round(probabilities[baseline_tip], 3),
        },
        "form": form_layer,
        "support": support_layer,
        "h2h": h2h_layer,
        "gates": gates,
    }
    return final_probs, layers
