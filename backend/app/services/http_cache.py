"""Database-backed response cache and call log for provider HTTP requests.

`cached_client(db, **kwargs)` is a drop-in for `httpx.Client(**kwargs)`. A GET is
answered from `api_cache` while the stored response is fresh; otherwise it goes out,
is counted in `api_call_log`, and a cacheable result is stored. Final data (finished
fixtures, final statistics, windows that ended in the past) is never fetched again.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

import httpx
from sqlalchemy.orm import Session

from app.models import ApiCacheEntry, ApiCallLog
from app.services import provider_budget
from app.services.evidence import now_utc, utc

FINISHED = {"FT", "AET", "PEN", "CANC", "AWD", "WO", "PST", "ABD"}
EMPTY_TTL = timedelta(hours=6)
NOT_FOUND_TTL = timedelta(hours=1)
DEFAULT_TTL = timedelta(hours=3)
INJURY_TTL = timedelta(hours=6)
LINEUP_PENDING_TTL = timedelta(minutes=10)
TTLS = (
    ("/fixtures/headtohead", timedelta(days=7)),
    ("/odds", timedelta(minutes=10)),
    ("/fixtures", timedelta(hours=3)),
)


def _path(url: str) -> str:
    url = str(url)
    if "://" in url:
        url = "/" + url.split("://", 1)[1].split("/", 1)[-1]
    return url.split("?", 1)[0]


def cache_key(url: str, params: dict | None) -> str:
    items = sorted((str(k), str(v)) for k, v in (params or {}).items())
    return hashlib.sha256(json.dumps([_path(url), items]).encode()).hexdigest()


def _rows(body):
    return body.get("response") if isinstance(body, dict) else None


def ttl_for(url: str, params: dict | None, body, at: datetime) -> timedelta | None:
    """How long a successful response stays fresh. None means forever."""
    path = _path(url)
    params = params or {}
    rows = _rows(body)
    if path.endswith("/fixtures/lineups"):
        # Published about an hour before kickoff: poll an empty answer soon, keep a real one.
        return LINEUP_PENDING_TTL if isinstance(rows, list) and not rows else None
    if isinstance(rows, list) and not rows:
        return EMPTY_TTL
    if path.endswith("/injuries"):
        return INJURY_TTL
    if path.endswith("/fixtures/statistics"):
        return None
    if path.endswith("/fixtures"):
        end = params.get("to")
        if end:
            try:
                if datetime.fromisoformat(str(end)).date() < (at - timedelta(days=1)).date():
                    return None
            except ValueError:
                pass
        if isinstance(rows, list) and all(
            ((r.get("fixture") or {}).get("status") or {}).get("short") in FINISHED
            for r in rows
            if isinstance(r, dict)
        ):
            return None
    for suffix, ttl in TTLS:
        if path.endswith(suffix):
            return ttl
    return DEFAULT_TTL


def _is_provider_error(body) -> bool:
    return isinstance(body, dict) and bool(body.get("errors"))


class CachedClient:
    def __init__(self, client: httpx.Client, db: Session, provider: str = "api-football"):
        self._client = client
        self._db = db
        self._provider = provider

    def __enter__(self):
        self._client.__enter__()
        return self

    def __exit__(self, *exc):
        return self._client.__exit__(*exc)

    def __getattr__(self, name):
        return getattr(self._client, name)

    def get(self, url, *, params=None, **kwargs):
        at = now_utc()
        key = cache_key(url, params)
        with Session(bind=self._db.get_bind()) as store:
            entry = store.get(ApiCacheEntry, key)
            if entry and (entry.expires_at is None or utc(entry.expires_at) > at):
                return httpx.Response(
                    entry.status, json=entry.body, request=httpx.Request("GET", str(url))
                )
            if not provider_budget.is_essential(_path(url), params) and not provider_budget.background_allowed():
                # Odds come first: the day's remaining requests are reserved for them.
                return httpx.Response(
                    429,
                    json={"errors": {"budget": "reserved for odds"}, "response": []},
                    request=httpx.Request("GET", str(url)),
                )
            response = self._client.get(url, params=params, **kwargs)
            code = getattr(response, "status_code", 200)
            provider_budget.observe(getattr(response, "headers", {}) or {})
            store.add(
                ApiCallLog(
                    provider=self._provider,
                    endpoint=_path(url),
                    status=code,
                    requested_at=at,
                )
            )
            body = None
            if code == 200:
                try:
                    body = response.json()
                except ValueError:
                    body = None
            if code == 200 and provider_budget.day_limit_reached(body):
                provider_budget.mark_day_spent()
            if code == 200 and body is not None and not _is_provider_error(body):
                ttl = ttl_for(url, params, body, at)
                status = 200
            elif code == 404:
                ttl, status, body = NOT_FOUND_TTL, 404, {"response": []}
            else:
                store.commit()
                return response
            expires = None if ttl is None else at + ttl
            if entry:
                entry.status, entry.body, entry.fetched_at, entry.expires_at = (
                    status, body, at, expires,
                )
            else:
                store.add(
                    ApiCacheEntry(
                        key=key, endpoint=_path(url), params=dict(params or {}), status=status,
                        body=body, fetched_at=at, expires_at=expires,
                    )
                )
            store.commit()
        return response


def cached_client(db: Session, **kwargs) -> CachedClient:
    return CachedClient(httpx.Client(**kwargs), db)
