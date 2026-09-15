import math
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models import Match, OddsSnapshot, ProviderFixture, QuoteEvidence
from app.services.evidence import utc
from app.services.market_specs import parse_market

PREFERRED_BOOKS = (("Bet365", 8), ("1xBet", 11))
MAX_FIXTURE_ODDS = 40
MAX_DAYS = 4
_REFRESH_SECONDS = 25 * 60
_last_refresh = 0.0
_open_markets_tried = False


def _norm_tokens(name: str) -> set[str]:
    plain = (
        unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    )
    cleaned = re.sub(r"[^a-z0-9 ]", " ", plain)
    stop = {"fc", "afc", "cf", "sc", "club", "the", "de", "and"}
    return {token for token in cleaned.split() if token not in stop and len(token) > 1}


def names_match(left: str, right: str) -> bool:
    # Conservative automatic mapping. Ambiguous aliases require an explicit provider map.
    aliases = {
        "EC Bahia": "Bahia",
        "Clube do Remo": "Remo",
        "Sporting Clube de Braga": "SC Braga",
        "GD Estoril Praia": "Estoril",
        "CS Marítimo": "Maritimo",
        "Real Betis Balompié": "Real Betis",
        "Leeds United FC": "Leeds",
        "Newcastle United FC": "Newcastle",
        "Rayo Vallecano de Madrid": "Rayo Vallecano",
        "RCD Espanyol de Barcelona": "Espanyol",
        "Real Racing Club de Santander": "Racing Santander",
        "Deportivo Alavés": "Alaves",
        "Club Atlético de Madrid": "Atletico Madrid",
        "FC Barcelona": "Barcelona",
        "Sevilla FC": "Sevilla",
        "Valencia CF": "Valencia",
        "Villarreal CF": "Villarreal",
        "Real Sociedad de Fútbol": "Real Sociedad",
        "RC Celta de Vigo": "Celta Vigo",
        "Girona FC": "Girona",
        "CA Osasuna": "Osasuna",
        "Getafe CF": "Getafe",
        "Elche CF": "Elche",
        "RCD Mallorca": "Mallorca",
        "UD Las Palmas": "Las Palmas",
        "CD Leganés": "Leganes",
        "Real Valladolid CF": "Valladolid",
    }
    weak = {
        "real",
        "club",
        "united",
        "city",
        "athletic",
        "sporting",
        "deportivo",
        "association",
        "sport",
        "calcio",
        "racing",
        "cd",
        "ud",
        "rcd",
        "rc",
        "ca",
        "cf",
    }
    canonical = {
        frozenset(_norm_tokens(k)): _norm_tokens(v) for k, v in aliases.items()
    }
    a, b = _norm_tokens(left), _norm_tokens(right)
    a = canonical.get(frozenset(a), a)
    b = canonical.get(frozenset(b), b)
    if a and b and a == b:
        return True
    # Provider short names: "Alaves" vs "Deportivo Alavés", "Racing Santander"
    # vs "Real Racing Club de Santander". Require a distinctive token so
    # "United"/"City" alone cannot match the wrong club.
    if not a or not b:
        return False
    smaller, larger = (a, b) if len(a) <= len(b) else (b, a)
    if not smaller <= larger:
        return False
    strong = {token for token in smaller if len(token) >= 4 and token not in weak}
    return bool(strong)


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
    return value if math.isfinite(value) and value > 1 else None


def _headers() -> dict[str, str]:
    return {"x-apisports-key": settings.api_football_key}


