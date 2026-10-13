"""Managed statistics backfill: budget reserve, no duplicate buying, progress and retraining."""

from datetime import timedelta

import pytest

from app.models import ApiCallLog, IngestionAttempt, StatisticsJob, StatObservation
from app.services import stats_scheduler as ss
from app.services.evidence import now_utc
from test_stats_backfill import add_match


def log_calls(db, n):
    for _ in range(n):
        db.add(ApiCallLog(provider="api-football", endpoint="/odds", status=200, requested_at=now_utc()))
    db.commit()


def test_statistics_stop_early_enough_to_leave_the_odds_reserve(db, monkeypatch):
    monkeypatch.setattr("app.config.settings.statistics_daily_budget", 1000)
    monkeypatch.setattr("app.config.settings.odds_reserve_calls", 300)
    assert ss.stats_budget_left(db) == 700
    log_calls(db, 690)
    assert ss.stats_budget_left(db) == 10
    log_calls(db, 50)
    assert ss.stats_budget_left(db) == 0


def test_a_pass_with_no_budget_buys_nothing(db, monkeypatch):
    monkeypatch.setattr("app.config.settings.api_football_key", "test")
    monkeypatch.setattr("app.config.settings.statistics_daily_budget", 100)
    monkeypatch.setattr("app.config.settings.odds_reserve_calls", 90)
    called = []
    monkeypatch.setattr(ss, "run_batch", lambda *a, **k: called.append(1) or {})
    assert ss.run_pass(db)["stopped"] == "daily_budget" and not called


def test_a_pass_queues_top_flight_matches_and_caps_the_batch(db, monkeypatch):
    monkeypatch.setattr("app.config.settings.api_football_key", "test")
    add_match(db, "e1", "epl", 5)
    add_match(db, "c1", "championship", 5)
    db.commit()
    seen = {}
    monkeypatch.setattr(ss, "run_batch", lambda d, max_requests=None: seen.update(max=max_requests) or {"written": 0})
    ss.run_pass(db)
    assert {j.match_id for j in db.query(StatisticsJob)} == {"e1"}
    assert seen["max"] == 100  # the configured batch size, below the budget left


def test_health_reports_progress_and_an_eta_from_the_real_budget(db, monkeypatch):
    monkeypatch.setattr("app.config.settings.statistics_daily_budget", 1300)
    monkeypatch.setattr("app.config.settings.odds_reserve_calls", 300)  # 1000 usable per day
    for i in range(4):
        add_match(db, f"e{i}", "epl", 10 + i)
    db.add(StatObservation(match_id="e0", team_id="h", available_at=now_utc(), source="x", period="full", values={"corners": 5}, is_demo=False))
    db.add_all([StatisticsJob(match_id=f"e{i}", priority=20, next_attempt=now_utc()) for i in (1, 2, 3)])
    db.commit()
    health = ss.stats_health(db)
    assert health["finishedMatches"] == 4 and health["withStatistics"] == 1
    assert health["queueLeft"] == 3 and health["estimatedDaysToFinish"] == pytest.approx(0.0, abs=0.1)
    assert health["budgetLeftForStatistics"] == 1000


def test_retraining_waits_until_enough_new_matches_then_runs_through_the_gate(db, monkeypatch):
    monkeypatch.setattr("app.config.settings.retrain_min_new_matches", 2)
    fitted, promoted = [], []

    class Artifact:
        id = "a1"
        metrics = {"validated_markets": ["corners_ou_9.5"]}

    monkeypatch.setattr("app.modeling.training.train_pooled", lambda d, family: fitted.append(family) or [Artifact()])
    monkeypatch.setattr("app.modeling.training.promote", lambda d, aid: promoted.append(aid))
    add_match(db, "m1", "epl", 5)
    db.add(StatObservation(match_id="m1", team_id="h", available_at=now_utc(), source="x", period="full", values={"corners": 5, "shots_on_target": 3}, is_demo=False))
    db.commit()
    assert ss.maybe_retrain(db)["corners"] == "waiting for more matches" and not fitted
    add_match(db, "m2", "epl", 6)
    add_match(db, "m3", "epl", 7)
    for mid in ("m2", "m3"):
        db.add(StatObservation(match_id=mid, team_id="a", available_at=now_utc(), source="x", period="full", values={"corners": 4, "shots_on_target": 2}, is_demo=False))
    db.commit()
    out = ss.maybe_retrain(db)
    assert "corners_ou_9.5" in out["corners"] and fitted == ["corners", "shots"] and promoted == ["a1", "a1"]
    # A second call right away does nothing: the marker records the coverage and time.
    fitted.clear()
    assert ss.maybe_retrain(db)["corners"] == "waiting for more matches" and not fitted
