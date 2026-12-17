"""Compatibility helpers; screening never deletes a forecast."""

from statistics import pstdev

from app.models import BoycottLog, Match
from app.services.evidence import now_utc
from app.services.poisson import latest_forecast
from app.services.quotes import latest_batches, screen_selection


def implied(odds):
    return 1 / odds


def consensus_odds(db, match_id, market, selection):
    batches = latest_batches(db, match_id)
    books = {
        book: quotes[selection].odds
        for (book, m), quotes in batches.items()
        if m == market and selection in quotes
    }
    return (sum(books.values()) / len(books) if books else None), books


def boycott_reason(model_p, market_odds, by_book):
    if not market_odds:
        return "no_liquid_odds"
    if model_p <= 0 or market_odds > 1.25 / model_p:
        return "odds_too_long"
    if len(by_book) > 1 and pstdev([1 / o for o in by_book.values()]) > 0.12:
        return "book_disagreement"
    return None


def log_boycott(db, match_id, market, model_p, fair_odds, market_odds, reason):
    db.add(
        BoycottLog(
            match_id=match_id,
            market=market,
            model_p=model_p,
            fair_odds=fair_odds,
            market_odds=market_odds,
            reason=reason,
            created_at=now_utc(),
        )
    )


def apply_1x2_boycott(db):
    count = 0
    for match in db.query(Match).filter(Match.status == "scheduled"):
        forecast = latest_forecast(db, match.id, "1x2")
        if not forecast:
            continue
        selection = max(forecast.calibrated, key=forecast.calibrated.get)
        batches = latest_batches(db, match.id)
        for (_, market), quotes in batches.items():
            if market != "1x2":
                continue
            reason = screen_selection(
                match, forecast, selection, quotes[selection], batches
            )
            if reason:
                p = forecast.calibrated[selection]
                log_boycott(
                    db, match.id, market, p, 1 / p, quotes[selection].odds, reason
                )
                count += 1
    db.commit()
    return count


def restore_missing_odds_predictions(db):
    return 0


def ensure_lei_uni_withheld(db):
    return 0
