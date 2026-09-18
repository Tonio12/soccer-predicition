"""Prefer the 1x2 win when one side is a clear, consistent favourite."""

from __future__ import annotations

from app.config import settings
from app.models import Match
from app.services.club_rating import club_favorite_side

FINISHED = "finished"


def clear_favorite_side(calibrated: dict | None) -> str | None:
    """Home or away if the win probability is clearly in front. Never draw."""
    if not calibrated:
        return None
    home = calibrated.get("home")
    draw = calibrated.get("draw")
    away = calibrated.get("away")
    if home is None or draw is None or away is None:
        return None
    ranked = sorted(
        (("home", float(home)), ("draw", float(draw)), ("away", float(away))),
        key=lambda item: item[1],
        reverse=True,
    )
    side, top = ranked[0]
    if side == "draw":
        return None
    if top < settings.favorite_win_min_probability:
        return None
    if top - ranked[1][1] < settings.favorite_win_min_gap:
        return None
    return side


def recent_wins(db, team_id: str, before, limit: int | None = None) -> dict:
    """Last finished results for one team, using the stored scoreline."""
    limit = limit or settings.favorite_win_form_matches
    rows = (
        db.query(Match)
        .filter(
            Match.status == FINISHED,
            Match.kickoff_utc < before,
            (Match.home_team_id == team_id) | (Match.away_team_id == team_id),
        )
        .order_by(Match.kickoff_utc.desc())
        .limit(limit)
        .all()
    )
    wins = draws = losses = 0
    for match in rows:
        if match.home_score is None or match.away_score is None:
            continue
        if match.home_team_id == team_id:
            scored, conceded = match.home_score, match.away_score
        else:
            scored, conceded = match.away_score, match.home_score
        if scored > conceded:
            wins += 1
        elif scored == conceded:
            draws += 1
        else:
            losses += 1
    played = wins + draws + losses
    return {"played": played, "wins": wins, "draws": draws, "losses": losses}


def wins_consistently(record: dict) -> bool:
    """True when the recent strip is mostly wins, not a mixed or losing run."""
    if record["played"] < settings.favorite_win_form_matches:
        return False
    return record["wins"] >= settings.favorite_win_min_wins


def consistent_favorite_side(
    db, match: Match, calibrated: dict | None, at=None
) -> str | None:
    """1x2 side to prefer, or None when the favourite is not clear and winning.

    Club rating can veto a model favourite (a PL side over PSG) and can name the
    favourite when the win line is muddy but one club is clearly stronger.
    """
    model_side = clear_favorite_side(calibrated)
    rating_side, gap = club_favorite_side(db, match, cutoff=at)
    if model_side:
        team_id = match.home_team_id if model_side == "home" else match.away_team_id
        if not wins_consistently(recent_wins(db, team_id, match.kickoff_utc)):
            return None
        if rating_side and rating_side != model_side and gap >= settings.club_rating_min_gap:
            return None
        return model_side
    if rating_side:
        team_id = match.home_team_id if rating_side == "home" else match.away_team_id
        if wins_consistently(recent_wins(db, team_id, match.kickoff_utc)):
            return rating_side
    return None


def is_favorite_win(market: str, selection: str, favorite: str | None) -> bool:
    return bool(favorite) and market == "1x2" and selection == favorite
