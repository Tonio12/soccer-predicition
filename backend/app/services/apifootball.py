import math
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models import (
    LIVE_PROVIDERS,
    CampaignLeg,
    Competition,
    Match,
    OddsSnapshot,
    ProviderFixture,
    QuoteEvidence,
    Team,
)
from app.services import provider_budget
from app.services.evidence import utc
from app.services.http_cache import cached_client
from app.services.market_specs import parse_market

PREFERRED_BOOKS = (("Bet365", 8), ("1xBet", 11))
MAX_FIXTURE_ODDS = 40
MAX_DAYS = 4
FIXTURE_PAST_DAYS = 1
FIXTURE_AHEAD_DAYS = 14
# League IDs the Pro plan covers that we actually serve. The date endpoint
# also returns youth and fifth-tier fixtures; those stay out of the catalog.
API_FOOTBALL_COMPETITIONS = {
    39: ("epl", "Premier League"),
    40: ("championship", "Championship"),
    41: ("leagueone", "League One"),
    42: ("leaguetwo", "League Two"),
    45: ("facup", "FA Cup"),
    48: ("eflcup", "EFL Cup"),
    2: ("ucl", "UEFA Champions League"),
    3: ("europa", "UEFA Europa League"),
    848: ("conference", "UEFA Europa Conference League"),
    5: ("nations", "UEFA Nations League"),
    36: ("afcon", "AFCON Qualification"),
    140: ("laliga", "La Liga"),
    141: ("segunda", "Segunda División"),
    143: ("copadelrey", "Copa del Rey"),
    135: ("seriea", "Serie A"),
    136: ("serieb", "Serie B"),
    137: ("coppaitalia", "Coppa Italia"),
    78: ("bundesliga", "Bundesliga"),
    79: ("bundesliga2", "2. Bundesliga"),
    81: ("dfbpokal", "DFB Pokal"),
    61: ("ligue1", "Ligue 1"),
    62: ("ligue2", "Ligue 2"),
    66: ("coupedefrance", "Coupe de France"),
    88: ("eredivisie", "Eredivisie"),
    89: ("eerste", "Eerste Divisie"),
    90: ("knvbbeker", "KNVB Beker"),
    94: ("primeira", "Primeira Liga"),
    96: ("tacaportugal", "Taça de Portugal"),
    71: ("brasileirao", "Brasileirão"),
    72: ("brasileiraob", "Brasileirão Série B"),
    73: ("copadobrasil", "Copa do Brasil"),
    13: ("libertadores", "Copa Libertadores"),
    11: ("sudamericana", "Copa Sudamericana"),
    144: ("jupiler", "Belgian Pro League"),
}
AF_STATUS = {
    "NS": "scheduled",
    "TBD": "scheduled",
    "1H": "live",
    "HT": "live",
    "2H": "live",
    "ET": "live",
    "BT": "live",
    "P": "live",
    "LIVE": "live",
    "INT": "live",
    "FT": "finished",
    "AET": "finished",
    "PEN": "finished",
    "PST": "postponed",
    "SUSP": "postponed",
    "CANC": "cancelled",
    "ABD": "cancelled",
    "WO": "cancelled",
}
_REFRESH_SECONDS = 25 * 60
_RATE_LIMIT_BACKOFF = 45 * 60
_FIXTURE_WINDOW_HOURS = _REFRESH_SECONDS / 3600
_RATE_LIMIT_KEY = "api-football:rate-limit"
_last_refresh = 0.0
_rate_limited_until = 0.0
_open_markets_tried = False
_FIXTURE_ID_BATCH = 20


def api_football_available() -> bool:
    return time.monotonic() >= _rate_limited_until


def _mark_rate_limited(seconds: float = _RATE_LIMIT_BACKOFF) -> None:
    global _rate_limited_until
    _rate_limited_until = max(_rate_limited_until, time.monotonic() + seconds)


