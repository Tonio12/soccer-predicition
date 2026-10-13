from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db import SessionLocal, get_db
from app.models import Match
from app.schemas import CatalogOut, MatchBundleOut
from app.config import settings
from app.services import catalog_cache, warmup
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


@router.get("/matches")
def get_matches(
    request: Request,
    competition: str | None = Query(default=None),
    status: str | None = Query(default=None),
    timeZone: str = Query(default="UTC"),
    db: Session = Depends(get_db),
):
    # Provider collection runs on the background worker; this answers from a stored
    # snapshot that the price refresher keeps current, so it returns in milliseconds.
    warmup.refresh_async(SessionLocal)
    from app.services.sportybet import book_async

    book_async()
    key = (competition, status, timeZone)
    snapshot = catalog_cache.get(key)
    if snapshot is None:
        snapshot = catalog_cache.build_now(db, key)
    elif snapshot.age_seconds() > settings.catalog_cache_seconds:
        catalog_cache.rebuild_async(SessionLocal, key)
    headers = {"ETag": snapshot.etag, "X-Generated-At": snapshot.generated_at.isoformat()}
    if request.headers.get("if-none-match") == snapshot.etag:
        return Response(status_code=304, headers=headers)
    return Response(content=snapshot.body, media_type="application/json", headers=headers)


@router.get("/board")
def get_board(
    request: Request,
    timeZone: str = Query(default="UTC"),
    db: Session = Depends(get_db),
):
    """Today's ranked best pick per match and ready-made slips, built by the scheduler."""
    from app.services import board

    body, etag, generated = board.board_snapshot(db, timeZone)
    headers = {"ETag": etag, "X-Generated-At": generated.isoformat()}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json", headers=headers)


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