def _match_index(db: Session, match_ids=None) -> list[Match]:
    now = datetime.now(timezone.utc)
    query = (
        db.query(Match)
        .options(joinedload(Match.home_team), joinedload(Match.away_team))
        .filter(Match.provider == "football-data")
        .filter(Match.status == "scheduled")
        .filter(
            Match.kickoff_utc > now, Match.kickoff_utc <= now + timedelta(days=MAX_DAYS)
        )
    )
    if match_ids is not None:
        query = query.filter(Match.id.in_(match_ids))
    return query.all()


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _find_match(
    matches: list[Match], home: str, away: str, kickoff: datetime | None
) -> Match | None:
    candidates = []
    for match in matches:
        if not match.home_team or not match.away_team:
            continue
        if not names_match(match.home_team.name, home) or not names_match(
            match.away_team.name, away
        ):
            continue
        if kickoff:
            delta = abs((_aware(match.kickoff_utc) - _aware(kickoff)).total_seconds())
            if delta > 15 * 60:
                continue
        candidates.append(match)
    if not candidates:
        return None
    if kickoff:
        candidates.sort(
            key=lambda item: abs(
                (_aware(item.kickoff_utc) - _aware(kickoff)).total_seconds()
            )
        )
    return candidates[0] if len(candidates) == 1 else None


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
    rows = []
    totals = {
        "goals over/under": "goals",
        "over/under": "goals",
        "corners over under": "corners",
        "corners over/under": "corners",
        "total corners": "corners",
        "total shots": "shots",
        "total shots on target": "shots_on_target",
        "goal kicks over/under": "goal_kicks",
        "total goalkeeper saves": "saves",
        "goalkeeper saves": "saves",
        "total saves": "saves",
        "total offsides": "offsides",
        "offsides": "offsides",
        "home corners": "corners_home",
        "away corners": "corners_away",
        "corners - home": "corners_home",
        "corners - away": "corners_away",
        "home team total corners": "corners_home",
        "away team total corners": "corners_away",
        "home shots": "shots_home",
        "away shots": "shots_away",
        "home team total shots": "shots_home",
        "away team total shots": "shots_away",
        "home shots on goal": "shots_on_target_home",
        "away shots on goal": "shots_on_target_away",
        "home team total shots on goal": "shots_on_target_home",
        "away team total shots on goal": "shots_on_target_away",
        "home team total saves": "saves_home",
        "away team total saves": "saves_away",
        "home saves": "saves_home",
        "away saves": "saves_away",
        "home offsides": "offsides_home",
        "away offsides": "offsides_away",
        "home team total offsides": "offsides_home",
        "away team total offsides": "offsides_away",
    }
    most_names = {
        "most shots": "shots_most",
        "most corners": "corners_most",
        "corner match bet": "corners_most",
        "team with most corners": "corners_most",
    }
    for bookmaker in item.get("bookmakers") or []:
        for bet in bookmaker.get("bets") or []:
            name = (bet.get("name") or "").strip().lower()
            values = bet.get("values") or []
            # Exact allowlist: never merge half-time, handicap or team totals into match totals.
            if name in {"match winner", "1x2", "winner"} or name in most_names:
                market = most_names.get(name, "1x2")
                for value in values:
                    side = _selection(str(value.get("value") or ""))
                    odd = _parse_odd(value.get("odd"))
                    if side and odd:
                        rows.append((market, side, odd))
            elif name in {"both teams score", "both teams to score"}:
                for value in values:
                    side = str(value.get("value") or "").lower()
                    odd = _parse_odd(value.get("odd"))
                    if side in {"yes", "no"} and odd:
                        rows.append(("btts", side, odd))
            else:
                mapped = totals.get(name)
                family = None
                scope = ""
                if mapped and mapped.endswith(("_home", "_away")):
                    family, scope = mapped.rsplit("_", 1)
                    scope = "_" + scope
                elif mapped:
                    family = mapped
                else:
                    for suffix, team in ((" - home", "home"), (" - away", "away")):
                        if name.endswith(suffix) and name[: -len(suffix)] in totals:
                            base = totals[name[: -len(suffix)]]
                            if base.endswith(("_home", "_away")):
                                continue
                            family = base
                            scope = "_" + team
                            break
                if not family:
                    continue
                for value in values:
                    parsed = _parse_ou(value)
                    if parsed:
                        side, line, odd = parsed
                        market = f"{family}{scope}_ou_{line:g}"
                        if parse_market(market):
                            rows.append((market, side, odd))
    return rows


