"""Collect evidence for upcoming teams before generating forecasts.

Provider calls are bounded and failures retain cached evidence. Observation times
remain collection times; fetching history does not manufacture backtest evidence.
"""

import logging
from datetime import datetime, timedelta
from threading import Lock

import httpx

from app.config import settings
from app.models import IngestionAttempt, LIVE_PROVIDERS, Match
from app.services.evidence import now_utc, utc

logger = logging.getLogger(__name__)
_collection_lock = Lock()


def recent_attempt(db, key, hours):
    row = db.get(IngestionAttempt, key)
    return bool(row and utc(row.attempted_at) > now_utc() - timedelta(hours=hours))


def record_attempt(db, key, outcome):
    row = db.get(IngestionAttempt, key)
    if row is None:
        row = IngestionAttempt(key=key)
        db.add(row)
    row.attempted_at = now_utc()
    row.outcome = outcome
    db.flush()


def upcoming_fixtures(db, match_ids=None, horizon_days=14):
    at = now_utc()
    query = db.query(Match).filter(
        Match.provider.in_(LIVE_PROVIDERS),
        Match.status == "scheduled",
        Match.kickoff_utc > at,
        Match.kickoff_utc <= at + timedelta(days=horizon_days),
    )
    if match_ids is not None:
        query = query.filter(Match.id.in_(match_ids))
    return query.order_by(Match.kickoff_utc, Match.id).all()


def upcoming_team_history_ids(db, match_ids=None, horizon_days=14, per_team=None):
    """Finished matches used as inputs for currently scheduled fixtures only."""
    at = now_utc()
    upcoming = upcoming_fixtures(db, match_ids, horizon_days)
    teams = list(
        dict.fromkeys(
            team
            for match in upcoming
            for team in (match.home_team_id, match.away_team_id)
        )
    )
    limit = per_team or settings.team_history_matches
    histories = []
    for team in teams:
        histories.append(
            db.query(Match)
            .filter(
                Match.provider.in_(LIVE_PROVIDERS),
                Match.status == "finished",
                Match.kickoff_utc < at,
                Match.kickoff_utc >= at - timedelta(days=365),
                (Match.home_team_id == team) | (Match.away_team_id == team),
            )
            .order_by(Match.kickoff_utc.desc())
            .limit(limit)
            .all()
        )
    # Round-robin teams so one club cannot consume the whole request budget.
    ids = list(
        dict.fromkeys(
            history[index].id
            for index in range(limit)
            for history in histories
            if index < len(history)
        )
    )
    return {"upcoming": upcoming, "teams": teams, "match_ids": ids}


def collect_match_data(db, match_ids=None):
    # Import here: ingestion also uses the prediction service.
    from app.services.ingest import (
        COMPETITIONS,
        _competition_id_from_item,
        _ensure_competition,
        _upsert_match,
    )
    from app.services.statistics_feed import ingest_statistics

    if not _collection_lock.acquire(blocking=False):
        return {"reason": "collection_in_progress", "history_written": 0}
    try:
        at = now_utc()
        upcoming = upcoming_fixtures(db, match_ids)
        teams = list(
            dict.fromkeys(
                team
                for match in upcoming
                for team in (match.home_team_id, match.away_team_id)
            )
        )
        report = {
            "matches": len(upcoming),
            "teams": len(teams),
            "history_requests": 0,
            "history_written": 0,
            "history_reason": None,
        }
        names = {value[0]: value[1] for value in COMPETITIONS.values()}
        if not settings.football_data_token:
            report["history_reason"] = "football_data_token_missing"
        else:
            with httpx.Client(
                timeout=5, headers={"X-Auth-Token": settings.football_data_token}
            ) as client:
                for team in teams:
                    if (
                        report["history_requests"]
                        >= settings.team_history_request_limit
                    ):
                        break
                    if not team.startswith("fd-") or not team[3:].isdigit():
                        continue
                    key = "team-history:" + team
                    if recent_attempt(db, key, settings.team_history_refresh_hours):
                        continue
                    report["history_requests"] += 1
                    try:
                        response = client.get(
                            f"https://api.football-data.org/v4/teams/{team[3:]}/matches",
                            params={
                                "status": "FINISHED",
                                "limit": 100,
                                "dateFrom": (at - timedelta(days=365))
                                .date()
                                .isoformat(),
                                "dateTo": (at + timedelta(days=1)).date().isoformat(),
                            },
                        )
                        response.raise_for_status()
                        payload = response.json()
                        if not isinstance(payload, dict) or not isinstance(
                            payload.get("matches"), list
                        ):
                            raise TypeError("invalid_response")
                    except (httpx.HTTPError, ValueError, TypeError):
                        # Stop remaining history pulls for this fixture refresh only.
                        # Do not lock unrelated fixtures behind a global cooldown.
                        report["history_reason"] = "provider_request_failed"
                        record_attempt(db, key, "request_failed")
                        break
                    cache = {}
                    for item in payload["matches"]:
                        if (
                            not isinstance(item, dict)
                            or item.get("status") != "FINISHED"
                        ):
                            continue
                        participants = [
                            str((item.get(side) or {}).get("id"))
                            for side in ("homeTeam", "awayTeam")
                        ]
                        competition = _competition_id_from_item(item)
                        try:
                            kickoff = utc(
                                datetime.fromisoformat(
                                    item["utcDate"].replace("Z", "+00:00")
                                )
                            )
                        except (KeyError, ValueError, TypeError):
                            continue
                        if (
                            team[3:] not in participants
                            or not competition
                            or kickoff >= at
                        ):
                            continue
                        _ensure_competition(db, competition, names[competition])
                        report["history_written"] += int(
                            _upsert_match(db, cache, item, competition)
                        )
                    record_attempt(db, key, "checked")
        from app.services.apifootball import ingest_national_history

        report["national"] = ingest_national_history(db, upcoming)
        db.commit()
        ids = upcoming_team_history_ids(db, match_ids)["match_ids"]
        # Targeted fixture refreshes finish this sample before predicting.
        # Background enqueue is only for broad catalog sweeps.
        if match_ids is not None or not settings.statistics_background_enabled:
            report["statistics"] = ingest_statistics(
                db,
                limit=max(len(ids), settings.stats_sync_limit),
                match_ids=ids,
                max_requests=settings.team_statistics_request_limit,
            )
        else:
            from app.services.statistics_worker import enqueue_statistics

            report["statistics"] = {
                "queued": enqueue_statistics(db, ids),
                "written": 0,
            }
        db.info.pop("model_context", None)
        from app.services.h2h import sync_head_to_head

        report["head_to_head"] = sync_head_to_head(db, upcoming)
        db.info["match_data_collection"] = report
        logger.info("Match data collection: %s", report)
        return report
    finally:
        _collection_lock.release()