def _hydrate_rate_limit(db: Session) -> None:
    from app.services.match_data import recent_attempt

    if not api_football_available():
        return
    if recent_attempt(db, _RATE_LIMIT_KEY, _RATE_LIMIT_BACKOFF / 3600):
        from app.services.evidence import now_utc, utc
        from app.models import IngestionAttempt

        row = db.get(IngestionAttempt, _RATE_LIMIT_KEY)
        if not row:
            _mark_rate_limited()
            return
        remaining = _RATE_LIMIT_BACKOFF - (now_utc() - utc(row.attempted_at)).total_seconds()
        if remaining > 0:
            _mark_rate_limited(remaining)


def _persist_rate_limit(db: Session) -> None:
    if api_football_available():
        return
    from app.services.match_data import record_attempt

    record_attempt(db, _RATE_LIMIT_KEY, "limited")
    db.commit()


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
        "Sport Lisboa e Benfica": "Benfica",
        "Olympique Lyonnais": "Lyon",
        "PAE Olympiakos SFP": "Olympiakos Piraeus",
        "Bayer 04 Leverkusen": "Bayer Leverkusen",
        "TSG 1899 Hoffenheim": "1899 Hoffenheim",
        "FC Red Bull Salzburg": "Red Bull Salzburg",
        "SK Sturm Graz": "Sturm Graz",
        "GNK Dinamo Zagreb": "Dinamo Zagreb",
        "AZ": "AZ Alkmaar",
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
        .filter(Match.provider.in_(LIVE_PROVIDERS))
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
    "europa": ("UEFA Europa League", "World"),
    "conference": ("UEFA Europa Conference League", "World"),
    "eflcup": ("League Cup", "England"),
    "facup": ("FA Cup", "England"),
    "leagueone": ("League One", "England"),
    "leaguetwo": ("League Two", "England"),
    "segunda": ("Segunda División", "Spain"),
    "copadelrey": ("Copa del Rey", "Spain"),
    "serieb": ("Serie B", "Italy"),
    "coppaitalia": ("Coppa Italia", "Italy"),
    "bundesliga2": ("2. Bundesliga", "Germany"),
    "dfbpokal": ("DFB Pokal", "Germany"),
    "ligue2": ("Ligue 2", "France"),
    "coupedefrance": ("Coupe de France", "France"),
    "eerste": ("Eerste Divisie", "Netherlands"),
    "knvbbeker": ("KNVB Beker", "Netherlands"),
    "tacaportugal": ("Taça de Portugal", "Portugal"),
    "brasileiraob": ("Serie B", "Brazil"),
    "copadobrasil": ("Copa Do Brasil", "Brazil"),
    "sudamericana": ("CONMEBOL Sudamericana", "World"),
    "nations": ("UEFA Nations League", "World"),
    "afcon": ("Africa Cup of Nations - Qualification", "World"),
    "afcon": ("Africa Cup of Nations - Qualification", "World"),
    "jupiler": ("Jupiler Pro League", "Belgium"),
}


def resolve_fixture(db, matches, item):
    info = item.get("fixture") or {}
    teams = item.get("teams") or {}
    league = item.get("league") or {}
    if not info.get("id") or not info.get("date"):
        return None
    kickoff = datetime.fromisoformat(info["date"].replace("Z", "+00:00"))
    mapping = (
        db.query(ProviderFixture)
        .filter_by(provider="api-football", fixture_id=str(info["id"]))
        .first()
    )
    if mapping:
        mapped = next((m for m in matches if m.id == mapping.match_id), None)
        if (
            mapped
            and mapping.home_id == str((teams.get("home") or {}).get("id"))
            and mapping.away_id == str((teams.get("away") or {}).get("id"))
            and abs((_aware(mapped.kickoff_utc) - _aware(kickoff)).total_seconds())
            <= 900
        ):
            return mapped
        return None
    candidates = [
        m
        for m in matches
        if COMPETITION_IDENTITIES.get(m.competition_id)
        == (league.get("name"), league.get("country"))
    ]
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


