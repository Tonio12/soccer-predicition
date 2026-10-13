"""Response cache: hits, expiry, final data, errors, and DB-only modelling."""

import ast
from datetime import timedelta
from pathlib import Path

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


def test_modelling_modules_never_make_network_calls():
    banned = {"httpx", "requests", "urllib", "socket"}
    network = {"apifootball", "ingest", "http_cache", "sportybet", "statistics_worker", "h2h", "odds"}
    for path in Path(__file__).resolve().parents[1].joinpath("app/modeling").glob("*.py"):
        if path.name == "cli.py":  # command dispatcher; only its sync commands fetch
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names]
            for name in names:
                parts = name.split(".")
                assert parts[0] not in banned, (path.name, name)
                assert not (parts[:2] == ["app", "services"] and parts[-1] in network), (
                    path.name,
                    name,
                )
