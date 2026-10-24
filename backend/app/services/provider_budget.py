"""What API-Football will still allow today, learned from its own response headers.

Odds are the product; head-to-head, statistics, injuries and lineups are enrichment. The
provider's plan (a Free key allows 100 requests a day and 10 a minute) decides how much of
each there is room for, so the numbers come from the provider, not from a setting that can
drift away from the real plan.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from app.config import settings

# Paths the product cannot work without. Everything else yields to them.
ESSENTIAL_PATHS = ("/odds", "/fixtures", "/status")
BURST_BACKOFF_SECONDS = 65.0


@dataclass
class Quota:
    limit_day: int | None = None
    remaining_day: int | None = None
    limit_minute: int | None = None
    remaining_minute: int | None = None
    seen_on: date | None = None


_quota = Quota()


def reset() -> None:
    global _quota
    _quota = Quota()


def _today(now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()


def _int(headers, name: str) -> int | None:
    try:
        return int(headers.get(name))
    except (TypeError, ValueError):
        return None


def observe(headers) -> None:
    """Record the quota a real provider response reported. Missing headers change nothing."""
    values = {
        "limit_day": _int(headers, "x-ratelimit-requests-limit"),
        "remaining_day": _int(headers, "x-ratelimit-requests-remaining"),
        "limit_minute": _int(headers, "x-ratelimit-limit"),
        "remaining_minute": _int(headers, "x-ratelimit-remaining"),
    }
    seen = {k: v for k, v in values.items() if v is not None}
    if not seen:
        return
    for key, value in seen.items():
        setattr(_quota, key, value)
    _quota.seen_on = _today()


def mark_day_spent() -> None:
    """The provider said the day's requests are used up (it does so inside a 200)."""
    _quota.remaining_day = 0
    _quota.seen_on = _today()


def is_essential(path: str, params: dict | None = None) -> bool:
    """Fixture lists, results and prices are essential; per-team history sweeps are not."""
    path = path.rstrip("/")
    if path == "/fixtures" and "team" in (params or {}):
        return False
    return path in ESSENTIAL_PATHS


def background_allowed(now: datetime | None = None) -> bool:
    """Enrichment may use only what is left after the share reserved for odds."""
    if _quota.remaining_day is None or _quota.seen_on != _today(now):
        return True
    if _quota.remaining_day == 0:
        return False
    if _quota.limit_day is None:
        return True
    reserve = math.ceil(_quota.limit_day * settings.odds_reserve_share)
    return _quota.remaining_day > reserve


def day_spent(minimum: int = 1) -> bool:
    """True when today's known remaining requests cannot cover `minimum` more calls."""
    return (
        _quota.remaining_day is not None
        and _quota.seen_on == _today()
        and _quota.remaining_day < minimum
    )


def quota_error(body) -> bool:
    """The provider reports an exhausted quota (daily or per-minute) inside a 200 response."""
    errors = body.get("errors") if isinstance(body, dict) else None
    if not errors:
        return False
    text = str(errors).lower()
    return "request limit" in text or "too many" in text or "rate limit" in text


def day_limit_reached(body) -> bool:
    """Only the daily error spends the day; a per-minute one is a burst to wait out."""
    errors = body.get("errors") if isinstance(body, dict) else None
    if not errors:
        return False
    text = str(errors).lower()
    return "for the day" in text or "per day" in text or "daily" in text


def backoff_seconds(now: datetime | None = None) -> float:
    """A minute after a burst, until the quota resets (midnight UTC) once the day is spent."""
    if _quota.remaining_day == 0 and _quota.seen_on == _today(now):
        now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return (midnight - now).total_seconds() + 60
    return BURST_BACKOFF_SECONDS


def min_interval() -> float:
    """Seconds to leave between calls so the per-minute limit is never hit (0 if unknown)."""
    if not _quota.limit_minute:
        return 0.0
    return 60.0 / _quota.limit_minute * 1.15


def pace(last_call: float | None, now: float | None = None) -> float:
    """Sleep out the rest of the minimum interval since `last_call`; returns seconds slept."""
    if last_call is None:
        return 0.0
    now = time.monotonic() if now is None else now
    wait = min_interval() - (now - last_call)
    if wait <= 0:
        return 0.0
    time.sleep(wait)
    return wait
