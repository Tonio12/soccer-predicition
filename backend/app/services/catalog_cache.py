"""Precomputed catalog payloads.

Building the match list takes seconds (hundreds of bundles, thousands of queries), so
requests read a stored, serialised snapshot instead. Snapshots are rebuilt by the odds
refresher after each cycle and in the background when a request finds one older than
`catalog_cache_seconds`; a request only waits when no snapshot exists yet.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.config import settings

logger = logging.getLogger("catalog_cache")

MAX_KEYS = 8
# Detail-only prediction fields: about 70% of the list payload and unused by list screens.
# The match detail endpoint still returns them in full.
LIST_TRIMMED = ("factors", "featureCoverage", "rawProbabilities", "marketProbabilities")


@dataclass(frozen=True)
class Snapshot:
    body: bytes
    etag: str
    generated_at: datetime

    def age_seconds(self, now: datetime | None = None) -> float:
        return ((now or datetime.now(timezone.utc)) - self.generated_at).total_seconds()


_lock = threading.Lock()
_snapshots: dict[tuple, Snapshot] = {}
_building: set[tuple] = set()


def build_catalog(db: Session, competition, status, time_zone: str):
    """The catalog response exactly as the endpoint assembles it, with list-only trimming."""
    from app.schemas import CatalogOut
    from app.services.campaigns import (
        current_stake,
        get_active_campaign,
        list_campaigns,
        serialize_campaign,
    )
    from app.services.catalog import list_bundles
    from app.services.weekend_board import weekend_board

    list_campaigns(db, time_zone=time_zone, refresh=False)
    campaign = get_active_campaign(db)
    bundles = list_bundles(db, competition=competition, status=status)
    using_demo = (
        any(item.prediction and item.prediction.isDemo for item in bundles) or not bundles
    )
    source = "bootstrap" if using_demo else "api"
    if any(item.match.id.startswith("fd-") for item in bundles):
        source = "football-data"
        using_demo = False
    for bundle in bundles:
        if bundle.prediction is not None:
            bundle.prediction.factors = []
            bundle.prediction.featureCoverage = None
            bundle.prediction.rawProbabilities = None
            bundle.prediction.marketProbabilities = None
    return CatalogOut(
        source=source,
        usingDemo=using_demo,
        generatedAt=datetime.now(timezone.utc),
        bundles=bundles,
        stakeDouble=current_stake(db, campaign, time_zone),
        campaign=serialize_campaign(db, campaign, time_zone) if campaign else None,
        weekendBoard=weekend_board(db, time_zone),
    )


def _store(key: tuple, payload) -> Snapshot:
    body = payload.model_dump_json().encode()
    snapshot = Snapshot(
        body=body,
        etag='"' + hashlib.sha1(body).hexdigest()[:20] + '"',
        generated_at=payload.generatedAt or datetime.now(timezone.utc),
    )
    with _lock:
        _snapshots[key] = snapshot
        while len(_snapshots) > MAX_KEYS:
            oldest = min(_snapshots, key=lambda k: _snapshots[k].generated_at)
            del _snapshots[oldest]
    return snapshot


def get(key: tuple) -> Snapshot | None:
    with _lock:
        return _snapshots.get(key)


def build_now(db: Session, key: tuple) -> Snapshot:
    competition, status, time_zone = key
    return _store(key, build_catalog(db, competition, status, time_zone))


def rebuild_async(session_factory, key: tuple) -> None:
    """Rebuild in the background; one build per key at a time."""
    with _lock:
        if key in _building:
            return
        _building.add(key)

    def run() -> None:
        db = session_factory()
        try:
            build_now(db, key)
        except Exception:  # noqa: BLE001 - keep serving the previous snapshot
            logger.exception("catalog rebuild failed")
        finally:
            db.close()
            with _lock:
                _building.discard(key)

    threading.Thread(target=run, name="catalog-rebuild", daemon=True).start()


def rebuild_known(session_factory) -> int:
    """Rebuild every snapshot we hold (called after a price refresh). Returns how many."""
    with _lock:
        keys = list(_snapshots)
    done = 0
    for key in keys:
        db = session_factory()
        try:
            build_now(db, key)
            done += 1
        except Exception:  # noqa: BLE001
            logger.exception("catalog rebuild failed")
        finally:
            db.close()
    return done


def clear() -> None:
    with _lock:
        _snapshots.clear()
        _building.clear()
