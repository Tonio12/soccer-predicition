"""Injuries and lineups from API-Football, stored with their real availability time.

Calls go through the response cache: injuries are refreshed at most every six hours
per batch of fixtures, and a published lineup is final and never fetched again. Nothing
here feeds the served forecast; `availability_feature` is an input for an ablation that
cannot be validated until enough fixtures have pre-kickoff history.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    FeatureObservation,
    FixtureLineup,
    Match,
    PlayerInjury,
    ProviderFixture,
)
from app.services.apifootball import _headers, api_football_available
from app.services.evidence import now_utc, utc
from app.services.http_cache import cached_client

INJURY_BATCH = 20
INJURY_HORIZON_DAYS = 3
LINEUP_WINDOW_MINUTES = 90
OUT_KIND = "Missing Fixture"
# A count-based score saturates here: five or more first-choice absences is "very bad".
SATURATION = 5
SOURCE = "api-football-injuries"
VALIDATION_FIXTURES = 300


def _upcoming(db: Session, at: datetime, start: timedelta, end: timedelta):
    return (
        db.query(ProviderFixture, Match)
        .join(Match, Match.id == ProviderFixture.match_id)
        .filter(
            ProviderFixture.provider == "api-football",
            Match.status == "scheduled",
            Match.kickoff_utc > at + start,
            Match.kickoff_utc <= at + end,
        )
        .order_by(Match.kickoff_utc)
        .all()
    )


def _client(db: Session):
    return cached_client(
        db, base_url=settings.api_football_base, headers=_headers(), timeout=15
    )


def collect_injuries(db: Session, at: datetime | None = None) -> int:
    """One call per 20 upcoming fixtures. Returns rows written or refreshed."""
    at = at or now_utc()
    if not settings.api_football_key or not api_football_available():
        return 0
    fixtures = _upcoming(db, at, timedelta(0), timedelta(days=INJURY_HORIZON_DAYS))
    by_fixture = {pf.fixture_id: match.id for pf, match in fixtures}
    ids = list(by_fixture)
    written = 0
    with _client(db) as client:
        for offset in range(0, len(ids), INJURY_BATCH):
            batch = ids[offset : offset + INJURY_BATCH]
            response = client.get("/injuries", params={"ids": "-".join(batch)})
            if getattr(response, "status_code", 200) != 200:
                break
            rows = (response.json() or {}).get("response")
            if not isinstance(rows, list):
                continue
            for item in rows:
                fixture = str(((item.get("fixture") or {}).get("id")) or "")
                player = item.get("player") or {}
                team = item.get("team") or {}
                if fixture not in by_fixture or player.get("id") is None or team.get("id") is None:
                    continue
                existing = (
                    db.query(PlayerInjury)
                    .filter_by(fixture_id=fixture, player_id=str(player["id"]))
                    .first()
                )
                if existing:
                    existing.kind = player.get("type")
                    existing.reason = player.get("reason")
                    existing.last_seen_at = at
                else:
                    db.add(
                        PlayerInjury(
                            fixture_id=fixture,
                            match_id=by_fixture[fixture],
                            team_api_id=str(team["id"]),
                            player_id=str(player["id"]),
                            player_name=player.get("name"),
                            kind=player.get("type"),
                            reason=player.get("reason"),
                            provider_ts=(item.get("fixture") or {}).get("timestamp"),
                            first_seen_at=at,
                            last_seen_at=at,
                        )
                    )
                written += 1
    db.commit()
    return written


def collect_lineups(db: Session, at: datetime | None = None) -> int:
    """Lineups for fixtures about to start, once published; each fixture is stored once."""
    at = at or now_utc()
    if not settings.api_football_key or not api_football_available():
        return 0
    stored = 0
    with _client(db) as client:
        for pf, match in _upcoming(db, at, timedelta(0), timedelta(minutes=LINEUP_WINDOW_MINUTES)):
            if db.query(FixtureLineup.id).filter_by(fixture_id=pf.fixture_id).first():
                continue
            response = client.get("/fixtures/lineups", params={"fixture": pf.fixture_id})
            if getattr(response, "status_code", 200) != 200:
                break
            rows = (response.json() or {}).get("response")
            if not isinstance(rows, list) or not rows:
                continue
            for side in rows:
                team = (side.get("team") or {}).get("id")
                if team is None:
                    continue
                for role, key in (("start", "startXI"), ("sub", "substitutes")):
                    for entry in side.get(key) or []:
                        player = entry.get("player") or {}
                        if player.get("id") is None:
                            continue
                        db.add(
                            FixtureLineup(
                                fixture_id=pf.fixture_id,
                                match_id=match.id,
                                team_api_id=str(team),
                                player_id=str(player["id"]),
                                player_name=player.get("name"),
                                role=role,
                                position=player.get("pos"),
                                formation=side.get("formation"),
                                available_at=at,
                            )
                        )
                        stored += 1
    db.commit()
    return stored


def availability_feature(db: Session, match: Match, at: datetime) -> dict | None:
    """Missing-players score known at `at`, or None when nothing was observed in time.

    Only entries first seen at or before `at`, and before kickoff, count. Player
    importance needs per-player minutes or goal involvement, which this database does
    not hold, so the score is a count of players listed as missing the fixture.
    """
    at = utc(at)
    if at >= utc(match.kickoff_utc):
        return None
    mapping = (
        db.query(ProviderFixture)
        .filter_by(provider="api-football", match_id=match.id)
        .first()
    )
    if not mapping:
        return None
    rows = (
        db.query(PlayerInjury)
        .filter(PlayerInjury.fixture_id == mapping.fixture_id, PlayerInjury.first_seen_at <= at)
        .all()
    )
    if not rows:
        return None
    out = {mapping.home_id: 0, mapping.away_id: 0}
    doubtful = 0
    for row in rows:
        if row.kind == OUT_KIND and row.team_api_id in out:
            out[row.team_api_id] += 1
        else:
            doubtful += 1
    home, away = out[mapping.home_id], out[mapping.away_id]
    delta = max(-1.0, min(1.0, (away - home) / SATURATION))
    return {
        "lineup_delta": delta,
        "basis": "count_of_missing_players",
        "home_out": home,
        "away_out": away,
        "questionable_ignored": doubtful,
    }


def record_availability_features(db: Session, at: datetime | None = None) -> int:
    """Append a FeatureObservation when the score for an upcoming match changed."""
    at = at or now_utc()
    written = 0
    for _, match in _upcoming(db, at, timedelta(0), timedelta(days=INJURY_HORIZON_DAYS)):
        values = availability_feature(db, match, at)
        if values is None:
            continue
        latest = (
            db.query(FeatureObservation)
            .filter_by(match_id=match.id, source=SOURCE)
            .order_by(FeatureObservation.id.desc())
            .first()
        )
        if latest and latest.values == values:
            continue
        db.add(FeatureObservation(match_id=match.id, available_at=at, source=SOURCE, values=values))
        written += 1
    db.commit()
    return written


def collect_availability(db: Session) -> dict:
    injuries = collect_injuries(db)
    lineups = collect_lineups(db)
    return {
        "injuries": injuries,
        "lineups": lineups,
        "features": record_availability_features(db),
    }


def history_coverage(db: Session, at: datetime | None = None) -> dict:
    """Finished fixtures with a pre-kickoff injury observation, and when 300 is reached."""
    at = at or now_utc()
    rows = (
        db.query(Match.id, Match.kickoff_utc, PlayerInjury.first_seen_at)
        .join(PlayerInjury, PlayerInjury.match_id == Match.id)
        .filter(Match.status == "finished")
        .all()
    )
    usable = {mid for mid, kickoff, seen in rows if utc(seen) < utc(kickoff)}
    first = (
        db.query(PlayerInjury.first_seen_at).order_by(PlayerInjury.first_seen_at).first()
    )
    n = len(usable)
    eta = None
    if first and n:
        days = max((at - utc(first[0])).total_seconds() / 86400, 1.0)
        rate = n / days
        eta = (at + timedelta(days=(VALIDATION_FIXTURES - n) / rate)).date().isoformat() if n < VALIDATION_FIXTURES else at.date().isoformat()
    return {
        "fixtures_with_history": n,
        "needed": VALIDATION_FIXTURES,
        "collecting_since": utc(first[0]).isoformat() if first else None,
        "estimated_date": eta,
        "validated": n >= VALIDATION_FIXTURES,
    }
