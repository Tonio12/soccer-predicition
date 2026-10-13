"""Prefer wins, overs, corners and shots over BTTS no and thin unders.

BTTS no is a hard call even when both attacks look weak — weak sides still score,
and weak defences often concede. Campaigns, weekend boards and headlines should
gravitate toward the favourite win, overs, and corner/shot volume instead.
"""

from __future__ import annotations

from app.services.favorite_win import is_favorite_win
from app.services.market_specs import is_team_corners_win, parse_market

# Higher ranks first when sorting picks.
TIER_FAVORITE_WIN = 50
TIER_ANY_WIN = 40
TIER_TEAM_CORNERS = 36
TIER_SHOTS_OVER = 32
TIER_SHOTS_ON_TARGET_OVER = 31
TIER_CORNERS_OVER = 30
TIER_GOALS_OVER = 28
TIER_OTHER_OVER = 24
TIER_BTTS_YES = 16
TIER_OTHER = 10
TIER_UNDER = 4
TIER_DRAW = 2
TIER_BTTS_NO = 0


def selection_withhold_reason(market: str, selection: str) -> str | None:
    """Withhold selections we do not want on slips, even when the % is high."""
    if market == "btts" and selection == "no":
        return "btts_no_difficult"
    return None


def preference_tier(market: str, selection: str, favorite: str | None = None) -> int:
    """Higher is better. Wins and overs beat BTTS no and unders."""
    if is_favorite_win(market, selection, favorite):
        return TIER_FAVORITE_WIN
    if market == "1x2" and selection in {"home", "away"}:
        return TIER_ANY_WIN
    if market == "1x2" and selection == "draw":
        return TIER_DRAW
    if is_team_corners_win(market, selection):
        return TIER_TEAM_CORNERS
    if selection == "over":
        spec = parse_market(market)
        family = spec.family if spec else ""
        if family == "shots":
            return TIER_SHOTS_OVER
        if family == "shots_on_target":
            return TIER_SHOTS_ON_TARGET_OVER
        if family == "corners":
            return TIER_CORNERS_OVER
        if family == "goals":
            return TIER_GOALS_OVER
        return TIER_OTHER_OVER
    if market == "btts" and selection == "yes":
        return TIER_BTTS_YES
    if market == "btts" and selection == "no":
        return TIER_BTTS_NO
    if selection == "under":
        return TIER_UNDER
    return TIER_OTHER


def preference_sort_key(
    market: str,
    selection: str,
    probability: float,
    favorite: str | None = None,
    odds: float | None = None,
) -> tuple:
    """Sort key for reverse=True: tier, then probability, then shorter odds."""
    return (
        preference_tier(market, selection, favorite),
        float(probability or 0.0),
        -(float(odds) if odds is not None else 0.0),
    )
