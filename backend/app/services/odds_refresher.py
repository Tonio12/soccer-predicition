"""Scheduled bookmaker price refresh.

Why this exists: prices used to be fetched only while a page happened to be open, and only
for fixtures that had never been priced, so a fixture's price froze at its first capture
and the whole book went stale between visits. This module re-reads prices on a timer for
fixtures that kick off soon, tiered by how close they are, and records every cycle.

Every call goes through `cached_client`, so it is logged in `api_call_log`, and the loop
stops for the day once the shared daily request budget is used.
"""

from __future__ import annotations

import logging
import time
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    ApiCallLog,
    Match,
    OddsRefreshRun,
    OddsSnapshot,
    ProviderFixture,
)
from app.services.apifootball import (
    PREFERRED_BOOKS,
    _headers,
    _mark_rate_limited,
    _parse_book_bets,
    _store_book_odds,
    api_football_available,
)
from app.services import provider_budget
from app.services.evidence import now_utc, utc
from app.services.http_cache import cached_client

logger = logging.getLogger("odds_refresher")

# (hours to kickoff up to, minutes between refreshes of that fixture)
TIERS = ((6, 15), (24, 60), (72, 360))


def refresh_interval_minutes(hours_to_kickoff: float) -> int | None:
    """How often a fixture this far from kickoff should be re-priced; None beyond the horizon."""
    if hours_to_kickoff <= 0:
        return None
    for limit, minutes in TIERS:
        if hours_to_kickoff <= limit:
            return minutes
    return None


def calls_today(db: Session, now: datetime) -> int:
    start = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        db.query(func.count(ApiCallLog.id)).filter(ApiCallLog.requested_at >= start).scalar() or 0
    )


def due_fixtures(db: Session, now: datetime) -> list[tuple[Match, str]]:
    """Upcoming fixtures whose newest price is older than their tier allows, soonest first."""
    horizon = now + timedelta(hours=settings.odds_horizon_hours)
    rows = (
        db.query(Match, ProviderFixture.fixture_id)
        .join(ProviderFixture, ProviderFixture.match_id == Match.id)
        .filter(
            ProviderFixture.provider == "api-football",
            Match.status == "scheduled",
            Match.kickoff_utc > now,
            Match.kickoff_utc <= horizon,
        )
        .order_by(Match.kickoff_utc)
        .all()
    )
    if not rows:
        return []
    newest = dict(
        db.query(OddsSnapshot.match_id, func.max(OddsSnapshot.captured_at))
        .filter(OddsSnapshot.match_id.in_([match.id for match, _ in rows]))
        .group_by(OddsSnapshot.match_id)
        .all()
    )
    due = []
    for match, fixture_id in rows:
        hours = (utc(match.kickoff_utc) - now).total_seconds() / 3600
        interval = refresh_interval_minutes(hours)
        if interval is None:
            continue
        last = newest.get(match.id)
        if last is None or (now - utc(last)) >= timedelta(minutes=interval):
            due.append((match, str(fixture_id)))
    return due


def _client(db: Session):
    return cached_client(
        db, base_url=settings.api_football_base, headers=_headers(), timeout=20
    )


