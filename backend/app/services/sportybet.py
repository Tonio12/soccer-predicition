"""SportyBet share codes for published campaign selections.

Uses SportyBet’s public booking/share feature so a day of legs can load as a
slip. Codes are never invented: if any leg cannot be matched, the day stays
unavailable. Prices on SportyBet can differ from the campaign book.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime, timezone
from hashlib import sha256

import httpx
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models import (
    Campaign,
    CampaignBooking,
    CampaignLeg,
    CampaignLegEvidence,
    IngestionAttempt,
    Match,
    ProviderFixture,
)
from app.schemas import BookingCodeOut
from app.services.apifootball import names_match
from app.services.evidence import now_utc, utc
from app.services.market_specs import parse_market
from app.services.match_data import recent_attempt, record_attempt

READY_NOTE = (
    "SportyBet booking code for these selections. SportyBet prices can differ "
    "from the campaign book. This is not a stake we take and not a guarantee."
)
PENDING_NOTE = "SportyBet code is being prepared from these selections."
UNAVAILABLE_NOTE = (
    "SportyBet could not match every selection. We do not invent a partial code."
)
ERROR_NOTE = (
    "SportyBet did not return a booking code. Prices there can differ from the "
    "campaign book. This is not a stake we take and not a guarantee."
)
_MAX_EVENT_PAGES = 10
_book_lock = threading.Lock()
_inflight: set[tuple[str | None, int | None]] = set()
logger = logging.getLogger(__name__)
_COUNTRY_ZONES = {
    "africa/lagos": "ng",
    "africa/porto-novo": "ng",
    "africa/accra": "gh",
    "africa/kampala": "ug",
    "africa/dar_es_salaam": "tz",
    "africa/lusaka": "zm",
}
_RETRY_HOURS = 0.5
_ERROR_RETRY_HOURS = 2 / 60
_TIMEOUT = 15.0
_MARKET_IDS = "1,18,10,29,16,26,36,31,66"


def country_for_zone(time_zone: str | None) -> str:
    zone = (time_zone or "").strip().lower()
    if zone in _COUNTRY_ZONES:
        return _COUNTRY_ZONES[zone]
    return settings.sportybet_country or "ng"


def slip_fingerprint(legs: list[tuple[str, str, str]]) -> str:
    payload = json.dumps(sorted(legs), separators=(",", ":"))
    return sha256(payload.encode()).hexdigest()


def classify_market(item: dict) -> tuple[str, float | None]:
    name = str(item.get("name") or item.get("desc") or item.get("description") or "").lower()
    specifier = str(item.get("specifier") or "")
    market_id = str(item.get("id") or item.get("marketId") or "")
    line = _line_from_text(f"{specifier} {name}")
    if market_id == "1" or (
        "1x2" in name or "match result" in name or name in {"winner", "full time result"}
    ):
        if "corner" in name or "over" in name:
            return "", line
        return "1x2", None
    if market_id == "29" or "both teams" in name or "gg/ng" in name or name in {
        "gg",
        "btts",
        "both teams to score",
        "gg/ng",
    }:
        return "btts", None
    if "most corner" in name or "corner match" in name or "team with most corner" in name:
        return "corners_most", None
    if "corner" in name:
        return "corners", line
    if market_id in {"18", "225"} or "over/under" in name or "over under" in name:
        return "goals", line
    return "", line


def outcome_selection(kind: str, outcome: dict) -> str | None:
    desc = str(
        outcome.get("desc")
        or outcome.get("description")
        or outcome.get("name")
        or ""
    ).strip().lower()
    oid = str(outcome.get("id") or outcome.get("outcomeId") or "")
    if kind in {"1x2", "corners_most"}:
        if oid == "1" or desc in {"home", "1", "home team", "1 home"}:
            return "home"
        if oid == "2" or desc in {"draw", "x", "tie"}:
            return "draw"
        if oid == "3" or desc in {"away", "2", "away team", "2 away"}:
            return "away"
        return None
    if kind == "btts":
        if oid in {"74", "yes"} or desc in {"yes", "gg", "both teams to score"}:
            return "yes"
        if oid in {"76", "no"} or desc in {"no", "ng", "no goal"}:
            return "no"
        if "yes" in desc:
            return "yes"
        if "no" in desc:
            return "no"
        return None
    if kind in {"goals", "corners"}:
        if oid == "12" or desc.startswith("over"):
            return "over"
        if oid == "13" or desc.startswith("under"):
            return "under"
    return None


def find_outcome(markets: list[dict], market: str, selection: str) -> dict | None:
    spec = parse_market(market)
    if not spec:
        return None
    if spec.scope == "most":
        if spec.family != "corners":
            return None
        wanted = "corners_most"
    else:
        wanted = spec.family if spec.family in {"1x2", "btts"} else spec.family
        if wanted not in {"1x2", "btts", "goals", "corners"}:
            return None
    matches = []
    for item in markets:
        kind, line = classify_market(item)
        if kind != wanted:
            continue
        if spec.line is not None and (line is None or abs(line - spec.line) > 0.01):
            continue
        if spec.line is None and wanted in {"goals", "corners"} and line is not None:
            continue
        for outcome in _outcomes(item):
            if outcome_selection(kind, outcome) != selection:
                continue
            matches.append((item, outcome))
    if len(matches) != 1:
        return None
    item, outcome = matches[0]
    odds = outcome.get("odds") or outcome.get("odd")
    return {
        "eventId": None,
        "marketId": str(item.get("id") or item.get("marketId") or ""),
        "specifier": str(item.get("specifier") or ""),
        "outcomeId": str(outcome.get("id") or outcome.get("outcomeId") or ""),
        "odds": str(odds) if odds is not None else "",
    }


def booking_out(
    db: Session, campaign: Campaign, day_index: int, legs: list[CampaignLeg]
) -> BookingCodeOut | None:
    if not settings.sportybet_enabled or not legs:
        return None
    country = country_for_zone(campaign.time_zone)
    row = (
        db.query(CampaignBooking)
        .filter_by(campaign_id=campaign.id, day_index=day_index)
        .first()
    )
    if row and row.status == "ready" and row.code:
        return BookingCodeOut(
            book="SportyBet",
            country=row.country,
            code=row.code,
            shareUrl=row.share_url,
            status="ready",
            note=READY_NOTE,
        )
    if row and row.status == "unavailable":
        return BookingCodeOut(
            book="SportyBet",
            country=row.country or country,
            status="unavailable",
            note=row.reason or UNAVAILABLE_NOTE,
        )
    return BookingCodeOut(
        book="SportyBet",
        country=country,
        status="pending",
        note=PENDING_NOTE,
    )


def book_campaign_slips(
    db: Session,
    campaign_id: str | None = None,
    force: bool = False,
    day_index: int | None = None,
) -> int:
    if not settings.sportybet_enabled:
        return 0
    jobs = _pending_jobs(db, campaign_id, force=force, day_index=day_index)
    db.commit()
    written = 0
    for job in jobs:
        if _book_job(db, job):
            written += 1
            db.commit()
    return written


def book_campaign_slips_isolated(
    campaign_id: str | None = None,
    session_factory=None,
    force: bool = False,
    day_index: int | None = None,
) -> int:
    """Open a short-lived session so SportyBet HTTP never sits on the request connection."""
    with _book_lock:
        return _book_with_new_session(
            campaign_id, session_factory, force=force, day_index=day_index
        )


def book_async(
    campaign_id: str | None = None,
    force: bool = False,
    day_index: int | None = None,
) -> bool:
    """Start booking without waiting for warmup ingest or the caller."""
    if not settings.sportybet_enabled:
        return False
    key = (campaign_id, day_index)
    if key in _inflight:
        return True
    _inflight.add(key)

    def run() -> None:
        try:
            with _book_lock:
                _book_with_new_session(campaign_id, force=force, day_index=day_index)
        except Exception:
            logger.exception("SportyBet booking failed")
        finally:
            _inflight.discard(key)

    threading.Thread(target=run, name="sportybet-book", daemon=True).start()
    return True


def load_sportybet_code(
    campaign_id: str,
    day_index: int,
    session_factory=None,
    refresh: bool = True,
) -> BookingCodeOut | None:
    """Return the stored code, or start a background fetch if the caller asked.

    SportyBet HTTP never runs on the request session. Codes are never invented.
    """
    from app.db import SessionLocal

    factory = session_factory or SessionLocal
    db = factory()
    try:
        out, done = _read_booking(db, campaign_id, day_index)
        if done:
            return out
        country = out.country if out else country_for_zone(None)
        if refresh:
            book_async(campaign_id, force=True, day_index=day_index)
        if (campaign_id, day_index) in _inflight:
            return BookingCodeOut(
                book="SportyBet",
                country=country,
                status="pending",
                note=PENDING_NOTE,
            )
        return out
    finally:
        db.close()


def _book_with_new_session(
    campaign_id: str | None = None,
    session_factory=None,
    force: bool = False,
    day_index: int | None = None,
) -> int:
    if not settings.sportybet_enabled:
        return 0
    from app.db import SessionLocal

    db = (session_factory or SessionLocal)()
    try:
        written = book_campaign_slips(
            db, campaign_id, force=force, day_index=day_index
        )
        db.commit()
        return written
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _read_booking(
    db: Session, campaign_id: str, day_index: int
) -> tuple[BookingCodeOut | None, bool]:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        return None, True
    legs = (
        db.query(CampaignLeg)
        .filter_by(campaign_id=campaign_id, day_index=day_index)
        .all()
    )
    out = booking_out(db, campaign, day_index, legs)
    ready = bool(out and out.status == "ready" and out.code)
    return out, ready


def _pending_jobs(
    db: Session,
    campaign_id: str | None,
    force: bool = False,
    day_index: int | None = None,
) -> list[dict]:
    query = db.query(Campaign).options(
        joinedload(Campaign.legs).joinedload(CampaignLeg.match).joinedload(Match.home_team),
        joinedload(Campaign.legs).joinedload(CampaignLeg.match).joinedload(Match.away_team),
    )
    if campaign_id:
        query = query.filter(Campaign.id == campaign_id)
    else:
        query = query.filter(Campaign.status.in_(("live", "open", "stopped", "complete", "lost")))
    jobs = []
    for campaign in query.all():
        days: dict[int, list[CampaignLeg]] = {}
        for leg in campaign.legs:
            days.setdefault(leg.day_index, []).append(leg)
        country = country_for_zone(campaign.time_zone)
        for index, legs in days.items():
            if day_index is not None and index != day_index:
                continue
            job = _snapshot_day(db, campaign.id, index, country, legs, force=force)
            if job:
                jobs.append(job)
    return jobs


def _snapshot_day(
    db: Session,
    campaign_id: str,
    day_index: int,
    country: str,
    legs: list[CampaignLeg],
    force: bool = False,
) -> dict | None:
    legs = sorted(legs, key=lambda item: item.id)
    parts = []
    snapshots = []
    for leg in legs:
        evidence = db.get(CampaignLegEvidence, leg.id)
        if evidence is None or not evidence.selection or not leg.match:
            return None
        stored = (
            db.query(ProviderFixture)
            .filter_by(provider="sportybet", match_id=leg.match_id)
            .first()
        )
        parts.append((leg.match_id, leg.market, evidence.selection))
        snapshots.append(
            {
                "match_id": leg.match_id,
                "market": leg.market,
                "selection": evidence.selection,
                "home": leg.match.home_team.name if leg.match.home_team else "",
                "away": leg.match.away_team.name if leg.match.away_team else "",
                "kickoff": utc(leg.match.kickoff_utc),
                "fair_odds": leg.fair_odds,
                "stored_event_id": stored.fixture_id if stored else None,
            }
        )
    fingerprint = slip_fingerprint(parts)
    row = (
        db.query(CampaignBooking)
        .filter_by(campaign_id=campaign_id, day_index=day_index)
        .first()
    )
    key = f"sportybet-book:v2:{campaign_id}:{day_index}"
    if row and row.fingerprint == fingerprint and row.status == "ready" and row.code:
        return None
    attempt = db.get(IngestionAttempt, key)
    if not force and (
        row
        and row.fingerprint == fingerprint
        and row.status == "unavailable"
        and attempt
        and attempt.outcome == "unmapped"
        and recent_attempt(db, key, _RETRY_HOURS)
    ):
        return None
    if (
        not force
        and attempt
        and attempt.outcome not in (None, "ok")
        and recent_attempt(db, key, _ERROR_RETRY_HOURS)
    ):
        return None
    return {
        "campaign_id": campaign_id,
        "day_index": day_index,
        "fingerprint": fingerprint,
        "country": country,
        "booking_id": row.id if row else None,
        "key": key,
        "expires_at": min(item["kickoff"] for item in snapshots) if snapshots else None,
        "legs": snapshots,
    }


def _book_job(db: Session, job: dict) -> bool:
    code = None
    url = None
    event_map: dict[str, str] = {}
    outcome = "error"
    try:
        selections, event_map = _map_snapshots(job["country"], job["legs"])
        if selections is None:
            outcome = "unmapped"
        else:
            code, url = _share(job["country"], selections)
            outcome = "ok" if code else "share_failed"
    except Exception:
        outcome = "error"
        code = None
        url = None
        event_map = {}
    row = db.get(CampaignBooking, job["booking_id"]) if job["booking_id"] else None
    if outcome == "ok" and code:
        _remember_events(db, event_map)
        _store(
            db,
            row,
            job["campaign_id"],
            job["day_index"],
            job["fingerprint"],
            job["country"],
            code,
            url or _share_url(job["country"], code),
            "ready",
            None,
            job["expires_at"],
        )
        record_attempt(db, job["key"], "ok")
        return True
    note = UNAVAILABLE_NOTE if outcome == "unmapped" else ERROR_NOTE
    _store(
        db,
        row,
        job["campaign_id"],
        job["day_index"],
        job["fingerprint"],
        job["country"],
        None,
        None,
        "unavailable",
        note,
        job["expires_at"],
    )
    record_attempt(db, job["key"], outcome)
    return True


def _map_snapshots(
    country: str, legs: list[dict]
) -> tuple[list[dict] | None, dict[str, str]]:
    events = _events_for(country, legs)
    mapped = []
    event_map: dict[str, str] = {}
    for leg in legs:
        event = _match_event(events, leg)
        if event is None:
            return None, {}
        markets = event.get("markets") or []
        if not _has_market(markets, leg["market"]):
            detail = _event_detail(country, event["eventId"])
            if detail:
                markets = detail
                event["markets"] = detail
        outcome = find_outcome(markets, leg["market"], leg["selection"])
        if not outcome or not outcome["marketId"] or not outcome["outcomeId"]:
            return None, {}
        outcome["eventId"] = event["eventId"]
        if not outcome["odds"]:
            outcome["odds"] = f"{leg['fair_odds']:.2f}"
        mapped.append(outcome)
        event_map[leg["match_id"]] = event["eventId"]
    return mapped, event_map


def _has_market(markets: list[dict], market: str) -> bool:
    spec = parse_market(market)
    if not spec:
        return False
    kind = spec.family if spec.family in {"1x2", "btts", "goals", "corners"} else ""
    return any(classify_market(item)[0] == kind for item in markets)


def _match_event(events: list[dict], leg: dict) -> dict | None:
    stored = leg.get("stored_event_id")
    if stored:
        for event in events:
            if event["eventId"] == stored:
                return event
        return {"eventId": stored, "markets": []}
    hits = []
    for event in events:
        if not names_match(leg["home"], event.get("home") or "") or not names_match(
            leg["away"], event.get("away") or ""
        ):
            continue
        start = event.get("start")
        if start is not None and abs((start - leg["kickoff"]).total_seconds()) > 4 * 3600:
            continue
        hits.append(event)
    if len(hits) != 1:
        return None
    return hits[0]


def _remember_events(db: Session, event_map: dict[str, str]) -> None:
    for match_id, event_id in event_map.items():
        if db.query(ProviderFixture).filter_by(provider="sportybet", match_id=match_id).first():
            continue
        if db.query(ProviderFixture).filter_by(provider="sportybet", fixture_id=event_id).first():
            continue
        db.add(
            ProviderFixture(
                provider="sportybet",
                fixture_id=event_id,
                match_id=match_id,
                home_id="",
                away_id="",
                verified_at=now_utc(),
            )
        )
    db.flush()


def _events_for(country: str, legs: list[dict]) -> list[dict]:
    days = {item["kickoff"].date() for item in legs}
    events: list[dict] = []
    seen: set[str] = set()
    for page in range(1, _MAX_EVENT_PAGES + 1):
        payload = _upcoming_page(country, page)
        chunk = _flatten_events(payload)
        if not chunk:
            break
        for event in chunk:
            if event["eventId"] in seen:
                continue
            seen.add(event["eventId"])
            start = event.get("start")
            if start is not None and start.date() not in days:
                continue
            events.append(event)
        if len(chunk) < 100:
            break
    return events


def _upcoming_page(country: str, page: int) -> object:
    return _get(
        country,
        "/factsCenter/pcUpcomingEvents",
        {
            "sportId": "sr:sport:1",
            "productId": "3",
            "marketId": _MARKET_IDS,
            "pageNum": str(page),
            "pageSize": "100",
            "order": "startTime",
        },
    )


def _event_detail(country: str, event_id: str) -> list[dict]:
    payload = _get(
        country,
        "/factsCenter/event",
        {"eventId": event_id, "productId": "3"},
    )
    events = _flatten_events(payload)
    for event in events:
        if event["eventId"] == event_id:
            return event.get("markets") or []
    if isinstance(payload, dict):
        markets = payload.get("markets") or (payload.get("data") or {}).get("markets")
        if isinstance(markets, list):
            return [item for item in markets if isinstance(item, dict)]
    return []


def _share(country: str, selections: list[dict]) -> tuple[str | None, str | None]:
    payload = _post(
        country,
        "/orders/share",
        {
            "betType": 1,
            "selections": [
                {
                    "eventId": item["eventId"],
                    "marketId": item["marketId"],
                    "specifier": item.get("specifier") or "",
                    "outcomeId": item["outcomeId"],
                    "odds": item.get("odds") or "",
                }
                for item in selections
            ],
        },
    )
    code = _find_code(payload)
    url = _find_url(payload) if code else None
    return code, url


def _get(country: str, path: str, params: dict) -> object:
    return _request("GET", country, path, params=params)


def _post(country: str, path: str, body: dict) -> object:
    return _request("POST", country, path, json=body)


def _request(
    method: str, country: str, path: str, params: dict | None = None, json: dict | None = None
) -> object:
    url = f"https://www.sportybet.com/api/{country}{path}"
    headers = {
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Origin": "https://www.sportybet.com",
        "Referer": f"https://www.sportybet.com/{country}/",
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "clientid": "web",
        "operid": "2" if country == "ng" else "2",
        "platform": "web",
    }
    with httpx.Client(timeout=_TIMEOUT, headers=headers, follow_redirects=True) as client:
        response = client.request(method, url, params=params, json=json)
        if response.status_code != 200:
            return {}
        try:
            payload = response.json()
        except Exception:
            return {}
        if isinstance(payload, dict) and payload.get("bizCode") not in (None, 10000, "10000"):
            return {}
        return payload


def _flatten_events(node: object) -> list[dict]:
    found: list[dict] = []
    _walk_events(node, found, set())
    return found


def _walk_events(node: object, found: list[dict], seen: set[str]) -> None:
    if isinstance(node, list):
        for item in node:
            _walk_events(item, found, seen)
        return
    if not isinstance(node, dict):
        return
    event_id = str(node.get("eventId") or node.get("event_id") or "")
    if not event_id and str(node.get("id") or "").startswith("sr:match:"):
        event_id = str(node.get("id"))
    home = _team_name(node, "home")
    away = _team_name(node, "away")
    if event_id.startswith("sr:match:") and home and away and event_id not in seen:
        seen.add(event_id)
        found.append(
            {
                "eventId": event_id,
                "home": home,
                "away": away,
                "start": _start_time(node),
                "markets": [
                    item
                    for item in (node.get("markets") or node.get("mkts") or [])
                    if isinstance(item, dict)
                ],
            }
        )
    for value in node.values():
        if isinstance(value, (dict, list)):
            _walk_events(value, found, seen)


def _team_name(node: dict, side: str) -> str:
    direct = node.get(f"{side}TeamName") or node.get(f"{side}Team")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    nested = node.get(side)
    if isinstance(nested, dict):
        name = nested.get("name") or nested.get("teamName")
        if isinstance(name, str) and name.strip():
            return name.strip()
    if isinstance(nested, str) and nested.strip():
        return nested.strip()
    return ""


def _start_time(node: dict) -> datetime | None:
    raw = (
        node.get("estimateStartTime")
        or node.get("startTime")
        or node.get("kickOffTime")
        or node.get("eventTime")
    )
    if raw is None:
        return None
    try:
        value = int(raw)
        if value > 10_000_000_000:
            value = value / 1000
        return datetime.fromtimestamp(value, tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def _outcomes(item: dict) -> list[dict]:
    rows = item.get("outcomes") or item.get("outcome") or item.get("values") or []
    return [row for row in rows if isinstance(row, dict)]


def _line_from_text(text: str) -> float | None:
    match = re.search(r"total=(\d+(?:\.\d+)?)", text, re.IGNORECASE)
    if not match:
        match = re.search(r"(\d+\.5)", text)
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def _find_code(payload: object) -> str | None:
    if isinstance(payload, str):
        token = payload.strip()
        return token.upper() if _valid_code(token) else None
    if not isinstance(payload, dict):
        return None
    for key in ("shareCode", "share_code", "bookingCode", "booking_code", "code"):
        value = payload.get(key)
        if isinstance(value, str) and _valid_code(value.strip()):
            return value.strip().upper()
    for key in ("data", "result", "payload"):
        nested = _find_code(payload.get(key))
        if nested:
            return nested
    return None


def _find_url(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    for key in ("shareURL", "shareUrl", "share_url", "url"):
        value = payload.get(key)
        if isinstance(value, str) and value.startswith("http"):
            return value
    for key in ("data", "result", "payload"):
        nested = _find_url(payload.get(key))
        if nested:
            return nested
    return None


def _valid_code(value: str) -> bool:
    return 4 <= len(value) <= 16 and bool(re.fullmatch(r"[A-Za-z0-9]+", value))


def _share_url(country: str, code: str) -> str:
    return f"https://www.sportybet.com/{country}/m/share/{code}"


def _store(
    db: Session,
    row: CampaignBooking | None,
    campaign_id: str,
    day_index: int,
    fingerprint: str,
    country: str,
    code: str | None,
    share_url: str | None,
    status: str,
    reason: str | None,
    expires_at: datetime | None,
) -> None:
    now = now_utc()
    if row is None:
        row = CampaignBooking(
            campaign_id=campaign_id,
            day_index=day_index,
            fingerprint=fingerprint,
            book="SportyBet",
            country=country,
            code=code,
            share_url=share_url,
            status=status,
            reason=reason,
            created_at=now,
            updated_at=now,
            expires_at=expires_at,
        )
        db.add(row)
        db.flush()
        return
    row.fingerprint = fingerprint
    row.country = country
    row.code = code
    row.share_url = share_url
    row.status = status
    row.reason = reason
    row.updated_at = now
    row.expires_at = expires_at
    db.flush()
