"""Bounded, resumable historical statistics sync using verified fixture mappings."""

import math
from datetime import timedelta

import httpx
from sqlalchemy import func

from app.config import settings
from app.models import (
    LIVE_PROVIDERS,
    IngestionAttempt,
    Match,
    MatchStat,
    ProviderFixture,
    StatObservation,
    StatPayload,
)
from app.services.apifootball import _headers, register_fixture, resolve_fixture
from app.services.evidence import now_utc, utc
from app.services.http_cache import cached_client

SCHEMA_VERSION = 2

STAT_NAMES = {
    "Shots off Goal": "shots_off_target",
    "Blocked Shots": "shots_blocked",
    "Shots insidebox": "shots_inside_box",
    "Shots outsidebox": "shots_outside_box",
    "Ball Possession": "possession",
    "Total passes": "passes",
    "Passes accurate": "passes_completed",
    "Passes %": "pass_accuracy",
    "Fouls": "fouls",
    "Offsides": "offsides",
    "Yellow Cards": "yellow_cards",
    "Red Cards": "red_cards",
    "Goalkeeper Saves": "saves",
    "Free Kicks": "free_kicks",
    "Total Shots": "shots",
    "Shots on Goal": "shots_on_target",
    "Corner Kicks": "corners",
    "Goal Kicks": "goal_kicks",
    "expected_goals": "xg",
}


