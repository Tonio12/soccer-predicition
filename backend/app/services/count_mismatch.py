"""Favorite-vs-weak-side adjustment for shot and goal counts.

A recency Poisson treats the favorite's mixed-opposition average as a cap. Against a
much weaker side that average is the floor, not the ceiling: the strong team shoots
and scores more, and the total is not safely under a high line. Corners stay off this
path; volume there is mostly playstyle, not a quality mismatch.
"""

from __future__ import annotations

from app.config import settings
from app.services.market_specs import parse_market

MISMATCH_FAMILIES = ("goals", "shots", "shots_on_target")


def form_ppg_delta(
    rows: list[dict], home_id: str, away_id: str, limit: int = 5
) -> float | None:
    """Signed (home − away) points rate from recent results, scaled like standings."""

    def ppg(team: str) -> float | None:
        points = 0.0
        played = 0
        for row in sorted(rows, key=lambda item: item["kickoff"], reverse=True):
            if row["home"] != team and row["away"] != team:
                continue
            scored = row["home_value"] if row["home"] == team else row["away_value"]
            conceded = row["away_value"] if row["home"] == team else row["home_value"]
            points += 3 if scored > conceded else 1 if scored == conceded else 0
            played += 1
            if played >= limit:
                break
        if played < 3:
            return None
        return points / played

    home = ppg(home_id)
    away = ppg(away_id)
    if home is None or away is None:
        return None
    return (home - away) / 3.0


def mismatch_signal(
    features: dict, rows: list[dict], home_id: str, away_id: str, club_delta: float | None = None
) -> float:
    """Largest-magnitude quality gap: club rating, table standing, or recent results."""
    candidates = []
    if club_delta is not None and abs(club_delta) > 0:
        candidates.append(float(club_delta))
    standings = features.get("ppg_delta")
    if isinstance(standings, (int, float)):
        candidates.append(float(standings))
    form = form_ppg_delta(rows, home_id, away_id)
    if form is not None:
        candidates.append(form)
    if not candidates:
        return 0.0
    return max(candidates, key=abs)


def is_blowout_mismatch(mismatch: float) -> bool:
    """True when one side is far stronger (Bayern vs Union, not a 0.3 PPG gap)."""
    return abs(float(mismatch)) >= settings.count_mismatch_blowout_ppg


def adjust_count_means(
    lambda_home: float, lambda_away: float, mismatch: float, family: str
) -> tuple[float, float, dict]:
    """Inflate the favorite's expected count and add a heavier tail."""
    meta = {
        "applied": False,
        "mismatch": round(float(mismatch), 3),
        "boost": 0.0,
        "dispersion": 0.0,
        "family": family,
        "blowout": False,
    }
    if family not in MISMATCH_FAMILIES:
        meta["skipped"] = "family_without_blowout_tail"
        return lambda_home, lambda_away, meta
    floor = settings.count_mismatch_min_ppg
    if abs(mismatch) < floor:
        meta["skipped"] = "even_matchup"
        return lambda_home, lambda_away, meta
    blowout = is_blowout_mismatch(mismatch)
    cap = (
        settings.count_mismatch_boost_cap_blowout
        if blowout
        else settings.count_mismatch_boost_cap
    )
    dispersion = (
        settings.count_mismatch_dispersion_blowout
        if blowout
        else settings.count_mismatch_dispersion
    )
    excess = abs(mismatch) - floor
    span = max(1e-6, 1.0 - floor)
    boost = min(cap, settings.count_mismatch_boost * excess / span)
    if mismatch >= 0:
        lambda_home = lambda_home * (1.0 + boost)
    else:
        lambda_away = lambda_away * (1.0 + boost)
    meta.update(
        {
            "applied": True,
            "skipped": None,
            "boost": round(boost, 3),
            "dispersion": dispersion,
            "blowout": blowout,
            "favorite": "home" if mismatch >= 0 else "away",
        }
    )
    return lambda_home, lambda_away, meta


def mismatch_under_reason(forecast, selection: str) -> str | None:
    """Withhold unders that still assume the favorite cannot over-produce."""
    if selection != "under":
        return None
    evidence = forecast.evidence or {}
    meta = evidence.get("mismatch") or {}
    if not meta.get("applied"):
        return None
    spec = parse_market(forecast.market)
    if not spec or spec.family not in MISMATCH_FAMILIES or spec.line is None:
        return None
    mismatch = float(meta.get("mismatch") or 0.0)
    if meta.get("blowout") is True or is_blowout_mismatch(mismatch):
        return "mismatch_under_uncapped"
    home = float(evidence.get("expected_home") or 0.0)
    away = float(evidence.get("expected_away") or 0.0)
    mean = home if spec.scope == "home" else away if spec.scope == "away" else home + away
    if mean <= 0:
        return None
    if spec.line < mean * settings.count_mismatch_under_line_factor:
        return "mismatch_under_uncapped"
    return None