def _ensure_competition(db: Session, competition_id: str, name: str) -> None:
    existing = db.get(Competition, competition_id)
    if existing:
        existing.name = name
        return
    db.add(Competition(id=competition_id, name=name, provider="api-football"))
    db.flush()


NATIONAL_COMPETITIONS = {"nations", "afcon"}


def _national_side(side: dict, competition_id: str) -> bool:
    """Country sides must not inherit a club that merely contains the country token."""
    if side.get("national") is True:
        return True
    return competition_id in NATIONAL_COMPETITIONS or str(competition_id).startswith(
        "intl-"
    )


def _resolve_team_id(
    db: Session,
    teams: list[Team],
    api_id,
    name: str,
    logo,
    *,
    national: bool = False,
) -> str:
    existing = db.get(Team, f"af-{api_id}")
    if existing:
        if name and existing.name != name:
            existing.name = name
        if logo and not existing.crest_url:
            existing.crest_url = logo
        return existing.id
    # "Portugal" is a subset of "Sporting Clube de Portugal". National fixtures
    # keep the API id instead of that club.
    if national:
        team = Team(id=f"af-{api_id}", name=name or f"Team {api_id}", crest_url=logo)
        db.add(team)
        db.flush()
        teams.append(team)
        return team.id
    hits = [team for team in teams if names_match(team.name, name)]
    exact = [team for team in hits if team.name.casefold() == name.casefold()]
    if len(exact) == 1:
        return exact[0].id
    fd_hits = [team for team in hits if team.id.startswith("fd-")]
    pool = fd_hits or hits
    if len(pool) == 1:
        return pool[0].id
    if len(pool) > 1:
        pool = sorted(pool, key=lambda team: (-len(team.name), team.id))
        if len(_norm_tokens(pool[0].name)) > len(_norm_tokens(pool[1].name)):
            return pool[0].id
    team = Team(id=f"af-{api_id}", name=name or f"Team {api_id}", crest_url=logo)
    db.add(team)
    db.flush()
    teams.append(team)
    return team.id


def _api_status(row: dict) -> str:
    short = ((row.get("fixture") or {}).get("status") or {}).get("short") or "NS"
    return AF_STATUS.get(str(short), "scheduled")


def _api_score(row: dict) -> tuple[int | None, int | None]:
    status = _api_status(row)
    full = (row.get("score") or {}).get("fulltime") or {}
    goals = row.get("goals") or {}
    if status == "finished":
        home, away = full.get("home"), full.get("away")
        if home is None:
            home = goals.get("home")
        if away is None:
            away = goals.get("away")
        return home, away
    if status == "live":
        return goals.get("home"), goals.get("away")
    return None, None


def _rows_from_response(response: httpx.Response) -> list[dict]:
    if response.status_code == 429:
        _mark_rate_limited(provider_budget.backoff_seconds())
        return []
    if response.status_code != 200:
        return []
    try:
        body = response.json()
    except ValueError:
        return []
    errors = body.get("errors") or {}
    if errors:
        text = str(errors).lower()
        if "limit" in text or "too many" in text:
            _mark_rate_limited(provider_budget.backoff_seconds())
        return []
    return list(body.get("response") or [])


def _fetch_pages(client: httpx.Client, path: str, params: dict) -> list[dict]:
    if not api_football_available():
        return []
    response = client.get(path, params=params)
    rows = _rows_from_response(response)
    if not api_football_available():
        return []
    paging = {}
    if response.status_code == 200:
        try:
            paging = response.json().get("paging") or {}
        except ValueError:
            paging = {}
    total = int(paging.get("total") or 1)
    for page in range(2, min(total, 20) + 1):
        if not api_football_available():
            break
        response = client.get(path, params={**params, "page": page})
        extra = _rows_from_response(response)
        if not extra:
            break
        rows.extend(extra)
    return rows


def _season_year(at: datetime | None = None) -> int:
    now = at or datetime.now(timezone.utc)
    return now.year if now.month >= 7 else now.year - 1


