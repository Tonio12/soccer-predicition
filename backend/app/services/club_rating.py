"""Club strength as league level plus how far a team sits from that league's average.

A Premier League badge does not outrank PSG. European results set league level;
domestic results set the residual. Thin records shrink toward the league mean.
"""

from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from app.config import settings
from app.modeling.data import standings_rows
from app.services.evidence import utc

# Domestic tables live here. Cups and Europe only connect leagues to each other.
CONNECTOR_COMPETITIONS = {
    "ucl",
    "europa",
    "conference",
    "nations",
    "afcon",
    "libertadores",
    "sudamericana",
    "facup",
    "eflcup",
    "copadelrey",
    "coppaitalia",
    "dfbpokal",
    "coupedefrance",
    "knvbbeker",
    "tacaportugal",
    "copadobrasil",
}


def _weight(kickoff, cutoff, half_life: float) -> float:
    days = max(0.0, (utc(cutoff) - utc(kickoff)).total_seconds() / 86400)
    return 2 ** (-days / max(1.0, half_life))


def _home_leagues(rows: list[dict]) -> dict[str, str]:
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        competition = row.get("competition")
        if not competition or competition in CONNECTOR_COMPETITIONS:
            continue
        counts[row["home"]][competition] += 1
        counts[row["away"]][competition] += 1
    return {
        team: counter.most_common(1)[0][0]
        for team, counter in counts.items()
        if counter
    }


def _massey(rows: list[dict], cutoff, teams: list[str]) -> tuple[dict[str, float], dict[str, int]]:
    """Zero-sum ratings from goal difference. Isolated groups stay mean-zero."""
    if len(teams) < 2 or len(rows) < 1:
        return {}, {}
    index = {team: i for i, team in enumerate(teams)}
    n = len(teams)
    xs = []
    ys = []
    weights = []
    played = {team: 0 for team in teams}
    half_life = settings.club_rating_half_life_days
    cap = settings.club_rating_gd_cap
    prior = settings.club_rating_prior
    for row in rows:
        weight = _weight(row["kickoff"], cutoff, half_life)
        if weight < 1e-6 or row["home"] not in index or row["away"] not in index:
            continue
        goal_diff = max(-cap, min(cap, float(row["home_value"]) - float(row["away_value"])))
        x = np.zeros(n + 1)
        x[index[row["home"]]] = 1.0
        x[index[row["away"]]] = -1.0
        x[-1] = 1.0
        xs.append(x)
        ys.append(goal_diff)
        weights.append(weight)
        played[row["home"]] += 1
        played[row["away"]] += 1
    if not xs:
        return {}, played
    for i in range(n):
        x = np.zeros(n + 1)
        x[i] = 1.0
        xs.append(x)
        ys.append(0.0)
        weights.append(prior)
    ha = np.zeros(n + 1)
    ha[-1] = 1.0
    xs.append(ha)
    ys.append(0.25)
    weights.append(prior)
    constraint = np.zeros(n + 1)
    constraint[:n] = 1.0
    xs.append(constraint)
    ys.append(0.0)
    weights.append(100.0)
    design = np.vstack(xs)
    target = np.asarray(ys, dtype=float)
    scale = np.sqrt(np.asarray(weights, dtype=float))
    solution, *_ = np.linalg.lstsq(design * scale[:, None], target * scale, rcond=None)
    return {team: float(solution[i]) for i, team in enumerate(teams)}, played


def _league_offsets(
    connectors: list[dict],
    cutoff,
    residual: dict[str, float],
    home_league: dict[str, str],
) -> dict[str, float]:
    leagues = sorted({home_league[team] for team in home_league})
    if len(leagues) < 2 or not connectors:
        return {league: 0.0 for league in leagues}
    index = {league: i for i, league in enumerate(leagues)}
    n = len(leagues)
    xs = []
    ys = []
    weights = []
    half_life = settings.club_rating_half_life_days
    cap = settings.club_rating_gd_cap
    prior = settings.club_rating_prior
    for row in connectors:
        home_l = home_league.get(row["home"])
        away_l = home_league.get(row["away"])
        if not home_l or not away_l or home_l == away_l:
            continue
        weight = _weight(row["kickoff"], cutoff, half_life)
        if weight < 1e-6:
            continue
        expected = residual.get(row["home"], 0.0) - residual.get(row["away"], 0.0)
        goal_diff = max(-cap, min(cap, float(row["home_value"]) - float(row["away_value"])))
        x = np.zeros(n)
        x[index[home_l]] = 1.0
        x[index[away_l]] = -1.0
        xs.append(x)
        ys.append(goal_diff - expected)
        weights.append(weight)
    if not xs:
        return {league: 0.0 for league in leagues}
    for i in range(n):
        x = np.zeros(n)
        x[i] = 1.0
        xs.append(x)
        ys.append(0.0)
        weights.append(prior)
    constraint = np.ones(n)
    xs.append(constraint)
    ys.append(0.0)
    weights.append(100.0)
    design = np.vstack(xs)
    target = np.asarray(ys, dtype=float)
    scale = np.sqrt(np.asarray(weights, dtype=float))
    solution, *_ = np.linalg.lstsq(design * scale[:, None], target * scale, rcond=None)
    return {league: float(solution[i]) for i, league in enumerate(leagues)}


