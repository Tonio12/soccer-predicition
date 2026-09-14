from datetime import datetime, timedelta, timezone
import re
import time

import httpx
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models import Match, OddsSnapshot

PREFERRED_BOOKS = (("Bet365", 8), ("1xBet", 11))
MAX_FIXTURE_ODDS = 40
MAX_DAYS = 4
_REFRESH_SECONDS = 25 * 60
_last_refresh = 0.0
_open_markets_tried = False


def _norm_tokens(name: str) -> set[str]:
    cleaned = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    stop = {"fc", "afc", "cf", "sc", "club", "the", "de", "and"}
    return {token for token in cleaned.split() if token not in stop and len(token) > 1}


def names_match(left: str, right: str) -> bool:
    a, b = _norm_tokens(left), _norm_tokens(right)
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if shorter <= longer:
        return True
    if len(a & b) / len(a | b) >= 0.5:
        return True
    for left_token in a:
        for right_token in b:
            if min(len(left_token), len(right_token)) >= 4 and (
                left_token in right_token or right_token in left_token
            ):
                return True
    return False


def _selection(value: str) -> str | None:
    key = value.strip().lower()
    if key in {"home", "1"}:
        return "home"
    if key in {"draw", "x"}:
        return "draw"
    if key in {"away", "2"}:
        return "away"
    return None


def _parse_odd(raw: object) -> float | None:
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return value if value > 1 else None


def _headers() -> dict[str, str]:
    return {"x-apisports-key": settings.api_football_key}


def _match_index(db: Session) -> list[Match]:
    now = datetime.now(timezone.utc)
    return (
        db.query(Match)
        .options(joinedload(Match.home_team), joinedload(Match.away_team))
        .filter(Match.provider == "football-data")
        .filter(Match.status.in_(["scheduled", "live", "postponed"]))
        .filter(Match.kickoff_utc <= now + timedelta(days=MAX_DAYS))
        .all()
    )


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _find_match(matches: list[Match], home: str, away: str, kickoff: datetime | None) -> Match | None:
    candidates = []
    for match in matches:
        if not match.home_team or not match.away_team:
            continue
        if not names_match(match.home_team.name, home) or not names_match(match.away_team.name, away):
            continue
        if kickoff:
            delta = abs((_aware(match.kickoff_utc) - _aware(kickoff)).total_seconds())
            if delta > 12 * 3600:
                continue
        candidates.append(match)
    if not candidates:
        return None
    if kickoff:
        candidates.sort(key=lambda item: abs((_aware(item.kickoff_utc) - _aware(kickoff)).total_seconds()))
    return candidates[0]


def _parse_ou(value: dict) -> tuple[str, float, float] | None:
    raw = str(value.get("value") or "")
    odd = _parse_odd(value.get("odd"))
    if not odd:
        return None
    match = re.search(r"(over|under)\s*(\d+(?:\.\d+)?)", raw.lower())
    if not match:
        return None
    return match.group(1), float(match.group(2)), odd


def _parse_book_bets(item: dict) -> list[tuple[str, str, float]]:
    rows: list[tuple[str, str, float]] = []
    for bookmaker in item.get("bookmakers") or []:
        for bet in bookmaker.get("bets") or []:
            name = (bet.get("name") or "").lower()
            bid = bet.get("id")
            values = bet.get("values") or []
            if bid == 1 or "match winner" in name or name in {"winner", "1x2"}:
                for value in values:
                    selection = _selection(str(value.get("value") or ""))
                    odd = _parse_odd(value.get("odd"))
                    if selection and odd:
                        rows.append(("1x2", selection, odd))
                continue
            if bid == 8 or "both teams score" in name or "both teams to score" in name:
                for value in values:
                    key = str(value.get("value") or "").strip().lower()
                    odd = _parse_odd(value.get("odd"))
                    if odd and key in {"yes", "no"}:
                        rows.append(("btts", key, odd))
                continue
            if "corner" in name:
                for value in values:
                    parsed = _parse_ou(value)
                    if parsed and parsed[1] in {8.5, 9.5, 10.5}:
                        side, line, odd = parsed
                        rows.append((f"corners_ou_{line:g}", side, odd))
                continue
            if "card" in name or "shot" in name or "handicap" in name or "double chance" in name:
                continue
            if bid == 5 or "over/under" in name or "goals over" in name:
                for value in values:
                    parsed = _parse_ou(value)
                    if parsed and parsed[1] in {1.5, 2.5, 3.5}:
                        side, line, odd = parsed
                        rows.append((f"goals_ou_{line}", side, odd))
    return rows