def _league_season(league_id: int, at: datetime | None = None) -> int:
    """CAF tags AFCON qualification on the tournament year, which is odd.

    A September 2026 European season is 2026, but these qualifiers are season 2027.
    """
    if league_id == 36:
        calendar = (at or datetime.now(timezone.utc)).year
        return calendar if calendar % 2 else calendar + 1
    return _season_year(at)


def _competition_from_row(row: dict) -> tuple[str, str] | None:
    league_id = (row.get("league") or {}).get("id")
    try:
        league_id = int(league_id)
    except (TypeError, ValueError):
        return None
    mapped = API_FOOTBALL_COMPETITIONS.get(league_id)
    if not mapped:
        return None
    return mapped


def _existing_match(db: Session, home: str, away: str, kickoff: datetime) -> Match | None:
    window = timedelta(minutes=20)
    rows = (
        db.query(Match)
        .options(joinedload(Match.home_team), joinedload(Match.away_team))
        .filter(Match.provider.in_(LIVE_PROVIDERS))
        .filter(Match.kickoff_utc >= kickoff - window)
        .filter(Match.kickoff_utc <= kickoff + window)
        .all()
    )
    return _find_match(rows, home, away, kickoff)


def _upsert_api_fixture(db: Session, teams: list[Team], row: dict, competition_id: str) -> bool:
    from app.services.evidence import observe_result

    info = row.get("fixture") or {}
    sides = row.get("teams") or {}
    home = sides.get("home") or {}
    away = sides.get("away") or {}
    fixture_id = info.get("id")
    if not fixture_id or not home.get("id") or not away.get("id"):
        return False
    raw_date = info.get("date")
    if not raw_date:
        return False
    kickoff = datetime.fromisoformat(str(raw_date).replace("Z", "+00:00"))
    mapped = (
        db.query(ProviderFixture)
        .filter_by(provider="api-football", fixture_id=str(fixture_id))
        .first()
    )
    home_national = _national_side(home, competition_id)
    away_national = _national_side(away, competition_id)
    # A country name can collide with a club kickoff. Keep the API fixture.
    existing = (
        None
        if mapped or home_national or away_national
        else _existing_match(
            db, home.get("name") or "", away.get("name") or "", kickoff
        )
    )
    match_id = (
        mapped.match_id
        if mapped
        else existing.id
        if existing
        else f"af-{fixture_id}"
    )
    home_id = _resolve_team_id(
        db,
        teams,
        home["id"],
        home.get("name") or "Home",
        home.get("logo"),
        national=home_national,
    )
    away_id = _resolve_team_id(
        db,
        teams,
        away["id"],
        away.get("name") or "Away",
        away.get("logo"),
        national=away_national,
    )
    status = _api_status(row)
    home_score, away_score = _api_score(row)
    row_match = db.get(Match, match_id)
    values = dict(
        competition_id=row_match.competition_id if row_match else competition_id,
        home_team_id=home_id if not row_match or home_national else row_match.home_team_id,
        away_team_id=away_id if not row_match or away_national else row_match.away_team_id,
        kickoff_utc=kickoff,
        status=status,
        updated_at=datetime.now(timezone.utc),
        provider=row_match.provider if row_match else "api-football",
    )
    if home_score is not None or status == "finished":
        values["home_score"] = home_score
    elif row_match is None:
        values["home_score"] = None
    if away_score is not None or status == "finished":
        values["away_score"] = away_score
    elif row_match is None:
        values["away_score"] = None
    if row_match:
        for key, value in values.items():
            setattr(row_match, key, value)
    else:
        row_match = Match(id=match_id, **values)
        db.add(row_match)
    db.flush()
    register_fixture(db, row_match, row)
    observe_result(db, row_match)
    return True


