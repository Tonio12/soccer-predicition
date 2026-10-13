"""Statistics backfill queue: scope, order and what it leaves alone."""

from datetime import timedelta

from app.models import Competition, Match, StatisticsJob, StatObservation, Team
from app.services.evidence import now_utc
from app.services.statistics_worker import TOP_FLIGHT, enqueue_backfill


def add_match(db, mid, competition, days_ago, status="finished"):
    if not db.get(Competition, competition):
        db.add(Competition(id=competition, name=competition, provider="api-football"))
    for team in ("h", "a"):
        if not db.get(Team, team):
            db.add(Team(id=team, name=team))
    db.flush()
    kickoff = now_utc() - timedelta(days=days_ago)
    db.add(Match(id=mid, competition_id=competition, home_team_id="h", away_team_id="a",
                 kickoff_utc=kickoff, status=status, updated_at=kickoff, provider="api-football"))
    db.flush()


def test_backfill_is_limited_to_top_flight_leagues(db):
    add_match(db, "epl-1", "epl", 30)
    add_match(db, "champ-1", "championship", 30)
    add_match(db, "cup-1", "facup", 30)
    add_match(db, "ucl-1", "ucl", 30)
    add_match(db, "intl-1", "intl-10", 30)
    db.commit()
    enqueue_backfill(db, TOP_FLIGHT)
    assert {j.match_id for j in db.query(StatisticsJob)} == {"epl-1"}


def test_recent_matches_go_first_and_priority_stays_below_the_skip_line(db):
    add_match(db, "new", "laliga", 20)
    add_match(db, "old", "laliga", 800)
    add_match(db, "beyond-history", "laliga", 1500)
    db.commit()
    counts = enqueue_backfill(db, TOP_FLIGHT)
    jobs = {j.match_id: j.priority for j in db.query(StatisticsJob)}
    assert counts == {"recent": 1, "older": 1}
    assert jobs == {"new": 20, "old": 30}
    assert all(p < 100 for p in jobs.values())


def test_matches_with_statistics_and_unfinished_matches_are_skipped(db):
    add_match(db, "done", "epl", 10)
    add_match(db, "future", "epl", -2, status="scheduled")
    add_match(db, "have", "epl", 10)
    db.add(StatObservation(match_id="have", team_id="h", available_at=now_utc(),
                           source="x", period="full", values={"corners": 5}, is_demo=False))
    db.commit()
    enqueue_backfill(db, TOP_FLIGHT)
    assert {j.match_id for j in db.query(StatisticsJob)} == {"done"}


def test_existing_live_jobs_are_never_pushed_back(db):
    add_match(db, "live", "epl", 5)
    db.add(StatisticsJob(match_id="live", priority=0, next_attempt=now_utc()))
    db.commit()
    enqueue_backfill(db, TOP_FLIGHT)
    assert db.get(StatisticsJob, "live").priority == 0


def test_stored_matches_are_not_requested_again(db, monkeypatch):
    from app.services import statistics_feed as feed

    add_match(db, "have", "epl", 10)
    for team in ("h", "a"):
        db.add(StatObservation(match_id="have", team_id=team, available_at=now_utc(),
                               source="x", period="full", values={"corners": 5}, is_demo=False))
    db.commit()
    monkeypatch.setattr("app.config.settings.api_football_key", "test")
    class NoCalls:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def get(self, *args, **kwargs):
            raise AssertionError("statistics requested for a stored match")

    monkeypatch.setattr(feed, "cached_client", lambda *a, **k: NoCalls())
    result = feed.ingest_statistics(db, match_ids=["have"], max_requests=10)
    assert result["requests"] == 0
