"""Corner totals from each side's recent for/against, not venue-only rates.

A recency Poisson that only uses away games will treat Barcelona as a 4-corner
side because they have two away samples. Corner volume is a team habit across
venues; home advantage is a small split on top, not a replacement for the rate.

A stronger side that also keeps the ball (Barcelona) starves the other team of
corners. Quality mismatch alone does not inflate corner volume.
"""

from __future__ import annotations

import numpy as np

from app.config import settings
from app.modeling.core import weights
from app.services.market_specs import parse_market


def is_corners_total(market: str) -> bool:
    spec = parse_market(market)
    return bool(
        spec and spec.family == "corners" and spec.scope == "total" and spec.line is not None
    )


def _possession_share(value) -> float | None:
    if value is None:
        return None
    try:
        share = float(value)
    except (TypeError, ValueError):
        return None
    if share > 1.5:
        share = share / 100.0
    if not 0.0 <= share <= 1.0:
        return None
    return share


def team_corner_rates(rows: list[dict], team_id: str, cutoff, half_life: float, limit: int | None = None):
    """Time-weighted corners won and conceded, every venue, newest first."""
    limit = settings.count_history_matches if limit is None else limit
    selected = []
    for row in sorted(rows, key=lambda item: item["kickoff"], reverse=True):
        if row["home"] != team_id and row["away"] != team_id:
            continue
        won = row["home_value"] if row["home"] == team_id else row["away_value"]
        conceded = row["away_value"] if row["home"] == team_id else row["home_value"]
        selected.append(dict(row, won=float(won), conceded=float(conceded)))
        if len(selected) >= limit:
            break
    if not selected:
        return None
    w = weights(selected, cutoff, half_life)
    if w.sum() <= 0:
        return None
    return {
        "matches": len(selected),
        "for": float(np.average([row["won"] for row in selected], weights=w)),
        "against": float(np.average([row["conceded"] for row in selected], weights=w)),
        "totals": [row["won"] + row["conceded"] for row in selected],
    }


def team_possession_rate(
    rows: list[dict], team_id: str, cutoff, half_life: float, limit: int | None = None
) -> dict | None:
    """Time-weighted possession share, every venue. Thin samples return None."""
    selected = []
    cap = settings.count_history_matches if limit is None else limit
    for row in sorted(rows, key=lambda item: item["kickoff"], reverse=True):
        if row["home"] != team_id and row["away"] != team_id:
            continue
        raw = row.get("home_possession") if row["home"] == team_id else row.get("away_possession")
        share = _possession_share(raw)
        if share is None:
            continue
        selected.append(dict(row, possession=share))
        if len(selected) >= cap:
            break
    if len(selected) < settings.corners_possession_min_matches:
        return None
    w = weights(selected, cutoff, half_life)
    if w.sum() <= 0:
        return None
    return {
        "matches": len(selected),
        "share": float(np.average([row["possession"] for row in selected], weights=w)),
    }


def _venue_games(rows: list[dict], team_id: str, venue: str) -> int:
    return sum(1 for row in rows if row.get(venue) == team_id)


def overall_corner_means(rows: list[dict], cutoff, home_id: str, away_id: str):
    """(home, away) expected corners from attack + opponent concession."""
    half_life = settings.count_half_life_days
    home = team_corner_rates(rows, home_id, cutoff, half_life)
    away = team_corner_rates(rows, away_id, cutoff, half_life)
    min_n = settings.corners_form_min_matches
    if (
        not home
        or not away
        or home["matches"] < min_n
        or away["matches"] < min_n
    ):
        return None
    lambda_home = max(0.1, (home["for"] + away["against"]) / 2.0)
    lambda_away = max(0.1, (away["for"] + home["against"]) / 2.0)
    home_factor = settings.corners_form_home_factor
    lambda_home *= home_factor
    lambda_away *= max(0.5, 2.0 - home_factor)
    return lambda_home, lambda_away, home, away


