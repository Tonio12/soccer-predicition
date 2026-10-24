"""Scheduled price refresh: tiers, budget stop, survival and the staleness flag."""

from datetime import timedelta

import httpx
import pytest

from app.models import ApiCallLog, OddsRefreshRun, OddsSnapshot
from app.services import odds_refresher as orf
from app.services.evidence import now_utc
from app.services.http_cache import cached_client
from test_model_engine import fixture, prices


def test_tiers_follow_kickoff_proximity():
    assert orf.refresh_interval_minutes(2) == 15
    assert orf.refresh_interval_minutes(12) == 60
    assert orf.refresh_interval_minutes(48) == 360
    assert orf.refresh_interval_minutes(80) is None
    assert orf.refresh_interval_minutes(-1) is None


def _age(db, minutes):
    for row in db.query(OddsSnapshot):
        row.captured_at = now_utc() - timedelta(minutes=minutes)
    db.commit()


def test_only_fixtures_past_their_tier_are_due(db):
    soon = fixture(db, "soon", offset=3)  # 15 minute tier
    later = fixture(db, "later", offset=48)  # 6 hour tier
    prices(db, soon)
    prices(db, later)
    _age(db, 30)
    db.commit()
    due = {m.id for m, _ in orf.due_fixtures(db, now_utc())}
    assert due == {"soon"}  # 30 minutes is past 15 but inside 6 hours
    _age(db, 7 * 60)
    assert {m.id for m, _ in orf.due_fixtures(db, now_utc())} == {"soon", "later"}


def test_unpriced_and_far_or_started_fixtures(db):
    fixture(db, "unpriced", offset=5)
    fixture(db, "far", offset=100)
    fixture(db, "started", offset=-1)
    due = {m.id for m, _ in orf.due_fixtures(db, now_utc())}
    assert due == {"unpriced"}


@pytest.fixture
def provider(db, monkeypatch):
    monkeypatch.setattr("app.config.settings.api_football_key", "test")
    monkeypatch.setattr(orf, "api_football_available", lambda: True)
    state = {"calls": 0, "status": 200}

    def handler(request):
        state["calls"] += 1
        return httpx.Response(state["status"], json={"response": []})

    monkeypatch.setattr(
        orf, "_client",
        lambda d: cached_client(d, base_url="https://v3.example", transport=httpx.MockTransport(handler)),
    )
    return state


def test_cycle_logs_calls_and_stops_when_the_daily_budget_is_gone(db, provider, monkeypatch):
    fixture(db, "a", offset=2)
    fixture(db, "b", offset=3)
    db.commit()
    monkeypatch.setattr("app.config.settings.statistics_daily_budget", 0)
    run = orf.run_cycle(db)
    assert run.stopped == "daily_budget" and provider["calls"] == 0
    monkeypatch.setattr("app.config.settings.statistics_daily_budget", 4500)
    run = orf.run_cycle(db)
    assert run.fixtures_due == 2 and provider["calls"] == 4  # two books each
    assert db.query(ApiCallLog).count() == 4 and run.calls == 4


def test_rate_limit_stops_the_cycle(db, provider, monkeypatch):
    fixture(db, "a", offset=2)
    fixture(db, "b", offset=3)
    db.commit()
    provider["status"] = 429
    marked = []
    monkeypatch.setattr(orf, "_mark_rate_limited", lambda seconds=None: marked.append(seconds))
    run = orf.run_cycle(db)
    assert run.stopped == "rate_limited" and marked and provider["calls"] == 1