def _history_competition(row: dict, *, keep_unlisted: bool = False) -> tuple[str, str] | None:
    """League for a finished sample row. Unlisted international events still count.

    API-Football often omits ``national`` on fixture teams. A history pull for a
    country side still has to keep World Cup and friendly results, or the model
    has no sample and returns no prediction.
    """
    mapped = _competition_from_row(row)
    if mapped:
        return mapped
    sides = row.get("teams") or {}
    home = sides.get("home") or {}
    away = sides.get("away") or {}
    if not keep_unlisted and not (home.get("national") or away.get("national")):
        return None
    league = row.get("league") or {}
    name = league.get("name") or "International"
    try:
        league_id = int(league.get("id"))
    except (TypeError, ValueError):
        return ("international", name)
    return (f"intl-{league_id}", name)


def _finished_count(db: Session, team_id: str) -> int:
    return (
        db.query(Match)
        .filter(
            Match.status == "finished",
            (Match.home_team_id == team_id) | (Match.away_team_id == team_id),
        )
        .count()
    )


def ingest_national_history(db: Session, matches: list[Match]) -> dict:
    """Give international sides a finished sample so a forecast can be built.

    Club history comes from football-data ids. Nations League sides are API-Football
    ids, so that path never runs and the model returns no prediction. A country
    token can also bind the fixture to a club (Portugal → Sporting); those bindings
    are put back on the national id before the sample is pulled.
    """
    from app.services.match_data import recent_attempt, record_attempt

    report = {
        "rebound": 0,
        "history_requests": 0,
        "history_written": 0,
        "history_reason": None,
    }
    _hydrate_rate_limit(db)
    if not settings.api_football_key or not api_football_available():
        report["history_reason"] = "api_football_unavailable"
        return report
    teams = db.query(Team).all()
    refetch: list[str] = []
    for match in matches:
        if match.competition_id not in NATIONAL_COMPETITIONS:
            continue
        mapping = (
            db.query(ProviderFixture)
            .filter_by(provider="api-football", match_id=match.id)
            .first()
        )
        if not mapping or not mapping.home_id or not mapping.away_id:
            continue
        changed = False
        for attr, api_id in (
            ("home_team_id", mapping.home_id),
            ("away_team_id", mapping.away_id),
        ):
            expected = f"af-{api_id}"
            if getattr(match, attr) == expected:
                continue
            if db.get(Team, expected) is None:
                team = Team(id=expected, name=f"Team {api_id}")
                db.add(team)
                db.flush()
                teams.append(team)
            setattr(match, attr, expected)
            changed = True
        if changed:
            report["rebound"] += 1
            refetch.append(str(mapping.fixture_id))
    needed: list[str] = []
    seen: set[str] = set()
    for match in matches:
        if match.competition_id not in NATIONAL_COMPETITIONS:
            continue
        for team_id in (match.home_team_id, match.away_team_id):
            if team_id in seen or not (
                team_id.startswith("af-") and team_id[3:].isdigit()
            ):
                continue
            seen.add(team_id)
            if _finished_count(db, team_id) >= settings.prediction_min_team_matches:
                continue
            needed.append(team_id)
    if not refetch and not needed:
        return report
    try:
        with cached_client(
            db, timeout=20.0, headers=_headers(), base_url=settings.api_football_base
        ) as client:
            for offset in range(0, len(refetch), _FIXTURE_ID_BATCH):
                if not api_football_available():
                    break
                batch = refetch[offset : offset + _FIXTURE_ID_BATCH]
                for row in _fetch_pages(
                    client, "/fixtures", {"ids": "-".join(batch)}
                ):
                    comp = _history_competition(row) or (
                        "nations",
                        "UEFA Nations League",
                    )
                    _ensure_competition(db, comp[0], comp[1])
                    _upsert_api_fixture(db, teams, row, comp[0])
            for team_id in needed:
                if (
                    report["history_requests"]
                    >= settings.api_team_history_request_limit
                ):
                    break
                if not api_football_available():
                    report["history_reason"] = "rate_limited"
                    break
                key = "af-team-history:" + team_id
                if recent_attempt(db, key, settings.team_history_refresh_hours):
                    continue
                report["history_requests"] += 1
                response = client.get(
                    "/fixtures",
                    params={
                        "team": team_id[3:],
                        "last": settings.team_history_matches + 3,
                    },
                )
                rows = _rows_from_response(response)
                if response.status_code != 200 or not api_football_available():
                    record_attempt(db, key, "request_failed")
                    report["history_reason"] = "provider_request_failed"
                    break
                record_attempt(db, key, "checked")
                for row in rows:
                    if _api_status(row) != "finished":
                        continue
                    comp = _history_competition(row, keep_unlisted=True)
                    if not comp:
                        continue
                    _ensure_competition(db, comp[0], comp[1])
                    if _upsert_api_fixture(db, teams, row, comp[0]):
                        report["history_written"] += 1
        return report
    finally:
        _persist_rate_limit(db)