def _store_book_odds(db: Session, match_id: str, book: str, rows: list[tuple[str, str, float]]) -> int:
    if not rows:
        return 0
    now = datetime.now(timezone.utc)
    db.query(OddsSnapshot).filter(OddsSnapshot.match_id == match_id, OddsSnapshot.book == book).delete()
    written = 0
    seen: set[tuple[str, str]] = set()
    for market, selection, odds in rows:
        key = (market, selection)
        if key in seen:
            continue
        seen.add(key)
        db.add(
            OddsSnapshot(
                match_id=match_id,
                market=market,
                book=book,
                selection=selection,
                odds=odds,
                captured_at=now,
            )
        )
        written += 1
    return written


def ingest_api_football_odds(db: Session, force: bool = False) -> int:
    global _last_refresh, _open_markets_tried
    if not settings.api_football_key:
        return 0
    extra_missing = (
        db.query(OddsSnapshot.id)
        .filter(OddsSnapshot.book.in_(["Bet365", "1xBet"]))
        .filter(OddsSnapshot.market != "1x2")
        .first()
        is None
    )
    now = time.monotonic()
    if extra_missing and not _open_markets_tried:
        force = True
    if not force and now - _last_refresh < _REFRESH_SECONDS:
        return 0
    matches = _match_index(db)
    if not matches:
        _last_refresh = now
        return 0

    written = 0
    fetched = 0
    rate_limited = False
    priced_ids = {
        row[0]
        for row in db.query(OddsSnapshot.match_id)
        .filter(OddsSnapshot.book.in_(["Bet365", "1xBet"]))
        .distinct()
        .all()
    }
    dates = [
        (datetime.now(timezone.utc) + timedelta(days=offset)).date().isoformat()
        for offset in range(0, MAX_DAYS)
    ]
    found: list[tuple[datetime, Match, int]] = []
    seen: set[str] = set()
    try:
        with httpx.Client(timeout=20.0, headers=_headers()) as client:
            for day in dates:
                fixtures = client.get(f"{settings.api_football_base}/fixtures", params={"date": day})
                if fixtures.status_code == 429:
                    rate_limited = True
                    break
                if fixtures.status_code != 200:
                    continue
                for row in fixtures.json().get("response") or []:
                    fixture = row.get("fixture") or {}
                    fixture_id = fixture.get("id")
                    teams = row.get("teams") or {}
                    home = (teams.get("home") or {}).get("name") or ""
                    away = (teams.get("away") or {}).get("name") or ""
                    kickoff = None
                    raw_date = fixture.get("date")
                    if raw_date:
                        kickoff = datetime.fromisoformat(str(raw_date).replace("Z", "+00:00"))
                    if not fixture_id or not home or not away:
                        continue
                    match = _find_match(matches, home, away, kickoff)
                    if not match or match.id in seen:
                        continue
                    seen.add(match.id)
                    found.append((kickoff or _aware(match.kickoff_utc), match, int(fixture_id)))
            found.sort(key=lambda item: (item[1].id in priced_ids, _aware(item[0])))
            for _kickoff, match, fixture_id in found:
                if fetched >= MAX_FIXTURE_ODDS * 3:
                    break
                if match.id in priced_ids:
                    continue
                stored = False
                for book_name, book_id in PREFERRED_BOOKS:
                    params = {"fixture": fixture_id, "bookmaker": book_id}
                    response = client.get(f"{settings.api_football_base}/odds", params=params)
                    fetched += 1
                    if response.status_code == 429:
                        rate_limited = True
                        break
                    payload = response.json().get("response") or [] if response.status_code == 200 else []
                    if not payload:
                        response = client.get(
                            f"{settings.api_football_base}/odds",
                            params={**params, "bet": 1},
                        )
                        fetched += 1
                        payload = response.json().get("response") or [] if response.status_code == 200 else []
                    if not payload:
                        continue
                    parsed = _parse_book_bets(payload[0])
                    stored_count = _store_book_odds(db, match.id, book_name, parsed)
                    if stored_count:
                        written += stored_count
                        priced_ids.add(match.id)
                        stored = True
                        break
                if rate_limited:
                    break
                if not stored:
                    priced_ids.add(match.id)
    except Exception:
        if written:
            db.commit()
        _last_refresh = now
        _open_markets_tried = True
        return written

    if written:
        db.commit()
    _last_refresh = now if not rate_limited else max(0.0, now - _REFRESH_SECONDS + 60)
    _open_markets_tried = True
    return written
