"""Extra-market projections use the same forecast and eligibility policy as campaigns."""

from app.models import MarketSelection, Match
from app.services.poisson import latest_forecast
from app.services.quotes import latest_batches, screen_selection
from app.services.market_specs import parse_market
from app.services.evidence import now_utc


def model_status_factor(forecast) -> dict:
    """Every published market says whether its probability was validated."""
    evidence = forecast.evidence or {}
    basis = evidence.get("basis", "model_only")
    if basis == "market":
        explanation = (
            "Bookmaker implied: the bookmaker's price with its margin removed. "
            "We make no claim to beat it."
        )
    elif basis == "market+model":
        explanation = (
            "Bookmaker price adjusted by our model, which improved on the price "
            "over matches it had not seen."
        )
    elif evidence.get("validated"):
        explanation = "Tested on past results: it beat a simple baseline on matches it had not seen."
    else:
        explanation = (
            "Early estimate: not enough past results to trust yet. "
            "This is a rough guide, not a track record."
        )
    return {"label": "Model status", "explanation": explanation}


def seed_1x2_odds(db):
    # Demo odds belong in explicit fixtures, never a production data fallback.
    return 0


def refresh_extra_markets(db, is_demo=False):
    db.query(MarketSelection).update({"published": False})
    count = 0
    for match in db.query(Match).filter(
        Match.status == "scheduled", Match.kickoff_utc > now_utc()
    ):
        batches = latest_batches(db, match.id)
        for (book, market), quotes in batches.items():
            spec = parse_market(market)
            if not spec or spec.line is None:
                continue
            forecast = latest_forecast(db, match.id, market)
            if not forecast:
                continue
            for selection, quote in quotes.items():
                if screen_selection(match, forecast, selection, quote, batches):
                    continue
                key = f"{match.id}-{market}-{selection}"
                row = db.get(MarketSelection, key)
                if row and row.published and row.consensus_odds >= quote.odds:
                    continue
                if not row:
                    row = MarketSelection(id=key, match_id=match.id)
                    db.add(row)
                p = forecast.calibrated[selection]
                for field, value in dict(
                    market=market,
                    line=spec.line,
                    side=selection,
                    probability=p,
                    fair_odds=1 / p,
                    consensus_odds=quote.odds,
                    published=True,
                    is_demo=False,
                    generated_at=forecast.generated_at,
                    model_version=forecast.model_version,
                    factors=[
                        {
                            "label": "Quote",
                            "explanation": f"{book} · verified regulation-time market",
                        },
                        model_status_factor(forecast),
                    ],
                ).items():
                    setattr(row, field, value)
                db.flush()
                count += 1
    db.commit()
    return count