def _pending_campaign_fixture_ids(db: Session) -> list[str]:
    """API-Football ids for kicked-off legs that we do not already have a result for."""
    now = datetime.now(timezone.utc)
    rows = (
        db.query(ProviderFixture.fixture_id)
        .join(CampaignLeg, CampaignLeg.match_id == ProviderFixture.match_id)
        .join(Match, Match.id == CampaignLeg.match_id)
        .filter(
            ProviderFixture.provider == "api-football",
            CampaignLeg.status == "pending",
            Match.status.in_(["scheduled", "live"]),
            Match.kickoff_utc <= now + timedelta(minutes=5),
        )
        .distinct()
        .all()
    )
    return [fixture_id for (fixture_id,) in rows if fixture_id]


def ingest_pending_campaign_fixtures(db: Session) -> int:
    """One cheap request for kicked-off campaign matches, so a day can settle.

    Finished scores stay in our match rows. Re-requesting them wastes quota and
    is how the live overlay never sees a won day.
    """
    _hydrate_rate_limit(db)
    if not settings.api_football_key or not api_football_available():
        return 0
    fixture_ids = _pending_campaign_fixture_ids(db)
    if not fixture_ids:
        return 0
    teams = db.query(Team).all()
    count = 0
    try:
        with cached_client(
            db, timeout=20.0, headers=_headers(), base_url=settings.api_football_base
        ) as client:
            for offset in range(0, len(fixture_ids), _FIXTURE_ID_BATCH):
                if not api_football_available():
                    break
                batch = fixture_ids[offset : offset + _FIXTURE_ID_BATCH]
                rows = _fetch_pages(
                    client, "/fixtures", {"ids": "-".join(batch)}
                )
                for row in rows:
                    mapped = _competition_from_row(row)
                    competition_id = mapped[0] if mapped else None
                    info = row.get("fixture") or {}
                    existing = (
                        db.query(ProviderFixture)
                        .filter_by(
                            provider="api-football", fixture_id=str(info.get("id") or "")
                        )
                        .first()
                    )
                    match = db.get(Match, existing.match_id) if existing else None
                    competition_id = competition_id or (
                        match.competition_id if match else None
                    )
                    if not competition_id:
                        continue
                    if _upsert_api_fixture(db, teams, row, competition_id):
                        count += 1
        if count:
            db.commit()
        return count
    finally:
        _persist_rate_limit(db)


def _fixture_window_key(league_id: int, season: int, start: str, end: str) -> str:
    return f"af-fixtures:{league_id}:{season}:{start}:{end}"