def run_cycle(db: Session, now: datetime | None = None) -> OddsRefreshRun:
    """Refresh every due fixture once. Never raises for a single fixture's failure."""
    now = now or now_utc()
    run = OddsRefreshRun(started_at=now, fixtures_due=0, fixtures_refreshed=0, calls=0)
    db.add(run)
    db.flush()
    before = calls_today(db, now)
    try:
        if not settings.api_football_key:
            run.stopped = "no_api_key"
            return run
        if not api_football_available():
            run.stopped = "rate_limited"
            return run
        due = due_fixtures(db, now)
        run.fixtures_due = len(due)
        refreshed: list[str] = []
        errors: list[str] = []
        last_call = None
        with _client(db) as client:
            for match, fixture_id in due[: settings.odds_max_fixtures_per_cycle]:
                if settings.statistics_daily_budget - calls_today(db, now) <= len(
                    PREFERRED_BOOKS
                ) or provider_budget.day_spent(len(PREFERRED_BOOKS)):
                    run.stopped = "daily_budget"
                    break
                try:
                    stored = 0
                    for book_name, book_id in PREFERRED_BOOKS:
                        provider_budget.pace(last_call)
                        response = client.get(
                            "/odds", params={"fixture": fixture_id, "bookmaker": book_id}
                        )
                        last_call = time.monotonic()
                        code = getattr(response, "status_code", 200)
                        if code == 429:
                            _mark_rate_limited(provider_budget.backoff_seconds())
                            run.stopped = "rate_limited"
                            break
                        if code != 200:
                            errors.append(f"{fixture_id}: HTTP {code}")
                            continue
                        body = response.json() or {}
                        if provider_budget.quota_error(body):
                            # The provider reports an exhausted quota inside a 200.
                            _mark_rate_limited(provider_budget.backoff_seconds())
                            run.stopped = "rate_limited"
                            break
                        payload = body.get("response") or []
                        if not payload:
                            continue
                        raw_update = payload[0].get("update")
                        source_update = (
                            datetime.fromisoformat(raw_update.replace("Z", "+00:00"))
                            if raw_update
                            else None
                        )
                        if str((payload[0].get("fixture") or {}).get("id")) != fixture_id:
                            continue
                        stored += _store_book_odds(
                            db, match.id, book_name, _parse_book_bets(payload[0]),
                            source_update, fixture_id,
                        )
                    db.commit()
                    if stored:
                        refreshed.append(match.id)
                    if run.stopped == "rate_limited":
                        break
                except Exception as exc:  # one bad fixture must not end the cycle
                    db.rollback()
                    errors.append(f"{fixture_id}: {type(exc).__name__}: {exc}")
                    logger.warning("odds refresh failed for %s: %s", fixture_id, exc)
        run.fixtures_refreshed = len(refreshed)
        if errors:
            run.error = "; ".join(errors[:5])[:500]
        if refreshed:
            # Probabilities must be current for the prices we just read; bounded to these fixtures.
            from app.services.poisson import refresh_predictions

            try:
                refresh_predictions(db, False, match_ids=refreshed)
            except Exception as exc:
                db.rollback()
                run.error = f"forecast refresh: {type(exc).__name__}: {exc}"[:500]
        return run
    finally:
        run.calls = max(0, calls_today(db, now) - before)
        run.finished_at = now_utc()
        db.commit()


