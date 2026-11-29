from datetime import datetime, timedelta, timezone
import time

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models import Competition, Match, Team
from app.services.poisson import refresh_predictions
from app.services.evidence import observe_result

STATUS_MAP = {
    "SCHEDULED": "scheduled",
    "TIMED": "scheduled",
    "IN_PLAY": "live",
    "PAUSED": "live",
    "FINISHED": "finished",
    "POSTPONED": "postponed",
    "CANCELLED": "cancelled",
    "SUSPENDED": "postponed",
}

COMPETITIONS = {
    "PL": ("epl", "Premier League"),
    "PD": ("laliga", "La Liga"),
    "BL1": ("bundesliga", "Bundesliga"),
    "SA": ("seriea", "Serie A"),
    "FL1": ("ligue1", "Ligue 1"),
    "CL": ("ucl", "UEFA Champions League"),
    "ELC": ("championship", "Championship"),
    "DED": ("eredivisie", "Eredivisie"),
    "PPL": ("primeira", "Primeira Liga"),
    "BSA": ("brasileirao", "Brasileirão"),
    "CLI": ("libertadores", "Copa Libertadores"),
}

COMPETITION_CODES = ",".join(COMPETITIONS.keys())


def _upsert_team(
    db: Session, cache: dict[str, Team], team_id: str, name: str, crest: str | None
) -> None:
    row = cache.get(team_id) or db.get(Team, team_id)
    if row:
        row.name = name
        if crest:
            row.crest_url = crest
    else:
        row = Team(id=team_id, name=name, crest_url=crest)
        db.add(row)
    cache[team_id] = row


def _ensure_competition(db: Session, competition_id: str, name: str) -> None:
    existing = db.get(Competition, competition_id)
    if existing:
        existing.name = name
        existing.provider = "football-data"
        return
    db.add(Competition(id=competition_id, name=name, provider="football-data"))


def _score(item: dict) -> tuple[int | None, int | None]:
    block = item.get("score") or {}
    full = block.get("fullTime") or {}
    regular = block.get("regularTime") or {}
    # 1X2 and goal totals settle on regulation time, not extra time or shootouts.
    if block.get("duration") in {"EXTRA_TIME", "PENALTY_SHOOTOUT"}:
        return regular.get("home"), regular.get("away")
    home = full.get("home")
    away = full.get("away")
    if home is None:
        home = regular.get("home")
    if away is None:
        away = regular.get("away")
    return home, away


def _upsert_match(
    db: Session, teams: dict[str, Team], item: dict, competition_id: str
) -> bool:
    home = item.get("homeTeam") or {}
    away = item.get("awayTeam") or {}
    if not item.get("id") or not home.get("id") or not away.get("id"):
        return False
    home_id = f"fd-{home['id']}"
    away_id = f"fd-{away['id']}"
    _upsert_team(db, teams, home_id, home.get("name") or "Home", home.get("crest"))
    _upsert_team(db, teams, away_id, away.get("name") or "Away", away.get("crest"))
    kickoff = datetime.fromisoformat(item["utcDate"].replace("Z", "+00:00"))
    home_score, away_score = _score(item)
    status = STATUS_MAP.get(item.get("status"), "scheduled")
    match_id = f"fd-{item['id']}"
    row = db.get(Match, match_id)
    values = dict(
        competition_id=competition_id,
        home_team_id=home_id,
        away_team_id=away_id,
        kickoff_utc=kickoff,
        status=status,
        minute=item.get("minute"),
        updated_at=datetime.now(timezone.utc),
        provider="football-data",
    )
    if home_score is not None or status == "finished":
        values["home_score"] = home_score
    elif row is None:
        values["home_score"] = None
    if away_score is not None or status == "finished":
        values["away_score"] = away_score
    elif row is None:
        values["away_score"] = None
    if row:
        for key, value in values.items():
            setattr(row, key, value)
    else:
        row = Match(id=match_id, **values)
        db.add(row)
    db.flush()
    observe_result(db, row)
    _copy_result_to_twins(
        db,
        home.get("name") or "",
        away.get("name") or "",
        kickoff,
        status,
        home_score,
        away_score,
        skip_id=row.id,
    )
    return True