COMPETITION_IDENTITIES = {
    "epl": ("Premier League", "England"),
    "laliga": ("La Liga", "Spain"),
    "seriea": ("Serie A", "Italy"),
    "brasileirao": ("Serie A", "Brazil"),
    "primeira": ("Primeira Liga", "Portugal"),
    "bundesliga": ("Bundesliga", "Germany"),
    "ligue1": ("Ligue 1", "France"),
    "championship": ("Championship", "England"),
    "eredivisie": ("Eredivisie", "Netherlands"),
    "ucl": ("UEFA Champions League", "World"),
    "libertadores": ("CONMEBOL Libertadores", "World"),
}


def resolve_fixture(db, matches, item):
    info = item.get("fixture") or {}
    teams = item.get("teams") or {}
    league = item.get("league") or {}
    if not info.get("id") or not info.get("date"):
        return None
    kickoff = datetime.fromisoformat(info["date"].replace("Z", "+00:00"))
    candidates = [
        m
        for m in matches
        if COMPETITION_IDENTITIES.get(m.competition_id)
        == (league.get("name"), league.get("country"))
    ]
    mapping = (
        db.query(ProviderFixture)
        .filter_by(provider="api-football", fixture_id=str(info["id"]))
        .first()
    )
    if mapping:
        return next(
            (
                m
                for m in candidates
                if m.id == mapping.match_id
                and mapping.home_id == str((teams.get("home") or {}).get("id"))
                and mapping.away_id == str((teams.get("away") or {}).get("id"))
                and abs((_aware(m.kickoff_utc) - _aware(kickoff)).total_seconds())
                <= 900
            ),
            None,
        )
    return _find_match(
        candidates,
        (teams.get("home") or {}).get("name", ""),
        (teams.get("away") or {}).get("name", ""),
        kickoff,
    )


def register_fixture(db, match, fixture):
    existing = (
        db.query(ProviderFixture)
        .filter_by(provider="api-football", fixture_id=str(fixture["fixture"]["id"]))
        .first()
    )
    teams = fixture["teams"]
    if existing:
        return (
            existing
            if existing.match_id == match.id
            and existing.home_id == str(teams["home"]["id"])
            and existing.away_id == str(teams["away"]["id"])
            else None
        )
    conflict = (
        db.query(ProviderFixture)
        .filter_by(provider="api-football", match_id=match.id)
        .first()
    )
    if conflict:
        return None
    row = ProviderFixture(
        provider="api-football",
        fixture_id=str(fixture["fixture"]["id"]),
        match_id=match.id,
        home_id=str(teams["home"]["id"]),
        away_id=str(teams["away"]["id"]),
        verified_at=datetime.now(timezone.utc),
    )
    db.add(row)
    db.flush()
    return row


def _store_book_odds(
    db: Session,
    match_id: str,
    book: str,
    rows: list[tuple[str, str, float]],
    source_updated_at=None,
    fixture_id=None,
) -> int:
    if not rows or source_updated_at is None or fixture_id is None:
        return 0
    mapping = (
        db.query(ProviderFixture)
        .filter_by(
            provider="api-football", fixture_id=str(fixture_id), match_id=match_id
        )
        .first()
    )
    if not mapping:
        return 0
    now = datetime.now(timezone.utc)
    if utc(source_updated_at) > now:
        return 0
    batch = uuid4().hex
    seen = set()
    written = 0
    for market, selection, odds in rows:
        spec = parse_market(market)
        if (
            not spec
            or selection not in spec.outcomes
            or not _parse_odd(odds)
            or (market, selection) in seen
        ):
            continue
        seen.add((market, selection))
        quote = OddsSnapshot(
            match_id=match_id,
            market=market,
            book=book,
            selection=selection,
            odds=odds,
            captured_at=now,
        )
        db.add(quote)
        db.flush()
        db.add(
            QuoteEvidence(
                quote_id=quote.id,
                batch_id=batch,
                source="api-football",
                source_updated_at=source_updated_at,
                fixture_id=str(fixture_id),
                period="regular_time",
                is_demo=False,
            )
        )
        written += 1
    return written


