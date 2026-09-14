from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Match, MatchStat, MarketSelection, OddsSnapshot, Team
from app.services.odds import boycott_reason, consensus_odds, log_boycott
from app.services.poisson import _pmf

CORNERS_LINE = 9.5
SHOTS_LINE = 22.5


def _avg(db: Session, team_id: str, before, field: str) -> float | None:
    rows = (
        db.query(MatchStat)
        .join(Match, Match.id == MatchStat.match_id)
        .filter(MatchStat.team_id == team_id, Match.kickoff_utc < before, Match.status == "finished")
        .all()
    )
    values = [getattr(row, field) for row in rows if getattr(row, field) is not None]
    if len(values) < 3:
        return None
    return sum(values) / len(values)


def poisson_over(lam: float, line: float) -> float:
    limit = int(line)
    under_eq = sum(_pmf(k, lam) for k in range(limit + 1))
    return max(0.05, min(0.95, 1 - under_eq))


def _upsert_odds(db: Session, match_id: str, market: str, selection: str, books: dict[str, float]) -> None:
    now = datetime.now(timezone.utc)
    db.query(OddsSnapshot).filter(
        OddsSnapshot.match_id == match_id,
        OddsSnapshot.market == market,
        OddsSnapshot.selection == selection,
    ).delete()
    for book, odds in books.items():
        db.add(
            OddsSnapshot(
                match_id=match_id,
                market=market,
                book=book,
                selection=selection,
                odds=odds,
                captured_at=now,
            )
        )
    db.flush()


def seed_1x2_odds(db: Session) -> None:
    from app.models import Prediction

    now = datetime.now(timezone.utc)
    for prediction in db.query(Prediction).all():
        existing = (
            db.query(OddsSnapshot)
            .filter(OddsSnapshot.match_id == prediction.match_id, OddsSnapshot.market == "1x2")
            .count()
        )
        if existing:
            continue
        match = db.get(Match, prediction.match_id)
        if match and match.provider == "football-data":
            continue
        p = {"home": prediction.home, "draw": prediction.draw, "away": prediction.away}[prediction.predicted_outcome]
        fair = 1.0 / p
        fishy = prediction.match_id == "lei-uni"
        sharp = fair * (1.55 if fishy else 0.98)
        retail = fair * (1.7 if fishy else 0.94)
        _upsert_odds(
            db,
            prediction.match_id,
            "1x2",
            prediction.predicted_outcome,
            {"sharp": round(sharp, 2), "retail_a": round(retail, 2), "retail_b": round(retail * 1.02, 2)},
        )
        now = now
    db.commit()


def refresh_extra_markets(db: Session, is_demo: bool) -> int:
    db.query(MarketSelection).delete()
    count = 0
    matches = db.query(Match).filter(Match.status.in_(["scheduled", "live", "postponed"])).all()
    for match in matches:
        home = db.get(Team, match.home_team_id)
        away = db.get(Team, match.away_team_id)
        corners_h = _avg(db, match.home_team_id, match.kickoff_utc, "corners")
        corners_a = _avg(db, match.away_team_id, match.kickoff_utc, "corners")
        shots_h = _avg(db, match.home_team_id, match.kickoff_utc, "shots")
        shots_a = _avg(db, match.away_team_id, match.kickoff_utc, "shots")
        candidates = []
        if corners_h is not None and corners_a is not None:
            p = poisson_over(corners_h + corners_a, CORNERS_LINE)
            candidates.append(("corners_over", CORNERS_LINE, "over", p, corners_h + corners_a, "corners"))
        if shots_h is not None and shots_a is not None:
            p = poisson_over(shots_h + shots_a, SHOTS_LINE)
            candidates.append(("shots_over", SHOTS_LINE, "over", p, shots_h + shots_a, "shots"))
        for market, line, side, probability, lam, stat in candidates:
            fair = 1.0 / probability
            live = (
                db.query(OddsSnapshot)
                .filter(
                    OddsSnapshot.match_id == match.id,
                    OddsSnapshot.market == market,
                    OddsSnapshot.selection == side,
                )
                .count()
            )
            if not live:
                books = {"sharp": round(fair * 0.97, 2), "retail_a": round(fair * 0.93, 2)}
                _upsert_odds(db, match.id, market, side, books)
            odds, by_book = consensus_odds(db, match.id, market, side)
            reason = boycott_reason(probability, odds, by_book)
            if reason:
                log_boycott(db, match.id, market, probability, fair, odds, reason)
                continue
            db.add(
                MarketSelection(
                    id=f"{match.id}-{market}",
                    match_id=match.id,
                    market=market,
                    line=line,
                    side=side,
                    probability=round(probability, 6),
                    fair_odds=round(fair, 3),
                    consensus_odds=odds,
                    published=True,
                    is_demo=is_demo,
                    generated_at=datetime.now(timezone.utc),
                    model_version=settings.model_version,
                    factors=[
                        {
                            "label": f"{stat.title()} rate",
                            "explanation": (
                                f"Combined {stat} expectation {lam:.1f} from "
                                f"{home.name if home else 'home'} and {away.name if away else 'away'} "
                                f"finished-match samples."
                            ),
                            "source": "Match statistics in Postgres",
                        }
                    ],
                )
            )
            count += 1
    db.commit()
    return count
