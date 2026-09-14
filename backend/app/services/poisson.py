from __future__ import annotations

import math
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Match, MatchStat, OddsSnapshot, Prediction, Team

MAX_GOALS = 8
MIN_SAMPLE = 3
PRIOR_GAMES = 5
RECENT_LIMIT = 16
HOME_BUMP = 1.15
MARKET_BLEND = 0.45
PREFERRED_BOOKS = ("Bet365", "1xBet")
_REFRESH_SECONDS = 20 * 60
_last_refresh = 0.0
_context_cache: dict[tuple[str, str], list[tuple[str, str, int, int]]] = {}


def _pmf(k: int, lam: float) -> float:
    return math.exp(-lam) * (lam**k) / math.factorial(k)


def poisson_1x2(lambda_home: float, lambda_away: float) -> tuple[float, float, float]:
    home = draw = away = 0.0
    for h in range(MAX_GOALS + 1):
        ph = _pmf(h, lambda_home)
        for a in range(MAX_GOALS + 1):
            p = ph * _pmf(a, lambda_away)
            if h > a:
                home += p
            elif h == a:
                draw += p
            else:
                away += p
    total = home + draw + away
    if total <= 0:
        return (1 / 3, 1 / 3, 1 / 3)
    return home / total, draw / total, away / total


def p_btts_yes(lambda_home: float, lambda_away: float) -> float:
    return (1 - _pmf(0, lambda_home)) * (1 - _pmf(0, lambda_away))


def p_over_goals(lambda_home: float, lambda_away: float, line: float) -> float:
    over = total = 0.0
    for h in range(MAX_GOALS + 1):
        ph = _pmf(h, lambda_home)
        for a in range(MAX_GOALS + 1):
            p = ph * _pmf(a, lambda_away)
            total += p
            if h + a > line:
                over += p
    return over / total if total else 0.5


def _finished_in_competition(db: Session, competition_id: str, before: datetime) -> list[tuple[str, str, int, int]]:
    key = (competition_id, before.date().isoformat())
    cached = _context_cache.get(key)
    if cached is not None:
        return cached
    rows = (
        db.query(Match.home_team_id, Match.away_team_id, Match.home_score, Match.away_score)
        .filter(
            Match.status == "finished",
            Match.kickoff_utc < before,
            Match.competition_id == competition_id,
            Match.home_score.is_not(None),
            Match.away_score.is_not(None),
        )
        .order_by(Match.kickoff_utc.desc())
        .all()
    )
    packed = [(home_id, away_id, home or 0, away or 0) for home_id, away_id, home, away in rows]
    if len(_context_cache) > 48:
        _context_cache.clear()
    _context_cache[key] = packed
    return packed


def _side_pairs(
    rows: list[tuple[str, str, int, int]],
    team_id: str,
    is_home: bool,
    limit: int = RECENT_LIMIT,
) -> list[tuple[int, int]]:
    pairs: list[tuple[int, int]] = []
    for home_id, away_id, home_score, away_score in rows:
        if is_home and home_id == team_id:
            pairs.append((home_score, away_score))
        elif not is_home and away_id == team_id:
            pairs.append((away_score, home_score))
        if len(pairs) >= limit:
            break
    return pairs


def _team_side_pairs(db: Session, team_id: str, before: datetime, is_home: bool) -> list[tuple[int, int]]:
    column = Match.home_team_id if is_home else Match.away_team_id
    rows = (
        db.query(Match.home_team_id, Match.away_team_id, Match.home_score, Match.away_score)
        .filter(
            Match.status == "finished",
            Match.kickoff_utc < before,
            column == team_id,
            Match.home_score.is_not(None),
            Match.away_score.is_not(None),
        )
        .order_by(Match.kickoff_utc.desc())
        .limit(RECENT_LIMIT)
        .all()
    )
    packed = [(home_id, away_id, home or 0, away or 0) for home_id, away_id, home, away in rows]
    return _side_pairs(packed, team_id, is_home)