def ingest_api_football_fixtures(db: Session) -> int:
    """Pull the current match window from the API-Football Pro plan.

    Known clubs attach to existing football-data matches so ratings stay shared.
    Competitions football-data does not list (Europa, EFL Cup, League One, …)
    become new fixtures. A stored IngestionAttempt skips a window we already
    asked for, including after process restart.
    """
    from app.services.match_data import recent_attempt, record_attempt

    _hydrate_rate_limit(db)
    if not settings.api_football_key or not api_football_available():
        return 0
    today = datetime.now(timezone.utc).date()
    start = (today - timedelta(days=FIXTURE_PAST_DAYS)).isoformat()
    end = (today + timedelta(days=FIXTURE_AHEAD_DAYS)).isoformat()
    teams = db.query(Team).all()
    count = 0
    recorded = False
    try:
        with cached_client(
            db, timeout=20.0, headers=_headers(), base_url=settings.api_football_base
        ) as client:
            for league_id, (competition_id, name) in API_FOOTBALL_COMPETITIONS.items():
                if not api_football_available():
                    break
                season = _league_season(league_id)
                key = _fixture_window_key(league_id, season, start, end)
                if recent_attempt(db, key, _FIXTURE_WINDOW_HOURS):
                    continue
                _ensure_competition(db, competition_id, name)
                rows = _fetch_pages(
                    client,
                    "/fixtures",
                    {
                        "league": league_id,
                        "season": season,
                        "from": start,
                        "to": end,
                    },
                )
                if not api_football_available():
                    break
                record_attempt(db, key, "ok")
                recorded = True
                for row in rows:
                    mapped = _competition_from_row(row) or (competition_id, name)
                    if _upsert_api_fixture(db, teams, row, mapped[0]):
                        count += 1
        if count or recorded:
            db.commit()
        return count
    finally:
        _persist_rate_limit(db)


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
    from app.services.match_data import recent_attempt, record_attempt

    _hydrate_rate_limit(db)
    if not settings.api_football_key or not api_football_available():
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
    if not force and (
        now - _last_refresh < _REFRESH_SECONDS
        or recent_attempt(db, "af-odds:window", _FIXTURE_WINDOW_HOURS)
    ):
        return 0
    matches = _match_index(db, match_ids)
    if not matches:
        if match_ids is None:
            _last_refresh = now
            record_attempt(db, "af-odds:window", "empty")
            db.commit()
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
    match_ids_set = {match.id for match in matches}
    mapped_by_match = {
        row.match_id: row.fixture_id
        for row in db.query(ProviderFixture).filter(
            ProviderFixture.provider == "api-football",
            ProviderFixture.match_id.in_(match_ids_set),
        )
    }
    found: list[tuple[datetime, Match, int]] = []
    seen: set[str] = set()
    unmapped_dates: set[str] = set()
    for match in matches:
        if match.id in priced_ids:
            continue
        raw_id = mapped_by_match.get(match.id)
        if raw_id:
            try:
                found.append((_aware(match.kickoff_utc), match, int(raw_id)))
                seen.add(match.id)
            except (TypeError, ValueError):
                unmapped_dates.add(_aware(match.kickoff_utc).date().isoformat())
        else:
            unmapped_dates.add(_aware(match.kickoff_utc).date().isoformat())
    try:
        with cached_client(db, timeout=20.0, headers=_headers()) as client:
            for day in sorted(unmapped_dates):
                if not api_football_available():
                    rate_limited = True
                    break
                fixtures = client.get(
                    f"{settings.api_football_base}/fixtures", params={"date": day}
                )
                if fixtures.status_code == 429:
                    _mark_rate_limited()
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
                        or match.id in priced_ids
                        or not register_fixture(db, match, row)
                    ):
                        continue
                    seen.add(match.id)
                    found.append(
                        (kickoff or _aware(match.kickoff_utc), match, int(fixture_id))
                    )
            found.sort(
                key=lambda item: (
                    0 if match_ids and item[1].id in match_ids else 1,
                    _aware(item[0]),
                )
            )
            for _kickoff, match, fixture_id in found:
                if match.id in priced_ids:
                    continue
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
                        _mark_rate_limited(provider_budget.backoff_seconds())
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
        _persist_rate_limit(db)
        return written

    if written:
        db.commit()
    if match_ids is None:
        _last_refresh = now if not rate_limited else max(0.0, now - _REFRESH_SECONDS + 60)
        _open_markets_tried = True
        if not rate_limited:
            record_attempt(db, "af-odds:window", "ok")
            db.commit()
    _persist_rate_limit(db)
    return written
