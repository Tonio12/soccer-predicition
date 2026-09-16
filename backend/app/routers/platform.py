from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import CampaignCreateIn, CampaignOut, PlanOut
from app.services.campaigns import (
    create_campaign,
    delete_campaign,
    list_campaigns,
    restore_campaign,
    serialize_campaign,
    stop_campaign,
)

router = APIRouter(prefix="/v1", tags=["phase7"])


@router.get("/campaigns", response_model=list[CampaignOut])
def get_campaigns(timeZone: str = Query(default="UTC"), db: Session = Depends(get_db)):
    from app.services import warmup

    # While the start-up worker settles and fills days, serve stored campaigns.
    campaigns = list_campaigns(db, time_zone=timeZone, refresh=not warmup.warming())
    return [serialize_campaign(db, campaign, timeZone) for campaign in campaigns]


@router.post("/campaigns", response_model=CampaignOut)
def post_campaign(body: CampaignCreateIn, db: Session = Depends(get_db)):
    from app.services.ingest import refresh_live_snapshot
    from app.services.poisson import refresh_upcoming_predictions

    refresh_live_snapshot(db)
    refresh_upcoming_predictions(db, force=True)
    try:
        campaign = create_campaign(db, body.targetOdds, body.days, body.timeZone)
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
