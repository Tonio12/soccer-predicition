"""Precomputed reads: the cached preview path equals the live one; catalog snapshots and ETags."""

from datetime import datetime, timezone

import pytest

from app.services import campaigns, catalog_cache
from app.services.campaigns import BuildRules, _match_ranked_picks, preview_campaign
from test_campaign_rules import _unvalidated
from test_model_engine import fixture, forecast, prices


def dataset(db):
    for mid in ("ra", "rb", "rc"):
        match = fixture(db, mid)
        prices(db, match)
        forecast(db, match)
    for mid in ("ua", "ub"):
        match = fixture(db, mid)
        prices(db, match)
        _unvalidated(db, match)
    db.commit()


def key(picks):
    return [(p.match.id, p.market, p.selection, p.book, round(p.odds, 4), round(p.model_p, 4), p.validated) for p in picks]


RULE_SETS = (
    BuildRules(),
    BuildRules(include_unvalidated=True),
    BuildRules(markets=("1x2",)),
    BuildRules(markets=("btts",)),
    BuildRules(competitions=("league",), include_unvalidated=True),
    BuildRules(competitions=("other",)),
    BuildRules(pinned_matches=("ra", "ub"), include_unvalidated=True),
)


def test_cached_picks_equal_live_picks_for_every_rule_set(db, monkeypatch):
    dataset(db)
    from app.models import Match

    monkeypatch.setattr("app.config.settings.candidate_cache_seconds", 120)
    for rules in RULE_SETS:
        for match in db.query(Match).order_by(Match.id):
            if not rules.allows_match(match):
                continue
            live = _match_ranked_picks(db, match, rules=rules)
            cached = _match_ranked_picks(db, match, rules=rules, cached=True)
            again = _match_ranked_picks(db, match, rules=rules, cached=True)  # served from the pool
            assert key(cached) == key(live) == key(again), rules


def test_cached_and_live_previews_return_the_same_slips(db, monkeypatch):
    dataset(db)
    monkeypatch.setattr("app.config.settings.candidate_cache_seconds", 120)
    for target in (1.5, 2.0, 3.0):
        for rules in (BuildRules(), BuildRules(include_unvalidated=True)):
            cached = preview_campaign(db, target, 2, "UTC", rules)
            campaigns.clear_candidate_cache()
            monkeypatch.setattr("app.config.settings.candidate_cache_seconds", 0)
            live = preview_campaign(db, target, 2, "UTC", rules)
            monkeypatch.setattr("app.config.settings.candidate_cache_seconds", 120)
            for payload in (cached, live):
                payload.pop("pricesNewestAt", None)
                payload.pop("pricesNewestAgeMinutes", None)
            assert cached == live, (target, rules)


def test_the_pool_is_reused_until_cleared(db, monkeypatch):
    dataset(db)
    from app.models import Match

    monkeypatch.setattr("app.config.settings.candidate_cache_seconds", 120)
    match = db.get(Match, "ra")
    first = _match_ranked_picks(db, match, cached=True)
    assert "ra" in campaigns._pool_cache
    campaigns.clear_candidate_cache()
    assert "ra" not in campaigns._pool_cache
    assert key(_match_ranked_picks(db, match, cached=True)) == key(first)


def test_catalog_snapshot_is_stored_trimmed_and_has_a_stable_etag(db):
    dataset(db)
    snapshot = catalog_cache.build_now(db, (None, None, "UTC"))
    again = catalog_cache.get((None, None, "UTC"))
    assert again is snapshot and snapshot.etag.startswith('"')
    import json

    payload = json.loads(snapshot.body)
    assert payload["generatedAt"] and payload["bundles"]
    for bundle in payload["bundles"]:
        prediction = bundle.get("prediction")
        if prediction:
            assert prediction["factors"] == [] and prediction["featureCoverage"] is None
    assert catalog_cache.build_now(db, (None, None, "UTC")).etag != "" 


def test_endpoint_serves_the_snapshot_and_answers_304_for_an_unchanged_etag(db, monkeypatch):
    from starlette.requests import Request

    from app.routers.matches import get_matches
    from app.services import warmup

    dataset(db)
    monkeypatch.setattr(warmup, "refresh_async", lambda factory: None)
    monkeypatch.setattr("app.services.sportybet.book_async", lambda *a, **k: None)

    def request(etag=None):
        headers = [(b"if-none-match", etag.encode())] if etag else []
        return Request({"type": "http", "headers": headers})

    first = get_matches(request(), None, None, "UTC", db)
    assert first.status_code == 200 and b'"bundles"' in first.body
    etag = first.headers["etag"]
    assert first.headers["x-generated-at"]
    second = get_matches(request(etag), None, None, "UTC", db)
    assert second.status_code == 304 and second.body == b""
