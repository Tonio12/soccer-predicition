from app.services.apifootball import ingest_api_football_odds
from app.services.campaigns import fill_campaign
from app.services.markets import refresh_extra_markets
from app.services.poisson import refresh_predictions
from app.services.settlement import settle_campaigns


def bootstrap_phase7(db, refill_campaign=False, live_odds=False):
    from app.services.match_data import collect_match_data

    collection = collect_match_data(db)
    captured = ingest_api_football_odds(db) if live_odds else 0
    predictions = refresh_predictions(db, is_demo=False)
    settled = settle_campaigns(db)
    markets = refresh_extra_markets(db)
    fill_campaign(db)
    db.commit()
    from app.services.sportybet import book_campaign_slips_isolated

    book_campaign_slips_isolated()
    return {
        "dataCollection": collection,
        "liveOdds": captured,
        "predictions": predictions,
        "settled": settled,
        "markets": markets,
        "boycotted": 0,
        "restored": 0,
    }