def _weighted_rate(pairs: list[tuple[int, int]], scored: bool) -> tuple[float, int]:
    if not pairs:
        return 0.0, 0
    simple = sum((goals_for if scored else goals_against) for goals_for, goals_against in pairs) / len(pairs)
    acc = 0.0
    weight_sum = 0.0
    for index, (goals_for, goals_against) in enumerate(pairs):
        weight = 0.90**index
        acc += (goals_for if scored else goals_against) * weight
        weight_sum += weight
    recency = acc / weight_sum
    return 0.8 * simple + 0.2 * recency, len(pairs)


def _shrink(rate: float, sample: int, league: float) -> float:
    prior = 3 if sample >= 12 else PRIOR_GAMES + 1
    if sample <= 0:
        return league
    return (rate * sample + league * prior) / (sample + prior)


def _league_means(rows: list[tuple[str, str, int, int]]) -> tuple[float, float]:
    if not rows:
        return 1.45, 1.15
    home = sum(item[2] for item in rows) / len(rows)
    away = sum(item[3] for item in rows) / len(rows)
    return max(home, 0.6), max(away, 0.5)


def _team_rates(db: Session, before: datetime, competition_id: str) -> dict[str, dict[str, float]]:
    rows = _finished_in_competition(db, competition_id, before)
    lg_home, lg_away = _league_means(rows)
    team_ids = {row[0] for row in rows} | {row[1] for row in rows}
    rates: dict[str, dict[str, float]] = {}
    for team_id in team_ids:
        home_pairs = _side_pairs(rows, team_id, True)
        away_pairs = _side_pairs(rows, team_id, False)
        if len(home_pairs) < MIN_SAMPLE:
            home_pairs = _team_side_pairs(db, team_id, before, True)
        if len(away_pairs) < MIN_SAMPLE:
            away_pairs = _team_side_pairs(db, team_id, before, False)
        home_gf, home_n = _weighted_rate(home_pairs, True)
        home_ga, _ = _weighted_rate(home_pairs, False)
        away_gf, away_n = _weighted_rate(away_pairs, True)
        away_ga, _ = _weighted_rate(away_pairs, False)
        rates[team_id] = {
            "home_gf": _shrink(home_gf, home_n, lg_home),
            "home_ga": _shrink(home_ga, home_n, lg_away),
            "away_gf": _shrink(away_gf, away_n, lg_away),
            "away_ga": _shrink(away_ga, away_n, lg_home),
            "sample": float(home_n + away_n),
            "lg_home": lg_home,
            "lg_away": lg_away,
        }
    return rates


def _implied_1x2(db: Session, match_id: str) -> dict[str, float] | None:
    rows = (
        db.query(OddsSnapshot)
        .filter(OddsSnapshot.match_id == match_id, OddsSnapshot.market == "1x2")
        .all()
    )
    by_book: dict[str, dict[str, float]] = {}
    for row in rows:
        if row.book in {"sharp", "retail_a", "retail_b"}:
            continue
        by_book.setdefault(row.book, {})[row.selection] = row.odds
    selections = None
    for book in PREFERRED_BOOKS:
        if {"home", "draw", "away"} <= (by_book.get(book) or {}).keys():
            selections = by_book[book]
            break
    if not selections:
        for values in by_book.values():
            if {"home", "draw", "away"} <= values.keys():
                selections = values
                break
    if not selections:
        return None
    inverse = {key: 1.0 / selections[key] for key in ("home", "draw", "away")}
    total = sum(inverse.values())
    return {key: inverse[key] / total for key in inverse}


def _blend(model: tuple[float, float, float], implied: dict[str, float] | None) -> tuple[float, float, float]:
    if not implied:
        return model
    blended = [
        (1 - MARKET_BLEND) * model[0] + MARKET_BLEND * implied["home"],
        (1 - MARKET_BLEND) * model[1] + MARKET_BLEND * implied["draw"],
        (1 - MARKET_BLEND) * model[2] + MARKET_BLEND * implied["away"],
    ]
    total = sum(blended)
    return blended[0] / total, blended[1] / total, blended[2] / total


