"""Odds calls come first: background fetches yield to the provider's own quota."""

from datetime import datetime, timezone
import time

import httpx
import pytest

from app.models import ApiCallLog
from app.services import provider_budget as pb
from app.services.http_cache import cached_client

FREE = {
    "x-ratelimit-requests-limit": "100",
    "x-ratelimit-requests-remaining": "60",
    "x-ratelimit-limit": "10",
    "x-ratelimit-remaining": "9",
}


@pytest.fixture(autouse=True)
def fresh_quota():
    pb.reset()
    yield
    pb.reset()


def test_unknown_quota_allows_background_calls():
    assert pb.background_allowed() is True


def test_background_yields_once_the_day_is_mostly_spent():
    pb.observe(FREE)  # 60 of 100 left, reserve for odds is 80%
    assert pb.background_allowed() is False
    pb.observe(dict(FREE, **{"x-ratelimit-requests-remaining": "90"}))
    assert pb.background_allowed() is True


def test_a_quota_seen_yesterday_is_ignored():
    pb.observe(FREE)
    pb._quota.seen_on = datetime(2020, 1, 1, tzinfo=timezone.utc).date()
    assert pb.background_allowed() is True


def test_headers_missing_or_garbled_change_nothing():
    pb.observe({})
    pb.observe({"x-ratelimit-requests-remaining": "lots"})
    assert pb.background_allowed() is True


def test_essential_paths_are_odds_fixture_lists_and_status_only():
    for path in ("/odds", "/fixtures", "/status"):
        assert pb.is_essential(path)
    for path in ("/fixtures/headtohead", "/fixtures/statistics", "/injuries", "/fixtures/lineups"):
        assert not pb.is_essential(path)


def test_quota_error_in_a_200_body_is_recognised():
    body = {"errors": {"requests": "You have reached the request limit for the day"}, "response": []}
    assert pb.quota_error(body) is True
    assert pb.quota_error({"errors": [], "response": []}) is False
    assert pb.quota_error({"errors": {"plan": "Free plans do not have access to this season"}}) is False


def test_backoff_is_a_minute_for_a_burst_and_until_midnight_when_the_day_is_spent():
    pb.observe(dict(FREE, **{"x-ratelimit-remaining": "0"}))
    assert pb.backoff_seconds() == pytest.approx(65)
    pb.observe(dict(FREE, **{"x-ratelimit-requests-remaining": "0"}))
    assert 65 < pb.backoff_seconds(datetime.now(timezone.utc).replace(hour=13, minute=0, second=0, microsecond=0)) <= 11 * 3600 + 120


def test_min_interval_follows_the_per_minute_limit():
    assert pb.min_interval() == 0.0
    pb.observe(FREE)
    assert pb.min_interval() == pytest.approx(60 / 10 * 1.15)


def test_pace_sleeps_only_the_remaining_gap(monkeypatch):
    slept = []
    monkeypatch.setattr(pb.time, "sleep", slept.append)
    pb.observe(FREE)
    assert pb.pace(last_call=100.0, now=102.0) == pytest.approx(6.9 - 2.0)
    assert slept == [pytest.approx(4.9)]
    assert pb.pace(last_call=None, now=102.0) == 0.0
    assert pb.pace(last_call=90.0, now=102.0) == 0.0


def _client(db, status=200, body=None, headers=None):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(status, json=body or {"response": [1]}, headers=headers or {})

    return (
        cached_client(db, base_url="https://v3.example", transport=httpx.MockTransport(handler)),
        calls,
    )


def test_cached_client_learns_the_quota_from_real_responses(db):
    c, _ = _client(db, headers=FREE)
    with c:
        c.get("/odds", params={"fixture": 1})
    assert pb._quota.remaining_day == 60


def test_background_endpoint_is_refused_without_a_call_when_the_quota_is_reserved(db):
    pb.observe(FREE)
    c, calls = _client(db)
    with c:
        refused = c.get("/fixtures/headtohead", params={"h2h": "1-2"})
        allowed = c.get("/odds", params={"fixture": 1})
    assert refused.status_code == 429
    assert calls == ["/odds"]
    assert allowed.status_code == 200
    assert db.query(ApiCallLog).count() == 1  # a refusal is not a provider call


def test_a_daily_limit_hidden_in_a_200_marks_the_day_spent(db):
    body = {"errors": {"requests": "You have reached the request limit for the day"}, "response": []}
    c, _ = _client(db, body=body)
    with c:
        c.get("/odds", params={"fixture": 1})
    assert pb._quota.remaining_day == 0
    assert pb.background_allowed() is False


MINUTE_ERROR = {
    "errors": {"rateLimit": "Too many requests. Your rate limit is 10 requests per minute."},
    "response": [],
}
DAY_ERROR = {"errors": {"requests": "You have reached the request limit for the day"}, "response": []}


def test_only_the_daily_error_means_the_day_is_spent():
    assert pb.day_limit_reached(DAY_ERROR) is True
    assert pb.day_limit_reached(MINUTE_ERROR) is False
    assert pb.quota_error(MINUTE_ERROR) is True


def test_a_per_minute_error_in_a_200_is_a_burst_not_a_spent_day(db):
    c, _ = _client(db, body=MINUTE_ERROR)
    with c:
        c.get("/odds", params={"fixture": 1})
    assert pb._quota.remaining_day != 0
    assert pb.background_allowed() is True
    assert pb.backoff_seconds() == pytest.approx(65)


def test_team_history_sweeps_are_background_but_fixture_lists_stay_essential():
    assert pb.is_essential("/fixtures", {"date": "2026-10-24"})
    assert pb.is_essential("/fixtures", {"ids": "1-2"})
    assert pb.is_essential("/fixtures")
    assert not pb.is_essential("/fixtures", {"team": 33, "last": 23})


def test_team_history_yields_to_odds_when_the_quota_is_reserved(db):
    pb.observe(FREE)
    c, calls = _client(db)
    with c:
        refused = c.get("/fixtures", params={"team": 33, "last": 23})
        listing = c.get("/fixtures", params={"date": "2026-10-24"})
    assert refused.status_code == 429 and listing.status_code == 200
    assert calls == ["/fixtures"]