def apply_possession_squeeze(
    lambda_home: float,
    lambda_away: float,
    home_possession: float | None,
    away_possession: float | None,
    club_delta: float | None,
) -> tuple[float, float, dict]:
    """Cut the weaker side's corners when a stronger team also keeps the ball."""
    meta = {
        "applied": False,
        "skipped": None,
        "cut": 0.0,
        "favorite": None,
        "homePossession": None if home_possession is None else round(home_possession, 3),
        "awayPossession": None if away_possession is None else round(away_possession, 3),
        "clubDelta": None if club_delta is None else round(float(club_delta), 3),
    }
    if home_possession is None or away_possession is None:
        meta["skipped"] = "thin_possession"
        return lambda_home, lambda_away, meta
    if club_delta is None:
        meta["skipped"] = "no_strength_gap"
        return lambda_home, lambda_away, meta
    gap = abs(home_possession - away_possession)
    if gap < settings.corners_possession_min_gap:
        meta["skipped"] = "even_possession"
        return lambda_home, lambda_away, meta
    if abs(club_delta) < settings.club_rating_min_gap:
        meta["skipped"] = "even_strength"
        return lambda_home, lambda_away, meta
    poss_side = "home" if home_possession > away_possession else "away"
    strength_side = "home" if club_delta > 0 else "away"
    if poss_side != strength_side:
        meta["skipped"] = "strength_without_the_ball"
        return lambda_home, lambda_away, meta
    cut = min(settings.corners_possession_cut_cap, settings.corners_possession_cut * gap)
    if poss_side == "home":
        lambda_away = lambda_away * (1.0 - cut)
    else:
        lambda_home = lambda_home * (1.0 - cut)
    meta.update(
        {
            "applied": True,
            "skipped": None,
            "cut": round(cut, 3),
            "favorite": poss_side,
        }
    )
    return lambda_home, lambda_away, meta


def apply_corner_means(
    rows: list[dict],
    cutoff,
    home_id: str,
    away_id: str,
    venue_means: tuple[float, float] | None,
    club_delta: float | None = None,
    possession: bool = True,
):
    """Blend overall rates with the venue Poisson. Thin venue samples get less weight.

    `possession=False` leaves out the possession squeeze, which is gated separately.
    """
    overall = overall_corner_means(rows, cutoff, home_id, away_id)
    if not overall:
        if venue_means is None:
            return None, None, {"applied": False, "skipped": "thin_sample"}
        return venue_means[0], venue_means[1], {"applied": False, "skipped": "thin_sample"}
    lambda_home, lambda_away, home, away = overall
    venue_n = min(
        _venue_games(rows, home_id, "home"),
        _venue_games(rows, away_id, "away"),
    )
    venue_share = venue_n / (venue_n + settings.corners_form_venue_prior)
    if venue_means is None:
        venue_share = 0.0
        venue_home = lambda_home
        venue_away = lambda_away
    else:
        venue_home, venue_away = venue_means
    overall_share = 1.0 - venue_share
    mixed_home = overall_share * lambda_home + venue_share * venue_home
    mixed_away = overall_share * lambda_away + venue_share * venue_away
    home_poss = team_possession_rate(rows, home_id, cutoff, settings.count_half_life_days)
    away_poss = team_possession_rate(rows, away_id, cutoff, settings.count_half_life_days)
    if possession:
        mixed_home, mixed_away, squeeze = apply_possession_squeeze(
            mixed_home,
            mixed_away,
            None if home_poss is None else home_poss["share"],
            None if away_poss is None else away_poss["share"],
            club_delta,
        )
    else:
        squeeze = {"applied": False, "skipped": "layer_disabled", "cut": 0.0}
    meta = {
        "applied": True,
        "skipped": None,
        "expectedHome": round(mixed_home, 3),
        "expectedAway": round(mixed_away, 3),
        "overallHome": round(lambda_home, 3),
        "overallAway": round(lambda_away, 3),
        "venueHome": None if venue_means is None else round(venue_home, 3),
        "venueAway": None if venue_means is None else round(venue_away, 3),
        "overallWeight": round(overall_share, 3),
        "venueWeight": round(venue_share, 3),
        "venueGames": venue_n,
        "possession": squeeze,
        "home": {
            "matches": home["matches"],
            "for": round(home["for"], 3),
            "against": round(home["against"], 3),
        },
        "away": {
            "matches": away["matches"],
            "for": round(away["for"], 3),
            "against": round(away["against"], 3),
        },
    }
    return mixed_home, mixed_away, meta
