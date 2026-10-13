"""Managed team-statistics backfill and re-validation.

Runs inside the API like the odds refresher, so it survives restarts and needs no separate
process. Each pass takes one bounded batch from the existing statistics queue (top-flight
leagues, newest first). Matches whose statistics we already hold are never bought again, and
every call goes through the cache and call log. The odds refresher has priority: this loop
stops early enough in the day to leave `odds_reserve_calls` for it.

As coverage grows it re-runs the pooled fit for corners and shots. Promotion still goes
through the existing gate, so a market only graduates from early estimate to tested when its
held-out interval clears the baseline.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    ApiCallLog,
    IngestionAttempt,
    Match,
    StatisticsJob,
    StatObservation,
)
from app.services.evidence import now_utc, utc
from app.services.odds_refresher import calls_today
from app.services.statistics_worker import TOP_FLIGHT, enqueue_backfill, run_batch

logger = logging.getLogger("stats_scheduler")

RETRAIN_FAMILIES = ("corners", "shots")
_state: dict = {"lastRunAt": None, "lastResult": None, "lastError": None, "lastTraining": None}


def stats_budget_left(db: Session, now: datetime | None = None) -> int:
    """Requests this loop may still use today, leaving the odds reserve untouched."""
    now = now or now_utc()
    return max(
        0,
        settings.statistics_daily_budget - settings.odds_reserve_calls - calls_today(db, now),
    )


def coverage(db: Session) -> dict:
    """Finished top-flight matches that hold statistics, and what is still queued."""
    finished = (
        db.query(func.count(Match.id))
        .filter(Match.status == "finished", Match.competition_id.in_(TOP_FLIGHT))
        .scalar()
        or 0
    )
    held = (
        db.query(func.count(func.distinct(StatObservation.match_id)))
        .join(Match, Match.id == StatObservation.match_id)
        .filter(Match.competition_id.in_(TOP_FLIGHT))
        .scalar()
        or 0
    )
    queued = (
        db.query(func.count(StatisticsJob.match_id))
        .join(Match, Match.id == StatisticsJob.match_id)
        .filter(
            Match.competition_id.in_(TOP_FLIGHT),
            StatisticsJob.state != "collected",
            StatisticsJob.priority < 100,
        )
        .scalar()
        or 0
    )
    return {"finishedMatches": finished, "withStatistics": held, "queueLeft": queued}


def stats_health(db: Session, now: datetime | None = None) -> dict:
    """Backfill progress for /health, with an ETA from today's real call budget."""
    now = now or now_utc()
    progress = coverage(db)
    left = stats_budget_left(db, now)
    daily_capacity = max(1, settings.statistics_daily_budget - settings.odds_reserve_calls)
    calls_per_match = 1.3  # one statistics call plus a shared fixtures lookup
    days = progress["queueLeft"] * calls_per_match / daily_capacity
    return {
        **progress,
        "callsToday": calls_today(db, now),
        "budgetLeftForStatistics": left,
        "estimatedDaysToFinish": round(days, 1) if progress["queueLeft"] else 0,
        "lastRunAt": _state["lastRunAt"],
        "lastResult": _state["lastResult"],
        "lastError": _state["lastError"],
        "lastTraining": _state["lastTraining"],
        "schedulerRunning": _thread is not None and _thread.is_alive(),
    }


def run_pass(db: Session, now: datetime | None = None) -> dict:
    """One bounded batch. Returns what happened; never raises for provider trouble."""
    now = now or now_utc()
    allowed = stats_budget_left(db, now)
    if allowed < 20:
        return {"stopped": "daily_budget", "written": 0}
    if not settings.api_football_key:
        return {"stopped": "no_api_key", "written": 0}
    enqueue_backfill(db, TOP_FLIGHT)
    return run_batch(db, max_requests=min(settings.statistics_batch_requests, allowed))


def _coverage_count(db: Session, family: str) -> int:
    key = {"corners": "corners", "shots": "shots_on_target"}.get(family, family)
    return (
        db.query(func.count(func.distinct(StatObservation.match_id)))
        .filter(StatObservation.values[key].isnot(None))
        .scalar()
        or 0
    )


def maybe_retrain(db: Session, now: datetime | None = None) -> dict:
    """Re-fit corners and shots when enough new matches arrived; promotion uses the gate."""
    from app.modeling.training import promote, train_pooled

    now = now or now_utc()
    out: dict = {}
    for family in RETRAIN_FAMILIES:
        key = f"retrain:{family}"
        marker = db.get(IngestionAttempt, key)
        held = _coverage_count(db, family)
        last_seen = int(marker.outcome.split(":")[-1]) if marker and ":" in marker.outcome else 0
        recent = marker and utc(marker.attempted_at) > now - timedelta(hours=settings.retrain_min_hours)
        if recent or held - last_seen < settings.retrain_min_new_matches:
            out[family] = "waiting for more matches"
            continue
        try:
            artifacts = train_pooled(db, family)
            validated: set[str] = set()
            for artifact in artifacts:
                promote(db, artifact.id)
                validated.update(artifact.metrics.get("validated_markets", []))
            out[family] = f"fitted; markets that passed the gate: {sorted(validated) or 'none yet'}"
        except (ValueError, OverflowError) as exc:
            db.rollback()
            out[family] = f"not enough data to fit: {exc}"
        if marker is None:
            marker = IngestionAttempt(key=key)
            db.add(marker)
        marker.attempted_at = now
        marker.outcome = f"{held}"
        db.commit()
    return out


def safe_pass(session_factory) -> dict:
    """A pass that can never raise; records the outcome for /health."""
    db = session_factory()
    try:
        result = run_pass(db)
        _state["lastRunAt"] = now_utc().isoformat()
        _state["lastResult"] = {
            key: result.get(key) for key in ("written", "requests", "attempted", "stopped", "reason")
        }
        _state["lastError"] = None
        logger.info("stats pass: %s", _state["lastResult"])
        if result.get("written"):
            try:
                _state["lastTraining"] = maybe_retrain(db)
            except Exception:  # noqa: BLE001 - training trouble must not stop collection
                db.rollback()
                logger.exception("stats retraining failed")
        return result
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _state["lastError"] = f"{type(exc).__name__}: {exc}"[:300]
        logger.exception("stats pass crashed")
        return {"error": _state["lastError"]}
    finally:
        db.close()


_stop = threading.Event()
_thread: threading.Thread | None = None


def _loop(session_factory) -> None:
    delay = 45.0
    failures = 0
    while not _stop.wait(delay):
        result = safe_pass(session_factory)
        failed = "error" in result or result.get("reason") in (
            "provider_status_unavailable", "provider_quota_unavailable",
        )
        failures = failures + 1 if failed else 0
        idle = result.get("stopped") or not result.get("attempted") and not result.get("written")
        if failures:
            delay = min(3600.0, 120.0 * (2 ** min(failures, 4)))
        elif idle:
            delay = settings.statistics_idle_minutes * 60.0
        else:
            delay = settings.statistics_pause_seconds


def start(session_factory) -> None:
    """Start with the API; safe to call twice."""
    global _thread
    if not settings.statistics_scheduler_enabled or (_thread and _thread.is_alive()):
        return
    if not settings.statistics_worker_competitions:
        settings.statistics_worker_competitions = ",".join(TOP_FLIGHT)
    _stop.clear()
    if not logger.handlers:
        import logging as _logging

        handler = _logging.StreamHandler()
        handler.setFormatter(_logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(_logging.INFO)
        logger.propagate = False
    _thread = threading.Thread(target=_loop, args=(session_factory,), name="stats-scheduler", daemon=True)
    _thread.start()
