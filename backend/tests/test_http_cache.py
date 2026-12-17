"""Response cache: hits, expiry, final data, errors, and DB-only modelling."""

from datetime import timedelta

import httpx

from app.models import ApiCacheEntry, ApiCallLog
from app.services.evidence import now_utc
from app.services.http_cache import cached_client


def client(db, replies):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        status, body = replies.pop(0) if len(replies) > 1 else replies[0]
        return httpx.Response(status, json=body)

    return cached_client(db, base_url="https://v3.example", transport=httpx.MockTransport(handler)), calls


def fixture_row(short):
    return {"response": [{"fixture": {"status": {"short": short}}}]}


def test_second_identical_request_is_served_from_the_database(db):
    c, calls = client(db, [(200, fixture_row("NS"))])
    with c:
        first = c.get("/fixtures", params={"league": 39, "season": 2026})
        second = c.get("/fixtures", params={"season": 2026, "league": 39})
    assert len(calls) == 1
    assert first.json() == second.json()
    assert db.query(ApiCallLog).count() == 1


def test_stale_response_is_fetched_again(db):
    c, calls = client(db, [(200, fixture_row("NS"))])
    with c:
        c.get("/fixtures", params={"league": 39})
        entry = db.query(ApiCacheEntry).one()
        entry.expires_at = now_utc() - timedelta(minutes=1)
        db.commit()
        c.get("/fixtures", params={"league": 39})
    assert len(calls) == 2


def test_finished_fixtures_and_final_statistics_never_expire(db):
    c, calls = client(db, [(200, fixture_row("FT"))])
    with c:
        c.get("/fixtures", params={"ids": "1-2"})
        c.get("/fixtures/statistics", params={"fixture": 9})
        assert [e.expires_at for e in db.query(ApiCacheEntry)] == [None, None]
        c.get("/fixtures", params={"ids": "1-2"})
    assert len(calls) == 2


def test_past_window_is_final_but_live_fixtures_are_not(db):
    c, _ = client(db, [(200, fixture_row("NS"))])
    with c:
        c.get("/fixtures", params={"league": 1, "from": "2020-01-01", "to": "2020-01-31"})
        c.get("/fixtures", params={"league": 1, "ids": "7"})
    rows = {e.params.get("ids", "window"): e.expires_at for e in db.query(ApiCacheEntry)}
    assert rows["window"] is None
    assert rows["7"] is not None


def test_empty_response_expires_sooner_than_data(db):
    c, _ = client(db, [(200, {"response": []})])
    with c:
        c.get("/fixtures/headtohead", params={"h2h": "1-2"})
    entry = db.query(ApiCacheEntry).one()
    assert entry.expires_at - entry.fetched_at <= timedelta(hours=6)


def test_errors_and_provider_rejections_are_not_cached(db):
    for reply in ((429, {}), (500, {}), (200, {"errors": {"rateLimit": "x"}, "response": []})):
        c, calls = client(db, [reply])
        with c:
            c.get("/odds", params={"fixture": 1})
            c.get("/odds", params={"fixture": 1})
        assert len(calls) == 2
    assert db.query(ApiCacheEntry).count() == 0
    assert db.query(ApiCallLog).count() == 6


def test_not_found_is_cached_briefly(db):
    c, calls = client(db, [(404, {})])
    with c:
        c.get("/fixtures", params={"id": 5})
        c.get("/fixtures", params={"id": 5})
    assert len(calls) == 1
    entry = db.query(ApiCacheEntry).one()
    assert entry.status == 404 and entry.expires_at - entry.fetched_at <= timedelta(hours=1)


def test_layer_backtest_runs_without_any_network(db, monkeypatch, tmp_path):
    import socket

    from test_layer_backtest import league

    from app.modeling import layer_backtest as lb

    def blocked(*args, **kwargs):
        raise AssertionError("network used during backtest")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(httpx.Client, "send", blocked)
    league(db)
    monkeypatch.setattr(lb, "START", now_utc() - timedelta(days=300))
    monkeypatch.setattr(lb, "PENALTIES", (20.0,))
    monkeypatch.setattr(lb, "UNKNOWN_ATTACK", (0.0, -0.2))
    monkeypatch.setattr(lb, "UNKNOWN_DEFENCE", (0.0,))
    monkeypatch.setattr(lb, "FIT_MIN_ROWS", 60)
    monkeypatch.setattr("app.config.settings.prediction_min_team_matches", 6)
    monkeypatch.setattr("app.config.settings.baseline_league_min_matches", 20)
    written = lb.write_reports(db, tmp_path, families=("goals",), config_out=tmp_path / "l.json")
    assert set(written) == {"before", "after", "config"}
