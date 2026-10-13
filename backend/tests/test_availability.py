"""Injuries and lineups: storage, caching, availability time and the count feature."""

from datetime import timedelta

import httpx
import pytest

from app.models import (
    Competition,
    FeatureObservation,
    FixtureLineup,
    Match,
    PlayerInjury,
    ProviderFixture,
    Team,
)
from app.services import availability as av
from app.services.evidence import now_utc, utc
from app.services.http_cache import cached_client


def setup_match(db, minutes_ahead=60, fixture="900", status="scheduled"):
    db.add(Competition(id="c", name="C", provider="api-football"))
    db.add_all([Team(id="h", name="H"), Team(id="a", name="A")])
    db.flush()
    kickoff = now_utc() + timedelta(minutes=minutes_ahead)
    match = Match(
        id="m1", competition_id="c", home_team_id="h", away_team_id="a",
        kickoff_utc=kickoff, status=status, updated_at=now_utc(), provider="api-football",
    )
    db.add(match)
    db.flush()
    db.add(
        ProviderFixture(
            provider="api-football", fixture_id=fixture, match_id="m1",
            home_id="10", away_id="20", verified_at=now_utc(),
        )
    )
    db.commit()
    return match


@pytest.fixture
def provider(db, monkeypatch):
    monkeypatch.setattr("app.config.settings.api_football_key", "test")
    monkeypatch.setattr(av, "api_football_available", lambda: True)
    state = {"calls": [], "injuries": [], "lineups": []}

    def handler(request):
        state["calls"].append(request.url.path)
        if request.url.path.endswith("/injuries"):
            return httpx.Response(200, json={"response": state["injuries"]})
        return httpx.Response(200, json={"response": state["lineups"]})

    monkeypatch.setattr(
        av, "_client",
        lambda d: cached_client(d, base_url="https://v3.example", transport=httpx.MockTransport(handler)),
    )
    return state


def injury(player, team, kind="Missing Fixture", fixture=900):
    return {
        "player": {"id": player, "name": f"p{player}", "type": kind, "reason": "Knee"},
        "team": {"id": team},
        "fixture": {"id": fixture, "timestamp": 1},
    }


def test_injuries_are_stored_with_first_seen_time_and_cached(db, provider):
    setup_match(db)
    provider["injuries"] = [injury(1, 10), injury(2, 10, "Questionable"), injury(3, 20)]
    assert av.collect_injuries(db) == 3
    assert av.collect_injuries(db) == 3
    assert provider["calls"].count("/injuries") == 1  # second pass came from the cache
    row = db.query(PlayerInjury).filter_by(player_id="1").one()
    assert row.first_seen_at <= row.last_seen_at and row.provider_ts == 1
    assert db.query(PlayerInjury).count() == 3


def test_unknown_fixtures_and_missing_ids_are_skipped_not_invented(db, provider):
    setup_match(db)
    provider["injuries"] = [injury(None, 10), injury(5, None), injury(6, 10, fixture=111)]
    assert av.collect_injuries(db) == 0
    assert db.query(PlayerInjury).count() == 0


def test_lineup_is_fetched_once_published_then_never_again(db, provider):
    setup_match(db, minutes_ahead=45)
    assert av.collect_lineups(db) == 0  # not published yet
    provider["lineups"] = [
        {
            "team": {"id": 10}, "formation": "4-3-3",
            "startXI": [{"player": {"id": 1, "name": "A", "pos": "G"}}],
            "substitutes": [{"player": {"id": 2, "name": "B", "pos": "D"}}],
        }
    ]
    # The empty answer is cached for ten minutes; expire it as time passing would.
    from app.models import ApiCacheEntry

    for entry in db.query(ApiCacheEntry):
        entry.expires_at = now_utc() - timedelta(seconds=1)
    db.commit()
    assert av.collect_lineups(db) == 2
    row = db.query(FixtureLineup).filter_by(role="start").one()
    assert utc(row.available_at) <= now_utc() and row.formation == "4-3-3"
    calls = len(provider["calls"])
    assert av.collect_lineups(db) == 0
    assert len(provider["calls"]) == calls


def test_lineups_are_not_requested_far_before_kickoff(db, provider):
    setup_match(db, minutes_ahead=600)
    assert av.collect_lineups(db) == 0
    assert provider["calls"] == []


def test_feature_counts_only_confirmed_absences_known_before_the_decision(db, provider):
    match = setup_match(db)
    provider["injuries"] = [injury(1, 10), injury(2, 10), injury(3, 20), injury(4, 20, "Questionable")]
    av.collect_injuries(db)
    early = now_utc() - timedelta(hours=1)
    assert av.availability_feature(db, match, early) is None  # not yet observed then
    feature = av.availability_feature(db, match, now_utc())
    assert feature["home_out"] == 2 and feature["away_out"] == 1
    assert feature["questionable_ignored"] == 1
    assert feature["basis"] == "count_of_missing_players"
    assert feature["lineup_delta"] == pytest.approx((1 - 2) / av.SATURATION)
    assert av.availability_feature(db, match, match.kickoff_utc + timedelta(minutes=1)) is None


def test_feature_observation_is_appended_only_when_it_changes(db, provider):
    setup_match(db)
    provider["injuries"] = [injury(1, 10)]
    av.collect_injuries(db)
    assert av.record_availability_features(db) == 1
    assert av.record_availability_features(db) == 0
    assert db.query(FeatureObservation).one().values["home_out"] == 1


def test_history_coverage_reports_insufficient_history(db, provider):
    setup_match(db)
    provider["injuries"] = [injury(1, 10)]
    av.collect_injuries(db)
    report = av.history_coverage(db)
    assert report["fixtures_with_history"] == 0
    assert report["validated"] is False and report["needed"] == 300
