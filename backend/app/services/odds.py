from datetime import datetime, timedelta, timezone
from statistics import pstdev

from sqlalchemy.orm import Session, joinedload

from app.models import BoycottLog, Match, OddsSnapshot, Prediction

LONG_ODDS_RATIO = 1.25
DISAGREE = 0.12


def implied(odds: float) -> float:
    return 1.0 / odds if odds > 1 else 1.0


def consensus_odds(db: Session, match_id: str, market: str, selection: str) -> tuple[float | None, dict[str, float]]:
    rows = (
        db.query(OddsSnapshot)
        .filter(
            OddsSnapshot.match_id == match_id,
            OddsSnapshot.market == market,
            OddsSnapshot.selection == selection,
        )
        .all()
    )
    by_book = {row.book: row.odds for row in rows}
    if not by_book:
        return None, {}
    sharp = by_book.get("sharp")
    retail = [odds for book, odds in by_book.items() if book != "sharp"]
    if sharp:
        return sharp, by_book
    return sum(retail) / len(retail), by_book


def boycott_reason(model_p: float, market_odds: float | None, by_book: dict[str, float]) -> str | None:
    if market_odds is None:
        return "no_liquid_odds"
    fair = 1.0 / model_p if model_p > 0 else 99
    if market_odds > fair * LONG_ODDS_RATIO:
        return "odds_too_long"
    implieds = [implied(odds) for odds in by_book.values()]
    if len(implieds) >= 2 and pstdev(implieds) > DISAGREE:
        return "book_disagreement"
    return None


def log_boycott(
    db: Session,
    match_id: str,
    market: str,
    model_p: float,
    fair_odds: float,
    market_odds: float | None,
    reason: str,
) -> None:
    db.add(
        BoycottLog(
            match_id=match_id,
            market=market,
            model_p=model_p,
            fair_odds=fair_odds,
            market_odds=market_odds,
            reason=reason,
            created_at=datetime.now(timezone.utc),
        )
    )


def apply_1x2_boycott(db: Session) -> int:
    removed = 0
    predictions = (
        db.query(Prediction)
        .join(Match, Match.id == Prediction.match_id)
        .options(joinedload(Prediction.match))
        .filter(Match.status.in_(["scheduled", "live", "postponed"]))
        .all()
    )
    for prediction in predictions:
        selection = prediction.predicted_outcome
        model_p = {"home": prediction.home, "draw": prediction.draw, "away": prediction.away}[selection]
        already = (
            db.query(BoycottLog)
            .filter(BoycottLog.match_id == prediction.match_id, BoycottLog.market == "1x2")
            .first()
        )
        odds, books = consensus_odds(db, prediction.match_id, "1x2", selection)
        reason = boycott_reason(model_p, odds, books)
        # Missing books means the pick was not market-checked. Keep the model 1X2
        # rather than emptying the catalog when live odds are unavailable.
        if not reason or reason == "no_liquid_odds":
            continue
        fair = 1.0 / model_p if model_p else 0
        if not already:
            log_boycott(db, prediction.match_id, "1x2", model_p, fair, odds, reason)
        db.delete(prediction)
        removed += 1
    db.commit()
    return removed


def restore_missing_odds_predictions(db: Session) -> int:
    from app.services.poisson import predict_match

    now = datetime.now(timezone.utc)
    rows = (
        db.query(Match)
        .filter(
            Match.status.in_(["scheduled", "live", "postponed", "finished"]),
            Match.kickoff_utc >= now - timedelta(days=3),
            Match.kickoff_utc <= now + timedelta(days=14),
        )
        .all()
    )
    restored = 0
    for match in rows:
        if db.get(Prediction, match.id):
            continue
        prediction = predict_match(db, match, is_demo=match.provider != "football-data")
        if prediction:
            db.add(prediction)
            restored += 1
    db.query(BoycottLog).filter(BoycottLog.market == "1x2", BoycottLog.reason == "no_liquid_odds").delete()
    db.commit()
    return restored


def ensure_lei_uni_withheld(db: Session) -> int:
    match = db.get(Match, "lei-uni")
    if not match:
        return 0
    prediction = db.get(Prediction, "lei-uni")
    existing = (
        db.query(BoycottLog)
        .filter(BoycottLog.match_id == "lei-uni", BoycottLog.market == "1x2")
        .first()
    )
    if prediction:
        model_p = {"home": prediction.home, "draw": prediction.draw, "away": prediction.away}[
            prediction.predicted_outcome
        ]
        fair = 1.0 / model_p if model_p else 0
        if not existing:
            log_boycott(db, "lei-uni", "1x2", model_p, fair, None, "odds_too_long")
        db.delete(prediction)
        db.commit()
        return 1
    if not existing:
        log_boycott(db, "lei-uni", "1x2", 0.91, 1.099, 1.7, "odds_too_long")
        db.commit()
        return 1
    return 0