def parse_statistics(payload):
    values = {}
    for item in payload:
        key = STAT_NAMES.get(item.get("type"))
        if not key or item.get("value") is None:
            continue
        try:
            if isinstance(item["value"], bool):
                continue
            value = float(str(item["value"]).rstrip("%"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value) or value < 0:
            continue
        if key in {"possession", "pass_accuracy"}:
            if value <= 100:
                values[key] = value / 100
        elif key == "xg" or value.is_integer():
            values[key] = value
    if "pass_accuracy" not in values and values.get("passes", 0) > 0:
        completed = values.get("passes_completed")
        if completed is not None and completed <= values["passes"]:
            values["pass_accuracy"] = completed / values["passes"]
    return values


def store_statistics(db, mapping, payload, at=None):
    at = at or now_utc()
    if not payload:
        return 0
    match = db.get(Match, mapping.match_id)
    team_map = {
        mapping.home_id: match.home_team_id,
        mapping.away_id: match.away_team_id,
    }
    coverage = {}
    for team in payload:
        team_id = team_map.get(str((team.get("team") or {}).get("id")))
        if team_id:
            fields = parse_statistics(team.get("statistics") or [])
            coverage[team_id] = {
                "available": sorted(fields),
                "missing": sorted(set(STAT_NAMES.values()) - set(fields)),
            }
    latest = (
        db.query(StatPayload)
        .filter_by(match_id=match.id)
        .order_by(StatPayload.id.desc())
        .first()
    )
    if (
        not latest
        or latest.payload != payload
        or latest.schema_version != SCHEMA_VERSION
    ):
        db.add(
            StatPayload(
                match_id=match.id,
                captured_at=at,
                schema_version=SCHEMA_VERSION,
                payload=payload,
                coverage=coverage,
            )
        )
    count = 0
    for team in payload:
        team_id = team_map.get(str((team.get("team") or {}).get("id")))
        if not team_id:
            continue
        values = parse_statistics(team.get("statistics") or [])
        if not values:
            continue
        previous = (
            db.query(StatObservation)
            .filter_by(match_id=match.id, team_id=team_id, source="api-football")
            .order_by(StatObservation.id.desc())
            .first()
        )
        if previous and previous.values == values:
            continue
        db.add(
            StatObservation(
                match_id=match.id,
                team_id=team_id,
                available_at=at,
                source="api-football",
                period="regular_time",
                values=values,
                is_demo=False,
            )
        )
        projection = (
            db.query(MatchStat).filter_by(match_id=match.id, team_id=team_id).first()
        )
        if not projection:
            projection = MatchStat(match_id=match.id, team_id=team_id)
            db.add(projection)
        for field in ("shots", "shots_on_target", "corners"):
            setattr(projection, field, values.get(field))
        count += 1
    db.flush()
    return count


def ingest_statistics(db, limit=None, match_ids=None, max_requests=None, force=False):
    # Provider failures stop this batch only. Each finished match keeps its own
    # retry key; other fixtures must not wait on a global provider lock.
    if not settings.api_football_key:
        return {"written": 0, "reason": "api_football_key_missing"}
    limit = min(max(1, limit or settings.stats_sync_limit), 200)
    matches = (
        db.query(Match)
        .filter(
            Match.provider.in_(LIVE_PROVIDERS),
            Match.status == "finished",
            Match.kickoff_utc
            >= now_utc() - timedelta(days=settings.prediction_history_days),
        )
        .order_by(Match.kickoff_utc.desc())
        .all()
    )
    if match_ids is not None:
        order = {mid: i for i, mid in enumerate(match_ids)}
        matches = sorted(
            (m for m in matches if m.id in order), key=lambda m: order[m.id]
        )
    complete = {
        row.match_id
        for row in db.query(StatPayload).filter(
            StatPayload.schema_version == SCHEMA_VERSION,
            StatPayload.captured_at > now_utc() - timedelta(days=7),
        )
        if len(row.coverage) == 2
    }
    # Final statistics for a played match never change: both sides already stored
    # means there is nothing to buy.
    candidate_ids = [m.id for m in matches]
    for start in range(0, len(candidate_ids), 500):
        complete |= {
            row[0]
            for row in db.query(StatObservation.match_id)
            .filter(StatObservation.match_id.in_(candidate_ids[start : start + 500]))
            .group_by(StatObservation.match_id)
            .having(func.count(func.distinct(StatObservation.team_id)) >= 2)
            .all()
        }
    recent_attempts = {
        attempt.key: attempt
        for attempt in db.query(IngestionAttempt).filter(
            IngestionAttempt.attempted_at > now_utc() - timedelta(hours=24)
        )
    }

    def blocked(match_id: str) -> bool:
        if force:
            return False
        attempt = recent_attempts.get(f"stats-v{SCHEMA_VERSION}:" + match_id)
        if not attempt:
            return False
        # Targeted fixture refreshes retry mapping misses: the provider often has
        # the stats, and a better name match should be allowed to populate the DB.
        if match_ids is not None and attempt.outcome == "unmapped_or_unsupported":
            return False
        return True

    queue = [m for m in matches if m.id not in complete and not blocked(m.id)][:limit]
    days = {}
    written = 0
    requested = 0
    skipped = 0
    reason = None

    class ProviderUnavailable(Exception):
        pass

    def fetch(client, path, params):
        nonlocal requested, reason
        requested += 1
        try:
            response = client.get(path, params=params)
            response.raise_for_status()
            data = response.json()
            if (
                not isinstance(data, dict)
                or data.get("errors")
                or not isinstance(data.get("response"), list)
            ):
                reason = "provider_rejected_request"
                raise ProviderUnavailable()
            return data["response"]
        except (httpx.HTTPError, ValueError):
            reason = "provider_request_failed"
            raise ProviderUnavailable()

    attempted = 0
    with cached_client(
        db, base_url=settings.api_football_base, headers=_headers(), timeout=15
    ) as client:
        for match in queue:
            day = utc(match.kickoff_utc).date().isoformat()
            existing_mapping = (
                db.query(ProviderFixture)
                .filter_by(match_id=match.id, provider="api-football")
                .first()
            )
            needed = 1 if existing_mapping or day in days else 2
            if max_requests is not None and requested + needed > max_requests:
                break
            attempted += 1
            attempt = db.get(IngestionAttempt, f"stats-v{SCHEMA_VERSION}:" + match.id)
            if not attempt:
                attempt = IngestionAttempt(key=f"stats-v{SCHEMA_VERSION}:" + match.id)
                db.add(attempt)
            attempt.attempted_at = now_utc()
            attempt.outcome = "unmapped_or_unsupported"
            day = utc(match.kickoff_utc).date().isoformat()
            if existing_mapping:
                mapping = existing_mapping
            else:
                if day not in days:
                    try:
                        days[day] = fetch(client, "/fixtures", {"date": day})
                    except ProviderUnavailable:
                        attempt.outcome = reason
                        db.commit()
                        break
                fixture = None
                for item in days[day]:
                    info = item.get("fixture") or {}
                    # FT excludes AET/PEN stats that may include extra time.
                    if (info.get("status") or {}).get("short") != "FT":
                        continue
                    if resolve_fixture(db, [match], item):
                        if fixture is not None:
                            fixture = None
                            break
                        fixture = item
                if not fixture:
                    skipped += 1
                    continue
                mapping = register_fixture(db, match, fixture)
                if not mapping:
                    skipped += 1
                    continue
            try:
                payload = fetch(
                    client, "/fixtures/statistics", {"fixture": mapping.fixture_id}
                )
            except ProviderUnavailable:
                attempt.outcome = reason
                db.commit()
                break
            imported = store_statistics(db, mapping, payload)
            written += imported
            attempt.outcome = "stored" if payload else "no_statistics"
            db.commit()
    db.commit()
    return {
        "reason": reason,
        "written": written,
        "requests": requested,
        "unmapped_or_unsupported": skipped,
        "attempted": attempted,
        "retry_after_seconds": 24 * 3600 if reason else None,
    }