def ingest_api_football_odds(
    db: Session, force: bool = False, match_ids=None
) -> int:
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
    if match_ids is not None:
        force = True
    if extra_missing and not _open_markets_tried:
        force = True
    if not force and now - _last_refresh < _REFRESH_SECONDS:
        return 0
    matches = _match_index(db, match_ids)
    if not matches:
        if match_ids is None:
            _last_refresh = now
        return 0

    written = 0
    fetched = 0
    rate_limited = False
    # Prefer fixtures that still lack verified QuoteEvidence, not merely OddsSnapshot rows.
    priced_ids = {
        row[0]
        for row in db.query(OddsSnapshot.match_id)
        .join(QuoteEvidence, QuoteEvidence.quote_id == OddsSnapshot.id)
        .filter(OddsSnapshot.book.in_(["Bet365", "1xBet"]))
        .distinct()
        .all()
    }
    if match_ids is not None:
        dates = sorted(
            {
                _aware(match.kickoff_utc).date().isoformat()
                for match in matches
            }
        )
    else:
        dates = [
            (datetime.now(timezone.utc) + timedelta(days=offset)).date().isoformat()
            for offset in range(0, MAX_DAYS)
        ]
    found: list[tuple[datetime, Match, int]] = []
    seen: set[str] = set()
    try:
        with httpx.Client(timeout=20.0, headers=_headers()) as client:
            for day in dates:
                fixtures = client.get(
                    f"{settings.api_football_base}/fixtures", params={"date": day}
                )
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
                        kickoff = datetime.fromisoformat(
                            str(raw_date).replace("Z", "+00:00")
                        )
                    if not fixture_id or not home or not away:
                        continue
                    match = resolve_fixture(db, matches, row)
                    if (
                        not match
                        or match.id in seen
                        or not register_fixture(db, match, row)
                    ):
                        continue
                    seen.add(match.id)
                    found.append(
                        (kickoff or _aware(match.kickoff_utc), match, int(fixture_id))
                    )
            # Targeted refreshes finish this fixture first; catalog sweeps prefer unpriced.
            found.sort(
                key=lambda item: (
                    0 if match_ids and item[1].id in match_ids else 1,
                    item[1].id in priced_ids,
                    _aware(item[0]),
                )
            )
            for _kickoff, match, fixture_id in found:
                if match_ids is None and fetched >= MAX_FIXTURE_ODDS * 3:
                    break
                if match_ids is not None and match.id not in match_ids:
                    continue
                stored = False
                for book_name, book_id in PREFERRED_BOOKS:
                    params = {"fixture": fixture_id, "bookmaker": book_id}
                    response = client.get(
                        f"{settings.api_football_base}/odds", params=params
                    )
                    fetched += 1
                    if response.status_code == 429:
                        rate_limited = True
                        break
                    payload = (
                        response.json().get("response") or []
                        if response.status_code == 200
                        else []
                    )
                    if not payload:
                        response = client.get(
                            f"{settings.api_football_base}/odds",
                            params={**params, "bet": 1},
                        )
                        fetched += 1
                        payload = (
                            response.json().get("response") or []
                            if response.status_code == 200
                            else []
                        )
                    if not payload:
                        continue
                    parsed = _parse_book_bets(payload[0])
                    raw_update = payload[0].get("update")
                    source_update = (
                        datetime.fromisoformat(raw_update.replace("Z", "+00:00"))
                        if raw_update
                        else None
                    )
                    payload_fixture = (payload[0].get("fixture") or {}).get("id")
                    if str(payload_fixture) != str(fixture_id):
                        continue
                    stored_count = _store_book_odds(
                        db, match.id, book_name, parsed, source_update, fixture_id
                    )
                    if stored_count:
                        written += stored_count
                        priced_ids.add(match.id)
                        stored = True
                if rate_limited:
                    break
                if not stored:
                    priced_ids.add(match.id)
    except Exception:
        if written:
            db.commit()
        if match_ids is None:
            _last_refresh = now
            _open_markets_tried = True
        return written

    if written:
        db.commit()
    if match_ids is None:
        _last_refresh = now if not rate_limited else max(0.0, now - _REFRESH_SECONDS + 60)
        _open_markets_tried = True
    return written