def expected_goals(db: Session, match: Match) -> tuple[float, float] | None:
    rates = _team_rates(db, match.kickoff_utc, match.competition_id)
    home = rates.get(match.home_team_id)
    away = rates.get(match.away_team_id)
    if not home or not away:
        return None
    if home["sample"] < MIN_SAMPLE or away["sample"] < MIN_SAMPLE:
        return None
    lg_avg = max((home["lg_home"] + away["lg_away"]) / 2, 0.6)
    lambda_home = max(0.25, home["home_gf"] * away["away_ga"] / lg_avg) * HOME_BUMP
    lambda_away = max(0.25, away["away_gf"] * home["home_ga"] / lg_avg)
    return lambda_home, lambda_away


def _form_text(db: Session, team_id: str, before: datetime, competition_id: str | None = None) -> str:
    query = (
        db.query(Match)
        .filter(Match.status == "finished", Match.kickoff_utc < before)
        .filter((Match.home_team_id == team_id) | (Match.away_team_id == team_id))
    )
    if competition_id:
        query = query.filter(Match.competition_id == competition_id)
    rows = query.order_by(Match.kickoff_utc.desc()).limit(5).all()
    letters = []
    for match in reversed(rows):
        if match.home_score is None or match.away_score is None:
            continue
        if match.home_team_id == team_id:
            gf, ga = match.home_score, match.away_score
        else:
            gf, ga = match.away_score, match.home_score
        letters.append("W" if gf > ga else "D" if gf == ga else "L")
    return "".join(letters) if letters else "unavailable"


def _corners_lambda(db: Session, match: Match) -> float | None:
    rows = (
        db.query(MatchStat)
        .join(Match, Match.id == MatchStat.match_id)
        .filter(Match.kickoff_utc < match.kickoff_utc, Match.status == "finished")
        .filter(
            (MatchStat.team_id == match.home_team_id) | (MatchStat.team_id == match.away_team_id)
        )
        .all()
    )
    home_vals = [row.corners for row in rows if row.team_id == match.home_team_id and row.corners is not None]
    away_vals = [row.corners for row in rows if row.team_id == match.away_team_id and row.corners is not None]
    if len(home_vals) < 3 or len(away_vals) < 3:
        return None
    return (sum(home_vals[-5:]) / min(5, len(home_vals))) + (sum(away_vals[-5:]) / min(5, len(away_vals)))


def market_model_p(db: Session, match: Match, market: str, selection: str) -> float | None:
    if market == "1x2":
        prediction = match.prediction
        if not prediction:
            return None
        return {"home": prediction.home, "draw": prediction.draw, "away": prediction.away}.get(selection)
    lambdas = expected_goals(db, match)
    if not lambdas:
        return None
    lambda_home, lambda_away = lambdas
    if market == "btts":
        yes = p_btts_yes(lambda_home, lambda_away)
        if selection == "yes":
            return yes
        if selection == "no":
            return 1 - yes
        return None
    if market.startswith("goals_ou_"):
        try:
            line = float(market.rsplit("_", 1)[-1])
        except ValueError:
            return None
        over = p_over_goals(lambda_home, lambda_away, line)
        if selection == "over":
            return over
        if selection == "under":
            return 1 - over
        return None
    if market.startswith("corners_ou_"):
        try:
            line = float(market.rsplit("_", 1)[-1])
        except ValueError:
            return None
        lam = _corners_lambda(db, match)
        if lam is None:
            return None
        limit = int(line)
        under_eq = sum(_pmf(k, lam) for k in range(limit + 1))
        over = max(0.05, min(0.95, 1 - under_eq))
        if selection == "over":
            return over
        if selection == "under":
            return 1 - over
        return None
    return None


