from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.services.ingest import ingest_football_data
from app.services.phase7 import bootstrap_phase7
from app.services.poisson import refresh_upcoming_predictions
from app.services.seed import seed_if_empty

router = APIRouter(prefix="/v1/admin", tags=["admin"])


@router.post("/seed")
def seed(db: Session = Depends(get_db)):
    created = seed_if_empty(db)
    return {"seeded": created}


@router.post("/ingest")
def ingest(db: Session = Depends(get_db)):
    imported = ingest_football_data(db)
    phase = bootstrap_phase7(db, refill_campaign=imported > 0, live_odds=True)
    return {"imported": imported, **phase}


@router.post("/predict")
def predict(db: Session = Depends(get_db)):
    count = refresh_upcoming_predictions(db, force=True)
    return {"predictions": count, "dataCollection": db.info.get("match_data_collection")}


@router.post("/phase7")
def phase7(db: Session = Depends(get_db)):
    return bootstrap_phase7(db, refill_campaign=True, live_odds=True)