def fit_club_ratings(rows: list[dict], cutoff) -> dict[str, dict]:
    """Domestic residual, then league level from cups and Europe."""
    cutoff = utc(cutoff)
    eligible = [
        row
        for row in rows
        if utc(row["kickoff"]) < cutoff
        and row.get("home_value") is not None
        and row.get("away_value") is not None
    ]
    if len(eligible) < 8:
        return {}
    home_league = _home_leagues(eligible)
    domestic = [
        row for row in eligible if row.get("competition") not in CONNECTOR_COMPETITIONS
    ]
    connectors = [
        row for row in eligible if row.get("competition") in CONNECTOR_COMPETITIONS
    ]
    residual: dict[str, float] = {}
    played: dict[str, int] = {}
    by_league: dict[str, list[dict]] = defaultdict(list)
    for row in domestic:
        by_league[row["competition"]].append(row)
    for league, league_rows in by_league.items():
        teams = sorted(
            {row["home"] for row in league_rows} | {row["away"] for row in league_rows}
        )
        ratings, games = _massey(league_rows, cutoff, teams)
        residual.update(ratings)
        for team, count in games.items():
            played[team] = played.get(team, 0) + count
    offsets = _league_offsets(connectors, cutoff, residual, home_league)
    shrink = settings.club_rating_shrink_matches
    teams = sorted({row["home"] for row in eligible} | {row["away"] for row in eligible})
    out = {}
    for team in teams:
        league = home_league.get(team)
        mean = offsets.get(league, 0.0) if league else 0.0
        res = residual.get(team, 0.0)
        games = played.get(team, 0)
        credibility = games / (games + shrink) if games else 0.0
        out[team] = {
            "strength": mean + credibility * res,
            "rating": mean + res,
            "residual": res,
            "league": league,
            "league_strength": mean if league in offsets else None,
            "played": games,
        }
    return out


def club_ratings(db, cutoff, demo: bool = False) -> dict[str, dict]:
    cutoff = utc(cutoff)
    cache = db.info.setdefault("club_ratings", {})
    key = (demo, int(cutoff.timestamp() // 300))
    if key not in cache:
        rows = [
            row
            for row in standings_rows(db, None, demo)
            if utc(row["available_at"]) <= cutoff
        ]
        cache[key] = fit_club_ratings(rows, cutoff)
    return cache[key]


def club_strength_delta(db, match, cutoff, demo: bool = False) -> float | None:
    ratings = club_ratings(db, cutoff, demo)
    home = ratings.get(match.home_team_id)
    away = ratings.get(match.away_team_id)
    if not home or not away:
        return None
    return float(home["strength"] - away["strength"])


def club_favorite_side(db, match, cutoff=None, demo: bool | None = None) -> tuple[str | None, float]:
    """Stronger club on the rating, if the gap is real. Never uses a league ladder."""
    demo = match.provider == "bootstrap" if demo is None else demo
    delta = club_strength_delta(db, match, utc(cutoff or match.kickoff_utc), demo)
    if delta is None or abs(delta) < settings.club_rating_min_gap:
        return None, 0.0
    return ("home" if delta > 0 else "away"), abs(delta)


def rating_snapshot(db, match, cutoff, demo: bool = False) -> dict | None:
    ratings = club_ratings(db, cutoff, demo)
    home = ratings.get(match.home_team_id)
    away = ratings.get(match.away_team_id)
    if not home or not away:
        return None
    return {
        "home": {key: home[key] for key in ("strength", "residual", "league", "league_strength", "played")},
        "away": {key: away[key] for key in ("strength", "residual", "league", "league_strength", "played")},
        "delta": home["strength"] - away["strength"],
    }