def _copy_result_to_twins(
    db: Session,
    home_name: str,
    away_name: str,
    kickoff: datetime,
    status: str,
    home_score: int | None,
    away_score: int | None,
    skip_id: str | None = None,
) -> None:
    """Football-data scores must land on the API-Football row a campaign already uses."""
    from app.services.apifootball import _aware, names_match

    if not home_name or not away_name:
        return
    window = timedelta(minutes=20)
    twins = (
        db.query(Match)
        .options(joinedload(Match.home_team), joinedload(Match.away_team))
        .filter(Match.kickoff_utc >= kickoff - window)
        .filter(Match.kickoff_utc <= kickoff + window)
        .all()
    )
    for match in twins:
        if match.id == skip_id or not match.home_team or not match.away_team:
            continue
        if not names_match(match.home_team.name, home_name) or not names_match(
            match.away_team.name, away_name
        ):
            continue
        if abs((_aware(match.kickoff_utc) - _aware(kickoff)).total_seconds()) > 15 * 60:
            continue
        match.status = status
        match.updated_at = datetime.now(timezone.utc)
        if home_score is not None or status == "finished":
            match.home_score = home_score
        if away_score is not None or status == "finished":
            match.away_score = away_score
        observe_result(db, match)


def _competition_id_from_item(item: dict, fallback: str | None = None) -> str | None:
    code = ((item.get("competition") or {}).get("code")) or None
    if code and code in COMPETITIONS:
        return COMPETITIONS[code][0]
    return fallback


