"""Provider refresh on a background worker.

Collecting fixtures, statistics and prices takes tens of seconds, so it never
runs inside a request. Start-up schedules the first pass and handlers schedule
later ones, while responses are assembled from what the database already holds.
One cycle runs at a time so two threads never ingest the same fixture twice.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from sqlalchemy.orm import Session

SessionFactory = Callable[[], Session]

_state_lock = threading.Lock()
_cycle_lock = threading.Lock()
_phase = "idle"
_detail: str | None = None


def _set(phase: str, detail: str | None = None) -> None:
    global _phase, _detail
    with _state_lock:
        _phase = phase
        _detail = detail


def phase() -> str:
    with _state_lock:
        return _phase


def status() -> dict[str, str | None]:
    with _state_lock:
        return {"phase": _phase, "detail": _detail}


def warming() -> bool:
    """True until the first pass has finished collecting provider data."""
    return phase() in ("pending", "running")


def bootstrap(db: Session) -> None:
    from app.modeling.training import train_missing
    from app.services.evidence import (
        backfill_result_availability,
        observe_existing_results,
    )
    from app.services.ingest import ingest_history_seasons, refresh_live_snapshot
    from app.services.phase7 import bootstrap_phase7

    ingest_history_seasons(db)
    refresh_live_snapshot(db)
    # Date the archive from the fixtures themselves before anything reads it, so
    # chronological training can see the seasons we backfilled.
    observe_existing_results(db)
    _set("running", f"archive corrections: {backfill_result_availability(db)}")
    db.commit()
    bootstrap_phase7(db, refill_campaign=True)
    _set("running", "training competition models")
    if any(state.startswith("promoted") for state in train_missing(db).values()):
        from app.services.poisson import refresh_predictions

        # Forecasts written before promotion still hold baseline probabilities.
        refresh_predictions(db)


def refresh(db: Session) -> None:
    """The provider work the catalog used to do inline. Each step self-limits."""
    from app.services.apifootball import ingest_api_football_odds
    from app.services.ingest import refresh_live_snapshot
    from app.services.markets import refresh_extra_markets
    from app.services.poisson import refresh_upcoming_predictions

    refresh_live_snapshot(db)
    from app.services.availability import collect_availability

    try:
        collect_availability(db)
    except Exception:  # noqa: BLE001 - optional data must not stop the refresh
        db.rollback()
    refresh_upcoming_predictions(db)
    ingest_api_football_odds(db)
    refresh_extra_markets(db)
    from app.services.campaigns import fill_campaign
    from app.services.evidence import observe_existing_results

    observe_existing_results(db)
    from app.services.settlement import settle_campaigns

    settle_campaigns(db)
    fill_campaign(db)
    db.commit()
    from app.services.sportybet import book_campaign_slips_isolated

    book_campaign_slips_isolated()


def _run(session_factory: SessionFactory, step: Callable[[Session], None], initial: bool) -> None:
    if not _cycle_lock.acquire(blocking=False):
        if initial:
            _set("running")
        return
    try:
        if initial:
            _set("running")
        db = session_factory()
        try:
            step(db)
        finally:
            db.close()
    except Exception as exc:  # a provider outage must not leave the API cold
        _set("failed", f"{type(exc).__name__}: {exc}")
    else:
        _set("ready")
    finally:
        _cycle_lock.release()


def _spawn(session_factory: SessionFactory, step: Callable[[Session], None], initial: bool) -> None:
    thread = threading.Thread(
        target=_run,
        args=(session_factory, step, initial),
        name="provider-refresh",
        daemon=True,
    )
    thread.start()


def start(session_factory: SessionFactory) -> None:
    """Schedule the first, heavier pass during application start-up."""
    _set("pending")
    _spawn(session_factory, bootstrap, True)


def refresh_async(session_factory: SessionFactory) -> None:
    """Schedule a refresh unless one is already in flight."""
    if _cycle_lock.locked():
        return
    _spawn(session_factory, refresh, False)
