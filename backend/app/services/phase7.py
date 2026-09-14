from sqlalchemy.orm import Session

from app.services.apifootball import ingest_api_football_odds
from app.services.campaigns import fill_campaign
from app.services.markets import refresh_extra_markets, seed_1x2_odds
from app.services.odds import apply_1x2_boycott, ensure_lei_uni_withheld, restore_missing_odds_predictions
from app.services.poisson import refresh_predictions


def bootstrap_phase7(
    db: Session,
    refill_campaign: bool = False,
    live_odds: bool = False,
) -> dict[str, int]:
    captured = ingest_api_football_odds(db) if live_odds else 0
    if live_odds:
        refresh_predictions(db, is_demo=False)
    restored = restore_missing_odds_predictions(db)
    seed_1x2_odds(db)
    boycotted = apply_1x2_boycott(db)
    boycotted += ensure_lei_uni_withheld(db)
    markets = refresh_extra_markets(db, is_demo=captured == 0)
    fill_campaign(db, replace=refill_campaign)
    return {"boycotted": boycotted, "markets": markets, "liveOdds": captured, "restored": restored}
