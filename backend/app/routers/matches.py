from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db import SessionLocal, get_db
from app.models import Match
from app.schemas import CatalogOut, MatchBundleOut
from app.services import warmup
from app.services.campaigns import (
    current_stake,
    get_active_campaign,
    list_campaigns,
    serialize_campaign,
)
from app.services.catalog import assemble_bundle, list_bundles
from app.services.poisson import refresh_upcoming_predictions
from app.services.weekend_board import weekend_board

router = APIRouter(prefix="/v1", tags=["matches"])


@router.get("/matches", response_model=CatalogOut)
def get_matches(
    competition: str | None = Query(default=None),
    status: str | None = Query(default=None),
    timeZone: str = Query(default="UTC"),
    db: Session = Depends(get_db),
):
    # Provider collection runs on the background worker so this answers from
    # stored fixtures and prices instead of waiting on the upstream feeds.
    warmup.refresh_async(SessionLocal)
    from app.services.sportybet import book_async

    book_async()
    list_campaigns(db, time_zone=timeZone, refresh=False)
    campaign = get_active_campaign(db)
    bundles = list_bundles(db, competition=competition, status=status)
    using_demo = (
        any(item.prediction and item.prediction.isDemo for item in bundles)
        or not bundles
    )
    source = "bootstrap" if using_demo else "api"
    if any(item.match.id.startswith("fd-") for item in bundles):
        source = "football-data"
        using_demo = False
    return CatalogOut(
        source=source,
        usingDemo=using_demo,
        bundles=bundles,
        stakeDouble=current_stake(db, campaign, timeZone),
        campaign=serialize_campaign(db, campaign, timeZone) if campaign else None,
        weekendBoard=weekend_board(db, timeZone),
    )


@router.get("/matches/{match_id}", response_model=MatchBundleOut)
def get_match(match_id: str, db: Session = Depends(get_db)):
    match = (
        db.query(Match)
        .options(
            joinedload(Match.home_team),
            joinedload(Match.away_team),
            joinedload(Match.competition),
            joinedload(Match.prediction),
            selectinload(Match.odds),
        )
        .filter(Match.id == match_id)
        .one_or_none()
    )
    if not match:
        raise HTTPException(status_code=404, detail="Match not found")
    if match.status == "scheduled":
        refresh_upcoming_predictions(db, match_ids=[match.id])
        db.expire(match)
    return assemble_bundle(db, match)


@router.get("/matches/{match_id}/analysis")
def match_analysis(match_id: str, db: Session = Depends(get_db)):
    from app.services.poisson import rich_context, latest_forecast
    from app.services.quotes import latest_batches, screen_selection
    from app.services.campaigns import MIN_P
    from app.services.evidence import now_utc
    from app.services.market_specs import market_label

    match = db.get(Match, match_id)
    if not match:
        raise HTTPException(status_code=404, detail="Match not found")
    at = now_utc()
    context = rich_context(db, match, at)
    batches = latest_batches(db, match_id, at)
    options = []
    for (book, market), quotes in batches.items():
        forecast = latest_forecast(db, match_id, market, at)
        for selection, quote in quotes.items():
            probability = forecast.calibrated.get(selection) if forecast else None
            reason = screen_selection(match, forecast, selection, quote, batches, at, require_value=False) if forecast else "missing_forecast"
            if not reason and probability < MIN_P:
                reason = "below_probability_threshold"
            options.append({"market": market, "selection": selection, "label": market_label(market, selection),
                            "book": book, "odds": quote.odds, "probability": probability,
                            "eligible": reason is None, "excludedReason": reason,
                            "quoteCollectedAt": quote.captured_at.isoformat(),
                            "modelVersion": forecast.model_version if forecast else None})
    return {"matchId": match_id, "coverage": context["coverage"], "features": context["features"],
            "dataCutoff": context["cutoff"], "minimumProbability": MIN_P,
            "options": sorted(options, key=lambda o: (o["eligible"], o["probability"] or 0), reverse=True)}