def _history_year(now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    return now.year - 1 if now.month >= 7 else now.year - 2


def _finished_between(db: Session, start: datetime, end: datetime) -> int:
    return (
        db.query(Match.id)
        .filter(
            Match.provider == "football-data",
            Match.status == "finished",
            Match.kickoff_utc >= start,
            Match.kickoff_utc < end,
        )
        .count()
    )


def _pull_competitions(
    db: Session,
    client: httpx.Client,
    teams: dict[str, Team],
    params: dict | None = None,
) -> int:
    count = 0
    for code, (competition_id, name) in COMPETITIONS.items():
        _ensure_competition(db, competition_id, name)
        response = client.get(
            f"https://api.football-data.org/v4/competitions/{code}/matches",
            params=params,
        )
        if response.status_code != 200:
            continue
        for item in response.json().get("matches", []):
            if _upsert_match(db, teams, item, competition_id):
                count += 1
        db.flush()
        time.sleep(0.6)
    return count


def _finished_in_competition(
    db: Session, competition_id: str, start: datetime, end: datetime
) -> int:
    return (
        db.query(Match.id)
        .filter(
            Match.provider == "football-data",
            Match.competition_id == competition_id,
            Match.status == "finished",
            Match.kickoff_utc >= start,
            Match.kickoff_utc < end,
        )
        .count()
    )


def ingest_history_seasons(db: Session) -> int:
    """Pull recent completed seasons so rates and held-out blocks are not tiny.

    One season leaves a chronological test block of roughly eighty fixtures, which is
    too small to tell a fitted model from the baseline, so no model can be promoted.
    """
    if not settings.football_data_token:
        return 0
    from app.services.match_data import recent_attempt, record_attempt

    wanted = []
    for year in (
        _history_year() - offset for offset in range(max(1, settings.history_seasons))
    ):
        start = datetime(year, 7, 1, tzinfo=timezone.utc)
        end = datetime(year + 1, 7, 1, tzinfo=timezone.utc)
        for code, (competition_id, name) in COMPETITIONS.items():
            key = f"history:{code}:{year}"
            if _finished_in_competition(
                db, competition_id, start, end
            ) >= 80 or recent_attempt(db, key, settings.history_retry_hours):
                continue
            wanted.append((year, code, competition_id, name, key))
    if not wanted:
        return 0
    teams: dict[str, Team] = {}
    count = 0
    with httpx.Client(
        timeout=30.0, headers={"X-Auth-Token": settings.football_data_token}
    ) as client:
        for year, code, competition_id, name, key in wanted:
            # Claim the season first: a manual run and the worker can overlap here.
            try:
                with db.begin_nested():
                    record_attempt(db, key, "requested")
            except IntegrityError:
                continue
            _ensure_competition(db, competition_id, name)
            response = client.get(
                f"https://api.football-data.org/v4/competitions/{code}/matches",
                params={"season": year},
            )
            # Older seasons sit outside some provider plans; record and move on.
            record_attempt(db, key, str(response.status_code))
            if response.status_code != 200:
                continue
            for item in response.json().get("matches", []):
                if _upsert_match(db, teams, item, competition_id):
                    count += 1
            db.flush()
            time.sleep(0.7)
    db.commit()
    return count


def ingest_football_data(db: Session) -> int:
    if not settings.football_data_token:
        return 0
    teams: dict[str, Team] = {}
    with httpx.Client(
        timeout=30.0, headers={"X-Auth-Token": settings.football_data_token}
    ) as client:
        count = _pull_competitions(db, client, teams)
    count += ingest_history_seasons(db)
    db.commit()
    refresh_predictions(db, is_demo=False)
    return count


_last_live_refresh: float | None = None  # None = never refreshed in this process
_LIVE_REFRESH_SECONDS = 45.0
_FD_IDLE_SECONDS = 15 * 60
_LIVE_SNAPSHOT_KEY = "live-snapshot"
_FD_LIVE_KEY = "fd-live"


def _unfinished_kicked_off(db: Session, provider: str | None = None) -> bool:
    now = datetime.now(timezone.utc)
    query = db.query(Match.id).filter(
        Match.status.in_(["scheduled", "live"]),
        Match.kickoff_utc <= now + timedelta(minutes=5),
    )
    if provider:
        query = query.filter(Match.provider == provider)
    return query.first() is not None


def refresh_live_snapshot(db: Session) -> int:
    """Upsert the current match window from football-data and API-Football.

    Provider HTTP is skipped when this window was already stored recently.
    Live/unfinished campaign scores still refresh; finished rows are not
    re-requested.
    """
    global _last_live_refresh
    from app.services.match_data import recent_attempt, record_attempt

    now = time.monotonic()
    if _last_live_refresh is not None and now - _last_live_refresh < _LIVE_REFRESH_SECONDS:
        return 0
    if recent_attempt(db, _LIVE_SNAPSHOT_KEY, _LIVE_REFRESH_SECONDS / 3600):
        _last_live_refresh = now
        return 0
    _last_live_refresh = now
    record_attempt(db, _LIVE_SNAPSHOT_KEY, "ok")
    db.commit()
    updated = 0
    if settings.football_data_token:
        needs_scores = _unfinished_kicked_off(db, "football-data")
        fd_hours = (
            _LIVE_REFRESH_SECONDS / 3600 if needs_scores else _FD_IDLE_SECONDS / 3600
        )
        if not recent_attempt(db, _FD_LIVE_KEY, fd_hours):
            utc_now = datetime.now(timezone.utc)
            date_from = (utc_now - timedelta(days=1)).date().isoformat()
            date_to = (utc_now + timedelta(days=8)).date().isoformat()
            params = {
                "dateFrom": date_from,
                "dateTo": date_to,
                "competitions": COMPETITION_CODES,
            }
            payload = {}
            try:
                with httpx.Client(
                    timeout=8.0, headers={"X-Auth-Token": settings.football_data_token}
                ) as client:
                    response = client.get(
                        "https://api.football-data.org/v4/matches", params=params
                    )
                    if response.status_code != 200:
                        response = client.get("https://api.football-data.org/v4/matches")
                    if response.status_code == 200:
                        payload = response.json()
            except Exception:
                payload = {}

            for code, (competition_id, name) in COMPETITIONS.items():
                _ensure_competition(db, competition_id, name)
            db.flush()

            teams: dict[str, Team] = {}
            for item in payload.get("matches", []):
                competition_id = _competition_id_from_item(item)
                if not competition_id:
                    continue
                if _upsert_match(db, teams, item, competition_id):
                    updated += 1
            record_attempt(db, _FD_LIVE_KEY, "ok")
            db.commit()
    from app.services.apifootball import (
        ingest_api_football_fixtures,
        ingest_pending_campaign_fixtures,
    )

    updated += ingest_pending_campaign_fixtures(db)
    updated += ingest_api_football_fixtures(db)
    return updated
