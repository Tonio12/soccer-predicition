from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.db import Base, SessionLocal, engine
from app.models import Match, Prediction
from app.routers import admin, matches, platform
from app.schemas import HealthOut
from app.services.ingest import ingest_history_seasons, refresh_live_snapshot
from app.services.phase7 import bootstrap_phase7
from app.services.seed import seed_if_empty

import app.models  # noqa: F401  ensure metadata is loaded


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        for statement in (
            "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS start_date VARCHAR",
            "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS time_zone VARCHAR",
            "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS target_odds FLOAT",
            "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS day_count INTEGER",
        ):
            connection.execute(text(statement))
    db = SessionLocal()
    try:
        seed_if_empty(db)
        ingest_history_seasons(db)
        refresh_live_snapshot(db)
        bootstrap_phase7(db, refill_campaign=True)
    finally:
        db.close()
    yield


app = FastAPI(title="Soccer Predictions API", version="0.1.0", lifespan=lifespan)
origins = [item.strip() for item in settings.cors_origins.split(",") if item.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(matches.router)
app.include_router(admin.router)
app.include_router(platform.router)


@app.get("/health", response_model=HealthOut)
def health():
    db: Session = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        return HealthOut(
            ok=True,
            database=True,
            matchCount=db.query(Match).count(),
            predictionCount=db.query(Prediction).count(),
            modelVersion=settings.model_version,
        )
    except Exception:
        return HealthOut(
            ok=False,
            database=False,
            matchCount=0,
            predictionCount=0,
            modelVersion=settings.model_version,
        )
    finally:
        db.close()
