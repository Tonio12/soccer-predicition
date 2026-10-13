"""Weighted goals over/under mixer: GPG, goals conceded, line form, xG."""

from __future__ import annotations

from app.config import settings
from app.modeling.core import market_probabilities, score_grid
from app.modeling.data import match_sample
from app.services.market_specs import parse_market


def _normalize(probs: dict[str, float]) -> dict[str, float]:
    total = sum(probs.values())
    if total <= 0:
        return dict(probs)
    return {key: value / total for key, value in probs.items()}


def is_goals_total(market: str) -> bool:
    spec = parse_market(market)
    return bool(
        spec and spec.family == "goals" and spec.scope == "total" and spec.line is not None
    )


def team_goal_form(rows: list[dict], team_id: str, limit: int | None = None) -> dict:
    """Last-N scored / conceded / totals for one team, newest first."""
    limit = settings.goals_ou_form_matches if limit is None else limit
    selected = []
    for row in sorted(rows, key=lambda item: item["kickoff"], reverse=True):
        if row["home"] != team_id and row["away"] != team_id:
            continue
        scored = row["home_value"] if row["home"] == team_id else row["away_value"]
        conceded = row["away_value"] if row["home"] == team_id else row["home_value"]
        selected.append(
            {
                "scored": float(scored),
                "conceded": float(conceded),
                "total": float(scored) + float(conceded),
            }
        )
        if len(selected) >= limit:
            break
    matches = len(selected)
    if matches == 0:
        return {"matches": 0, "gpg": None, "gapg": None, "totals": []}
    return {
        "matches": matches,
        "gpg": sum(item["scored"] for item in selected) / matches,
        "gapg": sum(item["conceded"] for item in selected) / matches,
        "totals": [item["total"] for item in selected],
    }


def line_hits(totals: list[float], line: float) -> tuple[int, int]:
    over = sum(1 for total in totals if total > line)
    under = sum(1 for total in totals if total < line)
    return over, under


def smoothed_over_rate(over_hits: int, matches: int) -> float:
    """Laplace: five straight overs is not certainty."""
    if matches <= 0:
        return 0.5
    return (over_hits + 1.0) / (matches + 2.0)


def mix_weighted(components: dict[str, dict]) -> tuple[dict[str, float] | None, dict]:
    """Blend present components; drop missing ones and re-normalize weights."""
    present = {
        name: block
        for name, block in components.items()
        if block and block.get("probs") and block.get("weight", 0) > 0
    }
    total = sum(float(block["weight"]) for block in present.values())
    if total <= 0 or not present:
        return None, {"applied": False, "weights": {}}
    keys = next(iter(present.values()))["probs"].keys()
    mixed = {
        key: sum(float(block["weight"]) * block["probs"][key] for block in present.values())
        / total
        for key in keys
    }
    weights = {name: round(float(block["weight"]) / total, 3) for name, block in present.items()}
    return _normalize(mixed), {"applied": True, "weights": weights}


def _side_evidence(form: dict, line: float) -> dict:
    totals = form.get("totals") or []
    over, under = line_hits(totals, line)
    return {
        "matches": form["matches"],
        "gpg": None if form["gpg"] is None else round(form["gpg"], 3),
        "gapg": None if form["gapg"] is None else round(form["gapg"], 3),
        "lineHitsOver": over,
        "lineHitsUnder": under,
        "smoothedOver": round(smoothed_over_rate(over, form["matches"]), 3)
        if form["matches"]
        else None,
    }


def _rate_probs(home: dict, away: dict, market: str) -> tuple[dict[str, float] | None, dict]:
    if home["gpg"] is None or away["gpg"] is None:
        return None, {}
    expected_home = max(0.1, (home["gpg"] + away["gapg"]) / 2.0)
    expected_away = max(0.1, (away["gpg"] + home["gapg"]) / 2.0)
    try:
        probs = market_probabilities(score_grid(expected_home, expected_away), market)
    except (ValueError, OverflowError):
        return None, {}
    if not probs:
        return None, {}
    return probs, {
        "expectedHome": round(expected_home, 3),
        "expectedAway": round(expected_away, 3),
        "over": round(probs["over"], 3),
        "under": round(probs["under"], 3),
    }


