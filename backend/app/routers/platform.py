from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import BookingCodeOut, CampaignCreateIn, CampaignOut, PlanOut
from app.services.campaigns import (
    BuildRules,
    create_campaign,
    delete_campaign,
    list_campaigns,
    preview_campaign,
    restore_campaign,
    serialize_campaign,
    stop_campaign,
)

router = APIRouter(prefix="/v1", tags=["phase7"])


@router.get("/campaigns", response_model=list[CampaignOut])
def get_campaigns(timeZone: str = Query(default="UTC"), db: Session = Depends(get_db)):
    from app.db import SessionLocal
    from app.services import warmup

    # Ingest and day-picking stay on the worker so this list can answer immediately.
    warmup.refresh_async(SessionLocal)
    from app.services.sportybet import book_async

    book_async()
    campaigns = list_campaigns(db, time_zone=timeZone, refresh=False)
    return [serialize_campaign(db, campaign, timeZone) for campaign in campaigns]


@router.get("/campaigns/{campaign_id}/sportybet", response_model=BookingCodeOut)
def get_sportybet_code(
    campaign_id: str,
    dayIndex: int = Query(..., ge=1, le=14),
    refresh: bool = Query(default=True),
):
    from app.services.sportybet import load_sportybet_code

    # Booking talks to SportyBet on its own session so this handler never holds
    # the request connection across HTTP.
    out = load_sportybet_code(campaign_id, dayIndex, refresh=refresh)
    if out is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return out


def rules_from_body(body: CampaignCreateIn) -> BuildRules:
    return BuildRules(
        markets=tuple(body.allowedMarkets or ()),
        competitions=tuple(body.allowedCompetitions or ()),
        pinned_matches=tuple(body.pinnedMatchIds or ()),
        include_unvalidated=body.includeUnvalidated,
    )


@router.post("/campaigns/preview")
def post_campaign_preview(body: CampaignCreateIn, db: Session = Depends(get_db)):
    """Dry run of the builder with the user's choices. Stores nothing and spends no calls."""
    return preview_campaign(
        db, body.targetOdds, body.days, body.timeZone, rules_from_body(body)
    )


@router.post("/campaigns", response_model=CampaignOut)
def post_campaign(body: CampaignCreateIn, db: Session = Depends(get_db)):
    from app.services.ingest import refresh_live_snapshot
    from app.services.poisson import refresh_upcoming_predictions

    refresh_live_snapshot(db)
    refresh_upcoming_predictions(db, force=True)
    try:
        campaign = create_campaign(
            db, body.targetOdds, body.days, body.timeZone, rules_from_body(body)
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return serialize_campaign(db, campaign, body.timeZone)


@router.post("/campaigns/{campaign_id}/stop", response_model=CampaignOut)
def post_stop_campaign(campaign_id: str, timeZone: str = Query(default="UTC"), db: Session = Depends(get_db)):
    campaign = stop_campaign(db, campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return serialize_campaign(db, campaign, timeZone)


@router.post("/campaigns/{campaign_id}/restore", response_model=CampaignOut)
def post_restore_campaign(
    campaign_id: str, timeZone: str = Query(default="UTC"), db: Session = Depends(get_db)
):
    try:
        campaign = restore_campaign(db, campaign_id, timeZone)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Campaign not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return serialize_campaign(db, campaign, timeZone)


@router.delete("/campaigns/{campaign_id}")
def remove_campaign(campaign_id: str, db: Session = Depends(get_db)):
    try:
        if not delete_campaign(db, campaign_id):
            raise HTTPException(status_code=404, detail="Campaign not found")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True}


@router.get("/plans", response_model=list[PlanOut])
def get_plans():
    return [
        PlanOut(
            id="daily",
            name="Daily",
            summary="Pre-match home/draw/away catalog.",
            includes=["Today’s catalog", "Bookmaker prices", "Saved matches"],
        ),
        PlanOut(
            id="pro",
            name="Pro",
            summary="Campaigns that fill a daily combination from that day’s bookmaker prices.",
            includes=["Everything in Daily", "Create a campaign with a target and run length", "Corners and shots when stats exist"],
        ),
    ]