def test_a_crashing_cycle_is_recorded_and_never_raises(db, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("provider exploded")

    monkeypatch.setattr(orf, "run_cycle", boom)
    message = orf.safe_cycle(lambda: db)
    assert "provider exploded" in message
    assert "provider exploded" in db.query(OddsRefreshRun).one().error


def test_health_flags_stale_prices_only_when_matches_are_near(db):
    assert orf.odds_health(db)["status"] == "ok"  # nothing scheduled, nothing to be stale about
    match = fixture(db, "near", offset=5)
    prices(db, match)
    _age(db, 10)
    assert orf.odds_health(db)["status"] == "ok"
    _age(db, 4 * 60)
    health = orf.odds_health(db)
    assert health["status"] == "stale" and health["newestPriceAgeMinutes"] >= 239
    assert health["budgetLeft"] > 0


def test_only_stale_forecasts_are_regenerated_oldest_first_and_bounded(db, monkeypatch):
    from app.models import Forecast

    calls = []
    monkeypatch.setattr(
        "app.services.poisson.refresh_predictions",
        lambda d, demo, match_ids=None: calls.append(list(match_ids)) or len(match_ids),
    )
    monkeypatch.setattr("app.config.settings.forecast_regen_per_cycle", 2)
    for mid, age in (("fresh", 10), ("old", 500), ("older", 900), ("oldest", 1500)):
        match = fixture(db, mid, offset=5)
        db.add(Forecast(match_id=mid, market="1x2", generated_at=now_utc() - timedelta(minutes=age),
                        data_cutoff=now_utc(), model_version="t", raw={}, calibrated={}, lower={},
                        is_demo=False, evidence={}))
    db.commit()
    assert orf.regenerate_stale_forecasts(db) == 2
    assert calls == [["oldest", "older"]]


@pytest.fixture
def quota():
    from app.services import provider_budget

    provider_budget.reset()
    yield provider_budget
    provider_budget.reset()


def _limit_in_a_200(monkeypatch):
    body = {"errors": {"requests": "You have reached the request limit for the day"}, "response": []}
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, json=body)

    monkeypatch.setattr(
        orf, "_client",
        lambda d: cached_client(d, base_url="https://v3.example", transport=httpx.MockTransport(handler)),
    )
    return calls


def test_a_day_limit_reported_inside_a_200_stops_the_cycle_until_the_quota_resets(db, provider, quota, monkeypatch):
    fixture(db, "a", offset=2)
    fixture(db, "b", offset=3)
    db.commit()
    calls = _limit_in_a_200(monkeypatch)
    backoffs = []
    monkeypatch.setattr(orf, "_mark_rate_limited", backoffs.append)
    run = orf.run_cycle(db)
    assert run.stopped == "rate_limited"
    assert len(calls) == 1  # the next 176 calls are not spent on the same answer
    assert backoffs and backoffs[0] > 65  # until the quota resets, not a minute


def test_cycle_does_not_spend_requests_the_provider_says_are_gone(db, provider, quota):
    fixture(db, "a", offset=2)
    db.commit()
    quota.observe({"x-ratelimit-requests-limit": "100", "x-ratelimit-requests-remaining": "1"})
    run = orf.run_cycle(db)
    assert run.stopped == "daily_budget" and provider["calls"] == 0


def test_cycle_paces_calls_to_the_per_minute_limit(db, provider, quota, monkeypatch):
    fixture(db, "a", offset=2)
    db.commit()
    quota.observe({"x-ratelimit-limit": "10", "x-ratelimit-requests-limit": "100", "x-ratelimit-requests-remaining": "100"})
    slept = []
    monkeypatch.setattr(quota.time, "sleep", slept.append)
    orf.run_cycle(db)
    assert provider["calls"] == 2
    assert len(slept) == 1 and 6 < slept[0] <= 6.9  # one gap between the two calls


def test_a_per_minute_error_in_a_200_backs_off_a_minute_not_a_day(db, provider, quota, monkeypatch):
    fixture(db, "a", offset=2)
    db.commit()
    body = {"errors": {"rateLimit": "Too many requests. Your rate limit is 10 requests per minute."}, "response": []}
    monkeypatch.setattr(
        orf, "_client",
        lambda d: cached_client(
            d, base_url="https://v3.example",
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)),
        ),
    )
    backoffs = []
    monkeypatch.setattr(orf, "_mark_rate_limited", backoffs.append)
    run = orf.run_cycle(db)
    assert run.stopped == "rate_limited"
    assert backoffs == [pytest.approx(65)]
