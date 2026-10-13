"""Persistent, quota-bounded statistics queue shared by API and worker."""

import time
from datetime import timedelta

import httpx
from sqlalchemy import func, text

from app.config import settings
from app.models import LIVE_PROVIDERS, Match, StatisticsJob, StatPayload
from app.services.evidence import now_utc, utc
from app.services.match_data import upcoming_team_history_ids
from app.services.statistics_feed import SCHEMA_VERSION, ingest_statistics


# Top-flight domestic leagues only: no second tiers, cups or international sides.
TOP_FLIGHT = (
    "epl", "laliga", "seriea", "bundesliga", "ligue1",
    "eredivisie", "primeira", "brasileirao", "jupiler",
)


def enqueue_statistics(db, match_ids, priority=10):
    for mid in match_ids:
        job = db.get(StatisticsJob, mid)
        if job is None:
            db.add(
                StatisticsJob(match_id=mid, priority=priority, next_attempt=now_utc())
            )
        elif job.priority > priority:
            job.priority = priority
        db.flush()
    db.commit()
    return len(match_ids)


def enqueue_backfill(db, competitions, recent_days=400):
    """Queue finished matches without statistics, newest first, behind the live queue.

    Matches inside `recent_days` get `statistics_backfill_priority`; older ones in the
    history window the models use get 10 more. Existing jobs are only ever moved to an
    earlier slot, never later, and a match with stored observations is skipped.
    """
    from app.models import StatObservation

    at = now_utc()
    base = settings.statistics_backfill_priority
    rows = (
        db.query(Match.id, Match.kickoff_utc)
        .filter(
            Match.competition_id.in_(list(competitions)),
            Match.status == "finished",
            Match.provider.in_(LIVE_PROVIDERS),
            Match.kickoff_utc >= at - timedelta(days=settings.prediction_history_days),
            ~db.query(StatObservation.id)
            .filter(StatObservation.match_id == Match.id)
            .exists(),
        )
        .all()
    )
    counts = {"recent": 0, "older": 0}
    for match_id, kickoff in rows:
        recent = utc(kickoff) >= at - timedelta(days=recent_days)
        priority = base if recent else base + 10
        counts["recent" if recent else "older"] += 1
        job = db.get(StatisticsJob, match_id)
        if job is None:
            db.add(StatisticsJob(match_id=match_id, priority=priority, next_attempt=at))
        elif job.priority > priority and job.priority >= 100:
            job.priority = priority
    db.commit()
    return counts


def enqueue_history(db):
    # Automatic collection stays on currently scheduled fixtures and those teams'
    # recent matches. A full-league backfill is an explicit operator --all job.
    targets = upcoming_team_history_ids(db, horizon_days=7, per_team=20)
    return enqueue_statistics(db, targets["match_ids"], 0)


def run_batch(db, max_requests=100):
    # Status requests contain account information; expose only plan/quota.
    with httpx.Client(
        base_url=settings.api_football_base,
        headers={"x-apisports-key": settings.api_football_key},
        timeout=15,
    ) as client:
        response = client.get("/status")
        response.raise_for_status()
        payload = response.json()
    if payload.get("errors"):
        return {"reason": "provider_status_unavailable", "written": 0}
    status = payload.get("response", {})
    quota = status.get("requests", {})
    if not quota.get("limit_day"):
        return {"reason": "provider_quota_unavailable", "written": 0}
    remaining = min(
        settings.statistics_daily_budget, quota["limit_day"] - 50
    ) - quota.get("current", 0)
    if remaining < 2:
        return {"reason": "daily_budget_reserved", "written": 0}
    at = now_utc()
    allowed = [
        c.strip()
        for c in settings.statistics_worker_competitions.split(",")
        if c.strip()
    ]
    query = db.query(StatisticsJob).filter(
        StatisticsJob.next_attempt <= at,
        StatisticsJob.priority < 100,
    )
    if allowed:
        query = query.join(Match, Match.id == StatisticsJob.match_id).filter(
            Match.competition_id.in_(allowed)
        )
    jobs = (
        query
        .order_by(
            StatisticsJob.priority, StatisticsJob.attempts, StatisticsJob.match_id
        )
        .limit(100)
        .all()
    )
    if not jobs:
        return {"reason": "queue_idle", "written": 0}
    # A plan upgrade can clear a leftover global diagnostics row; live ingest no
    # longer gates on that key.
    from app.models import IngestionAttempt

    cooldown = db.get(IngestionAttempt, "statistics:provider")
    if (
        cooldown
        and cooldown.outcome == "provider_rejected_request"
        and status.get("subscription", {}).get("plan") != "Free"
    ):
        cooldown.attempted_at = at - timedelta(hours=2)
        cooldown.outcome = "paid_plan_recheck"
        db.commit()
    result = ingest_statistics(
        db,
        limit=len(jobs),
        match_ids=[j.match_id for j in jobs],
        max_requests=min(max_requests, remaining),
    )
    from app.models import StatObservation

    stored_both = {
        row[0]
        for row in db.query(StatObservation.match_id)
        .filter(StatObservation.match_id.in_([j.match_id for j in jobs]))
        .group_by(StatObservation.match_id)
        .having(func.count(func.distinct(StatObservation.team_id)) >= 2)
        .all()
    }
    for job in jobs:
        if job.match_id in stored_both:
            job.state = "collected"
            job.outcome = "statistics_stored"
            job.next_attempt = at + timedelta(days=settings.statistics_no_data_retry_days)
            continue
        evidence = (
            db.query(StatPayload)
            .filter_by(match_id=job.match_id, schema_version=SCHEMA_VERSION)
            .order_by(StatPayload.id.desc())
            .first()
        )
        attempt = db.get(IngestionAttempt, f"stats-v{SCHEMA_VERSION}:" + job.match_id)
        if evidence and len(evidence.coverage) == 2:
            job.state = "collected"
            job.outcome = "complete_or_provider_missing_fields"
            job.next_attempt = max(
                at + timedelta(minutes=1), utc(evidence.captured_at) + timedelta(days=7)
            )
        elif attempt and utc(attempt.attempted_at) >= at:
            job.attempts += 1
            job.state = "retry"
            job.outcome = attempt.outcome
            # The provider's answer for a played match does not change, so a miss
            # waits a long time; transient failures retry after a day.
            no_data = attempt.outcome in ("no_statistics", "unmapped_or_unsupported")
            job.next_attempt = at + (
                timedelta(days=settings.statistics_no_data_retry_days)
                if no_data
                else timedelta(hours=24)
            )
    db.commit()
    return {
        "plan": status.get("subscription", {}).get("plan"),
        "remaining_budget": remaining,
        **result,
    }