def odds_health(db: Session, now: datetime | None = None) -> dict:
    """Freshness of stored prices and the state of the scheduler, for /health."""
    now = now or now_utc()
    newest = db.query(func.max(OddsSnapshot.captured_at)).scalar()
    upcoming = (
        db.query(func.count(Match.id))
        .filter(
            Match.status == "scheduled",
            Match.kickoff_utc > now,
            Match.kickoff_utc <= now + timedelta(hours=24),
        )
        .scalar()
        or 0
    )
    age = None if newest is None else int((now - utc(newest)).total_seconds() // 60)
    last_ok = (
        db.query(func.max(OddsRefreshRun.finished_at))
        .filter(OddsRefreshRun.error.is_(None))
        .scalar()
    )
    last = db.query(OddsRefreshRun).order_by(OddsRefreshRun.id.desc()).first()
    used = calls_today(db, now)
    stale = upcoming > 0 and (age is None or age > settings.odds_stale_minutes)
    return {
        "status": "stale" if stale else "ok",
        "newestPriceAt": None if newest is None else utc(newest).isoformat(),
        "newestPriceAgeMinutes": age,
        "lastSuccessfulRefreshAt": None if last_ok is None else utc(last_ok).isoformat(),
        "lastRefreshStopped": last.stopped if last else None,
        "lastError": last.error if last else None,
        "callsToday": used,
        "budgetLeft": max(0, settings.statistics_daily_budget - used),
        "upcomingNext24h": upcoming,
        "schedulerRunning": _thread is not None and _thread.is_alive(),
    }


def regenerate_stale_forecasts(db: Session, now: datetime | None = None) -> int:
    """Recompute forecasts older than `forecast_regen_minutes` for fixtures in the horizon.

    Bounded per cycle: forecasts cost about a third of a second each, so a cycle never
    recomputes more than `forecast_regen_per_cycle`, oldest first. Never runs in a request.
    """
    from app.models import Forecast
    from app.services.poisson import refresh_predictions

    now = now or now_utc()
    rows = (
        db.query(Match.id)
        .filter(
            Match.status == "scheduled",
            Match.kickoff_utc > now,
            Match.kickoff_utc <= now + timedelta(hours=settings.odds_horizon_hours),
        )
        .all()
    )
    ids = [row[0] for row in rows]
    if not ids:
        return 0
    newest = dict(
        db.query(Forecast.match_id, func.max(Forecast.generated_at))
        .filter(Forecast.match_id.in_(ids))
        .group_by(Forecast.match_id)
        .all()
    )
    cutoff = now - timedelta(minutes=settings.forecast_regen_minutes)
    stale = sorted(
        (mid for mid in ids if newest.get(mid) is None or utc(newest[mid]) < cutoff),
        key=lambda mid: utc(newest[mid]) if newest.get(mid) else datetime.min.replace(tzinfo=timezone.utc),
    )[: settings.forecast_regen_per_cycle]
    if not stale:
        return 0
    refresh_predictions(db, False, match_ids=stale)
    db.commit()
    return len(stale)


def _refresh_read_models(session_factory, db: Session) -> None:
    """Keep the precomputed match list and preview candidates current after prices change."""
    from app.services import campaigns, catalog_cache

    try:
        from app.services import board

        regenerate_stale_forecasts(db)
        campaigns.clear_candidate_cache()
        board.clear_cache()
        board.warm(db)
        board.rebuild_boards(db)
        if catalog_cache.get((None, None, "UTC")) is None:
            catalog_cache.build_now(db, (None, None, "UTC"))  # first cycle after start-up
        catalog_cache.rebuild_known(session_factory)
    except Exception:  # noqa: BLE001 - a stale snapshot is better than a dead loop
        logger.exception("could not refresh read models")


def safe_cycle(session_factory) -> str | None:
    """One cycle that can never raise: returns an error message or None."""
    db = session_factory()
    try:
        run = run_cycle(db)
        _refresh_read_models(session_factory, db)
        health = odds_health(db)
        if health["status"] == "stale":
            logger.warning(
                "Bookmaker prices are stale: newest is %s minutes old with matches in the next 24h",
                health["newestPriceAgeMinutes"],
            )
        logger.info(
            "odds cycle: due=%s refreshed=%s calls=%s stopped=%s error=%s",
            run.fixtures_due, run.fixtures_refreshed, run.calls, run.stopped, run.error,
        )
        return run.error if run.stopped is None else run.stopped
    except Exception as exc:  # noqa: BLE001 - the loop must survive anything
        logger.exception("odds cycle crashed")
        try:
            db.rollback()
            db.add(
                OddsRefreshRun(
                    started_at=now_utc(), finished_at=now_utc(),
                    error=f"{type(exc).__name__}: {exc}"[:500],
                )
            )
            db.commit()
        except Exception:  # noqa: BLE001
            logger.exception("could not record the failed odds cycle")
        return f"{type(exc).__name__}: {exc}"
    finally:
        db.close()


_stop = threading.Event()
_thread: threading.Thread | None = None


def _loop(session_factory) -> None:
    delay = 20.0  # first pass shortly after start-up
    failures = 0
    while not _stop.wait(delay):
        error = safe_cycle(session_factory)
        failures = failures + 1 if error and error not in ("daily_budget", "no_api_key") else 0
        base = settings.odds_refresh_minutes * 60
        # Back off on repeated failures (up to one hour); wait out the day when the budget is gone.
        delay = min(3600.0, base * (2 ** min(failures, 3))) if failures else float(base)


def start(session_factory) -> None:
    """Start the scheduler with the API; safe to call twice."""
    global _thread
    if not settings.odds_refresh_enabled or (_thread and _thread.is_alive()):
        return
    _stop.clear()
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    _thread = threading.Thread(
        target=_loop, args=(session_factory,), name="odds-refresher", daemon=True
    )
    _thread.start()
