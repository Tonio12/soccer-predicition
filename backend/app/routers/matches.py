from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db import get_db
from app.models import Match
from app.schemas import CatalogOut, MatchBundleOut
from app.services.apifootball import ingest_api_football_odds
from app.services.campaigns import current_stake, get_active_campaign, list_campaigns, serialize_campaign
from app.services.catalog import assemble_bundle, list_bundles
from app.services.ingest import refresh_live_snapshot
from app.services.poisson import refresh_upcoming_predictions

router = APIRouter(prefix="/v1", tags=["matches"])


@router.get("/matches", response_model=CatalogOut)
def get_matches(
    competition: str | None = Query(default=None),
    status: str | None = Query(default=None),
    timeZone: str = Query(default="UTC"),
    db: Session = Depends(get_db),
):
    refresh_live_snapshot(db)
    ingest_api_football_odds(db)
    refresh_upcoming_predictions(db)
    list_campaigns(db, time_zone=timeZone)
    campaign = get_active_campaign(db)
    bundles = list_bundles(db, competition=competition, status=status)
    using_demo = any(item.prediction and item.prediction.isDemo for item in bundles) or not bundles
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
    return assemble_bundle(db, match)