def predict_match(db: Session, match: Match, is_demo: bool) -> Prediction | None:
    if match.status in {"cancelled"}:
        return None
    rates = _team_rates(db, match.kickoff_utc, match.competition_id)
    home = rates.get(match.home_team_id)
    away = rates.get(match.away_team_id)
    if not home or not away:
        return None
    if home["sample"] < MIN_SAMPLE or away["sample"] < MIN_SAMPLE:
        return None

    lg_avg = max((home["lg_home"] + away["lg_away"]) / 2, 0.6)
    lambda_home = max(0.25, home["home_gf"] * away["away_ga"] / lg_avg) * HOME_BUMP
    lambda_away = max(0.25, away["away_gf"] * home["home_ga"] / lg_avg)
    p_home, p_draw, p_away = poisson_1x2(lambda_home, lambda_away)
    implied = None if is_demo else _implied_1x2(db, match.id)
    if implied:
        p_home, p_draw, p_away = _blend((p_home, p_draw, p_away), implied)
    predicted = max(
        (("home", p_home), ("draw", p_draw), ("away", p_away)),
        key=lambda item: item[1],
    )[0]

    home_team = db.get(Team, match.home_team_id)
    away_team = db.get(Team, match.away_team_id)
    source = "Local bootstrap sample" if is_demo else "Same-league finished matches plus bookmaker 1X2"
    factors = [
        {
            "label": "Home scoring rate",
            "explanation": (
                f"{home_team.name if home_team else 'Home'} recent home scoring {home['home_gf']:.2f} "
                f"goals, shrunk toward this competition mean ({home['lg_home']:.2f})."
            ),
            "source": source,
        },
        {
            "label": "Away scoring rate",
            "explanation": (
                f"{away_team.name if away_team else 'Away'} recent away scoring {away['away_gf']:.2f} "
                f"goals, shrunk toward this competition mean ({away['lg_away']:.2f})."
            ),
            "source": source,
        },
        {
            "label": "Expected goals",
            "explanation": (
                f"Projected {lambda_home:.2f}–{lambda_away:.2f} (home–away) from last {RECENT_LIMIT} "
                f"league matches per side."
            ),
            "source": source,
        },
        {
            "label": "Bookmaker 1X2",
            "explanation": (
                "Poisson 1X2 is mixed with Bet365/1xBet implied probabilities when those prices exist, "
                "so short-priced favorites are not stuck near 50%."
                if implied
                else "No Bet365/1xBet 1X2 snapshot yet; this is league Poisson only."
            ),
            "source": source,
        },
        {
            "label": "Recent form",
            "explanation": (
                f"Last five completed league results before kickoff: "
                f"{home_team.name if home_team else 'Home'} {_form_text(db, match.home_team_id, match.kickoff_utc, match.competition_id)}, "
                f"{away_team.name if away_team else 'Away'} {_form_text(db, match.away_team_id, match.kickoff_utc, match.competition_id)}."
            ),
            "source": source,
        },
    ]

    return Prediction(
        match_id=match.id,
        home=round(p_home, 6),
        draw=round(p_draw, 6),
        away=round(p_away, 6),
        predicted_outcome=predicted,
        generated_at=datetime.now(timezone.utc),
        model_version=settings.model_version,
        is_demo=is_demo,
        factors=factors,
    )


def _upcoming_matches(db: Session, full: bool) -> list[Match]:
    query = db.query(Match).filter(Match.status.in_(["scheduled", "live", "postponed", "finished"]))
    if full:
        return query.all()
    now = datetime.now(timezone.utc)
    return (
        query.filter(
            or_(
                Match.status.in_(["scheduled", "live", "postponed"]),
                and_(Match.status == "finished", Match.kickoff_utc >= now - timedelta(days=2)),
            )
        )
        .filter(Match.kickoff_utc >= now - timedelta(days=2))
        .filter(Match.kickoff_utc <= now + timedelta(days=14))
        .all()
    )


def refresh_predictions(db: Session, is_demo: bool, full: bool = False) -> int:
    global _last_refresh
    _context_cache.clear()
    count = 0
    for match in _upcoming_matches(db, full=full):
        prediction = predict_match(db, match, is_demo=is_demo)
        existing = db.get(Prediction, match.id)
        if existing:
            db.delete(existing)
            db.flush()
        if prediction:
            db.add(prediction)
            count += 1
    db.commit()
    _last_refresh = time.monotonic()
    return count


def _predictions_stale(db: Session) -> bool:
    row = (
        db.query(Prediction.model_version)
        .join(Match, Match.id == Prediction.match_id)
        .filter(Match.status.in_(["scheduled", "live"]))
        .first()
    )
    return row is None or row[0] != settings.model_version


def refresh_upcoming_predictions(db: Session, is_demo: bool = False, force: bool = False) -> int:
    global _last_refresh
    now = time.monotonic()
    stale = _predictions_stale(db)
    if not force and not stale and now - _last_refresh < _REFRESH_SECONDS:
        return 0
    return refresh_predictions(db, is_demo=is_demo, full=False)