def _line_probs(home: dict, away: dict, line: float) -> tuple[dict[str, float] | None, dict]:
    home_over_hits, _ = line_hits(home["totals"], line)
    away_over_hits, _ = line_hits(away["totals"], line)
    over = (
        smoothed_over_rate(home_over_hits, home["matches"])
        + smoothed_over_rate(away_over_hits, away["matches"])
    ) / 2.0
    probs = {"over": over, "under": 1.0 - over}
    return probs, {
        "homeHitsOver": home_over_hits,
        "awayHitsOver": away_over_hits,
        "over": round(over, 3),
        "under": round(1.0 - over, 3),
    }


def season_goal_rates(db, match, at, *, demo: bool = False) -> dict:
    """Season goals scored and conceded, as of this fixture. Not last-five form."""
    from app.modeling.data import standings_rows
    from app.modeling.standings import MIN_PLAYED, table

    meta = {"applied": False, "skipped": None}
    rows = standings_rows(db, match.competition_id, demo=demo)
    standing = table(rows, match.kickoff_utc, at)
    home = standing.get(match.home_team_id)
    away = standing.get(match.away_team_id)
    if (
        not home
        or not away
        or home["played"] < MIN_PLAYED
        or away["played"] < MIN_PLAYED
    ):
        meta["skipped"] = "thin_season"
        return meta

    def side(entry: dict) -> dict:
        played = float(entry["played"])
        return {
            "played": int(entry["played"]),
            "gpg": round(entry["for"] / played, 3),
            "gapg": round(entry["against"] / played, 3),
        }

    home_s, away_s = side(home), side(away)
    expected_home = (home_s["gpg"] + away_s["gapg"]) / 2.0
    expected_away = (away_s["gpg"] + home_s["gapg"]) / 2.0
    meta.update(
        {
            "applied": True,
            "skipped": None,
            "home": home_s,
            "away": away_s,
            "expectedHome": round(expected_home, 3),
            "expectedAway": round(expected_away, 3),
            "expectedTotal": round(expected_home + expected_away, 3),
        }
    )
    return meta


def apply_goals_ou_form_layer(
    db,
    match,
    market: str,
    probabilities: dict[str, float],
    at,
    *,
    demo: bool = False,
) -> tuple[dict[str, float], dict]:
    """Blend last-five GPG/GA, line-hit rate, and xG onto the family baseline."""
    layer = {
        "applied": False,
        "skipped": None,
        "weights": {},
        "configuredWeights": {
            "baseline": settings.goals_ou_baseline_weight,
            "rates": settings.goals_ou_rates_weight,
            "line": settings.goals_ou_line_weight,
            "xg": settings.goals_ou_xg_weight,
        },
    }
    if not is_goals_total(market):
        layer["skipped"] = "not_goals_total"
        return dict(probabilities), layer

    sample = match_sample(db, match, at, "goals", demo=demo)
    from app.services.evidence_layers import _support_goal_rates

    components, meta = form_components(
        sample.get("rows") or [],
        match.home_team_id,
        match.away_team_id,
        market,
        _support_goal_rates(db, match, at, demo),
    )
    layer.update(meta)
    layer["season"] = season_goal_rates(db, match, at, demo=demo)
    weights = {
        "baseline": settings.goals_ou_baseline_weight,
        "rates": settings.goals_ou_rates_weight,
        "line": settings.goals_ou_line_weight,
        "xg": settings.goals_ou_xg_weight,
    }
    components = {
        name: {"weight": weights[name], "probs": probs}
        for name, probs in {"baseline": dict(probabilities), **components}.items()
    }

    extra = {name: block for name, block in components.items() if name != "baseline"}
    if not extra:
        layer["skipped"] = "no_form_components"
        return dict(probabilities), layer

    mixed, mix_meta = mix_weighted(components)
    if not mixed:
        layer["skipped"] = "mix_failed"
        return dict(probabilities), layer

    layer.update({"applied": True, "skipped": None, "weights": mix_meta["weights"]})
    return mixed, layer