def _rate(count, total):
    return round(count / total, 4) if total else None


def _field_bucket(competition):
    from app.services.statistics_feed import STAT_NAMES

    return {
        field: {"both_teams": 0, "one_team": 0, "none": 0, "rate": None}
        for field in ("goals", *sorted(set(STAT_NAMES.values())))
    }


def coverage_report(db):
    """Finished-match field coverage. Two-team payloads are not field completeness."""
    from app.models import StatisticsJob
    from app.services.statistics_feed import STAT_NAMES

    at = now_utc()
    fields = ("goals", *sorted(set(STAT_NAMES.values())))
    finished = (
        db.query(Match)
        .filter(
            Match.provider.in_(LIVE_PROVIDERS),
            Match.status == "finished",
            Match.kickoff_utc < at,
            Match.kickoff_utc > at - timedelta(days=1095),
        )
        .all()
    )
    latest = {}
    for row in db.query(StatPayload).order_by(StatPayload.id):
        latest[row.match_id] = row
    competitions = {}
    totals = {
        "finished_matches": 0,
        "payloads": 0,
        "two_team_payloads": 0,
        "fields": _field_bucket(None),
    }

    def ensure(competition_id):
        return competitions.setdefault(
            competition_id,
            {
                "finished_matches": 0,
                "payloads": 0,
                "two_team_payloads": 0,
                "fields": _field_bucket(competition_id),
            },
        )

    for match in finished:
        group = ensure(match.competition_id)
        group["finished_matches"] += 1
        totals["finished_matches"] += 1
        payload = latest.get(match.id)
        teams = list((payload.coverage or {}).values()) if payload else []
        if payload:
            group["payloads"] += 1
            totals["payloads"] += 1
        if len(teams) == 2:
            group["two_team_payloads"] += 1
            totals["two_team_payloads"] += 1
        present = {
            field: sum(field in (team.get("available") or []) for team in teams)
            for field in fields
            if field != "goals"
        }
        present["goals"] = 2 if match.home_score is not None and match.away_score is not None else 0
        for field in fields:
            count = present.get(field, 0)
            key = "both_teams" if count == 2 else "one_team" if count == 1 else "none"
            group["fields"][field][key] += 1
            totals["fields"][field][key] += 1

    for group in (totals, *competitions.values()):
        for field, bucket in group["fields"].items():
            bucket["rate"] = _rate(bucket["both_teams"], group["finished_matches"])

    queue = {}
    for job in db.query(StatisticsJob).all():
        queue[job.state] = queue.get(job.state, 0) + 1
    return {
        "matches": totals["payloads"],
        "finished_matches": totals["finished_matches"],
        "payloads": totals["payloads"],
        "two_team_payloads": totals["two_team_payloads"],
        "two_team_rate": _rate(totals["two_team_payloads"], totals["finished_matches"]),
        "fields": totals["fields"],
        "queue": queue,
        "competitions": competitions,
        "note": "Two-team payloads are not field-level completeness. Missing fields stay missing.",
    }


def main():
    import argparse
    import json

    from app.db import SessionLocal, engine
    from app.migrations import initialize_schema

    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--max-requests", type=int, default=100)
    parser.add_argument(
        "--top-flight",
        action="store_true",
        help="Backfill top-flight domestic leagues only and ignore other queued jobs.",
    )
    parser.add_argument(
        "--max-batches", type=int, default=0, help="Stop after this many batches (0 = run on)."
    )
    args = parser.parse_args()
    if args.top_flight:
        settings.statistics_worker_competitions = ",".join(TOP_FLIGHT)
    initialize_schema(engine)
    # Dedicated connection holds the advisory lock across batch commits.
    with engine.connect() as lock:
        if (
            engine.dialect.name == "postgresql"
            and not lock.execute(text("SELECT pg_try_advisory_lock(7129401)")).scalar()
        ):
            raise SystemExit("Statistics worker already running")
        last_refresh = 0
        batches = 0
        if args.top_flight:
            with SessionLocal() as db:
                print(json.dumps({"backfill_queued": enqueue_backfill(db, TOP_FLIGHT)}), flush=True)
        while True:
            try:
                with SessionLocal() as db:
                    if not args.top_flight:
                        enqueue_history(db)
                    result = run_batch(db, args.max_requests)
                    if (
                        result.get("written", 0)
                        or time.monotonic() - last_refresh > 1200
                    ):
                        from app.services.poisson import refresh_predictions

                        result["forecasts"] = refresh_predictions(db)
                        last_refresh = time.monotonic()
                    print(json.dumps(result), flush=True)
            except httpx.HTTPError:
                print(json.dumps({"reason": "provider_connection_failed"}), flush=True)
            batches += 1
            if args.once or (args.max_batches and batches >= args.max_batches):
                break
            time.sleep(60)


if __name__ == "__main__":
    main()
