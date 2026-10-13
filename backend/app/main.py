from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, engine
from app.models import Match, Prediction
from app.routers import admin, matches, platform
from app.schemas import HealthOut
from app.services import warmup
from app.services.seed import seed_if_empty

import app.models  # noqa: F401  ensure metadata is loaded
from app.services.odds_refresher import odds_health
from app.services.stats_scheduler import stats_health


@asynccontextmanager
async def lifespan(_: FastAPI):
    from app.migrations import initialize_schema

    initialize_schema(engine)
    db = SessionLocal()
    try:
        seed_if_empty(db)
    finally:
        db.close()
    # Provider ingestion continues on a worker thread so stored fixtures,
    # campaigns and prices are served within a second of start-up.
    warmup.start(SessionLocal)
    from app.services import odds_refresher

    odds_refresher.start(SessionLocal)
    from app.services import stats_scheduler

    stats_scheduler.start(SessionLocal)
    yield


app = FastAPI(title="Soccer Predictions API", version="0.1.0", lifespan=lifespan)
from fastapi.middleware.gzip import GZipMiddleware

app.add_middleware(GZipMiddleware, minimum_size=1000)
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
            warmup=warmup.phase(),
            odds=odds_health(db),
            stats=stats_health(db),
        )
    except Exception:
        return HealthOut(
            ok=False,
            database=False,
            matchCount=0,
            predictionCount=0,
            modelVersion=settings.model_version,
            warmup=warmup.phase(),
        )
    finally:
        db.close()