def form_components(
    rows: list[dict], home_id: str, away_id: str, market: str, support
) -> tuple[dict[str, dict[str, float]], dict]:
    """Probabilities each non-model component votes for, plus their evidence.

    Pure, so serving and the layer backtest score the same components. `support` is
    the (home, away, meta) tuple from `support_goal_rates`, or None.
    """
    spec = parse_market(market)
    home = team_goal_form(rows, home_id)
    away = team_goal_form(rows, away_id)
    meta = {
        "home": _side_evidence(home, spec.line),
        "away": _side_evidence(away, spec.line),
    }
    floor = settings.goals_ou_form_min_matches
    both_sides = home["matches"] >= floor and away["matches"] >= floor
    components: dict[str, dict[str, float]] = {}
    if both_sides:
        rate_probs, rate_meta = _rate_probs(home, away, market)
        if rate_probs:
            components["rates"] = rate_probs
            meta["rates"] = rate_meta
        line_probs, line_meta = _line_probs(home, away, spec.line)
        components["line"] = line_probs
        meta["line"] = line_meta
    meta["formReady"] = both_sides
    xg_layer = {"applied": False, "weight": 0.0, "skipped": None}
    if support:
        lh_s, la_s, support_meta = support
        try:
            xg_probs = market_probabilities(score_grid(lh_s, la_s), market)
        except (ValueError, OverflowError):
            xg_probs = None
        if xg_probs:
            components["xg"] = xg_probs
            xg_layer.update(
                {
                    "applied": True,
                    "skipped": None,
                    "source": support_meta["source"],
                    "expectedHome": round(lh_s, 3),
                    "expectedAway": round(la_s, 3),
                    "homeFields": support_meta["homeFields"],
                    "awayFields": support_meta["awayFields"],
                    "conversion": support_meta.get("conversion"),
                    "over": round(xg_probs["over"], 3),
                    "under": round(xg_probs["under"], 3),
                }
            )
        else:
            xg_layer["skipped"] = "xg_probs_unavailable"
    else:
        xg_layer["skipped"] = "insufficient_support_coverage"
    meta["xg"] = xg_layer
    return components, meta


def cheap_goals_over_reason(forecast, selection: str) -> str | None:
    """Back-compat alias for the goals Over screen."""
    return goals_over_reason(forecast, selection)


def goals_over_reason(forecast, selection: str) -> str | None:
    """Withhold Over only on a grind. A side that actually scores still allows Over.

    Betis/Getafe: both score little and concede little, so the total may not clear
    the line. Sevilla/Barcelona: one attack is live, so Over 1.5 / 2.5 staying
    easy is the point — do not hide that as a cheap line.
    """
    if selection != "over":
        return None
    spec = parse_market(forecast.market)
    if not spec or spec.family != "goals" or spec.scope != "total" or spec.line is None:
        return None
    evidence = forecast.evidence or {}
    form = (evidence.get("layers") or {}).get("form") or {}
    # The screen reads form evidence even when the form layer does not move the
    # probability; it can only withhold a selection.
    if not form.get("formReady"):
        return None
    expected = _screen_expected_total(evidence, form)
    if expected is None:
        return None
    if expected < spec.line + settings.goals_ou_tight_over_gap:
        return "tight_goals_over"
    return None


def _screen_expected_total(evidence: dict, form: dict) -> float | None:
    season = form.get("season") or {}
    if season.get("applied") and season.get("expectedTotal") is not None:
        return float(season["expectedTotal"])
    return _form_expected_total(evidence, form)


def _form_expected_total(evidence: dict, form: dict) -> float | None:
    rates = form.get("rates") or {}
    home = rates.get("expectedHome")
    away = rates.get("expectedAway")
    if home is not None and away is not None:
        return float(home) + float(away)
    home = evidence.get("expected_home")
    away = evidence.get("expected_away")
    if home is not None and away is not None:
        return float(home) + float(away)
    return None
