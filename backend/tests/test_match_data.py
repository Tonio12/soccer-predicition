from datetime import timedelta

import httpx
import pytest

from app.config import settings
from app.models import Competition, Match, ResultObservation, StatObservation, Team
from app.services import match_data, poisson, statistics_feed
from app.services.evidence import now_utc


@pytest.fixture(autouse=True)
def synchronous_collection(monkeypatch):
    monkeypatch.setattr(settings, "statistics_background_enabled", False)


def upcoming(db):
    at = now_utc()
    db.add(Competition(id="epl", name="Premier League", provider="football-data"))
    db.add_all([Team(id=f"fd-{i}", name=f"Team {i}") for i in (1, 2, 3, 4)])
    db.flush()
    match = Match(
        id="fd-100",
        competition_id="epl",
        home_team_id="fd-1",
        away_team_id="fd-2",
        kickoff_utc=at + timedelta(hours=5),
        status="scheduled",
        provider="football-data",
        updated_at=at,
    )
    db.add(match)
    db.commit()
    return match


def result(mid, home, away, days=2):
    return {
        "id": mid,
        "competition": {"code": "PL"},
        "status": "FINISHED",
        "utcDate": (now_utc() - timedelta(days=days)).isoformat(),
        "homeTeam": {"id": home, "name": f"Team {home}"},
        "awayTeam": {"id": away, "name": f"Team {away}"},
        "score": {"fullTime": {"home": 2, "away": 1}},
    }


def mock_http(monkeypatch, handler):
    client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: client(**kwargs, transport=httpx.MockTransport(handler)),
    )


def test_collects_both_teams_reuses_history_and_rejects_unrelated_results(
    db, monkeypatch
):
    match = upcoming(db)
    monkeypatch.setattr(settings, "football_data_token", "test")
    calls = []
    stats_targets = []

    def handler(request):
        calls.append(request)
        team = int(request.url.path.split("/")[-2])
        return httpx.Response(
            200, json={"matches": [result(team, team, 3), result(999, 3, 4)]}
        )

    def stats(db, **kwargs):
        stats_targets.append(kwargs["match_ids"])
        return {"written": 0}

    mock_http(monkeypatch, handler)
    monkeypatch.setattr(statistics_feed, "ingest_statistics", stats)
    report = match_data.collect_match_data(db, [match.id])
    assert report["history_requests"] == 2
    assert {r.url.path for r in calls} == {"/v4/teams/1/matches", "/v4/teams/2/matches"}
    assert all(r.url.params["status"] == "FINISHED" for r in calls)
    assert set(stats_targets[0]) == {"fd-1", "fd-2"}
    assert db.get(Match, "fd-999") is None
    assert db.query(ResultObservation).count() == 2
    assert match_data.collect_match_data(db, [match.id])["history_requests"] == 0
    assert len(calls) == 2


def test_nations_sides_get_api_football_history(db, monkeypatch):
    at = now_utc()
    db.add(Competition(id="nations", name="UEFA Nations League", provider="api-football"))
    db.add(Team(id="af-27", name="Portugal"))
    db.add(Team(id="af-767", name="Wales"))
    db.flush()
    match = Match(
        id="af-1528864",
        competition_id="nations",
        home_team_id="af-27",
        away_team_id="af-767",
        kickoff_utc=at + timedelta(hours=6),
        status="scheduled",
        provider="api-football",
        updated_at=at,
    )
    db.add(match)
    db.commit()
    monkeypatch.setattr(settings, "football_data_token", "")
    monkeypatch.setattr(settings, "api_football_key", "test")
    monkeypatch.setattr(settings, "api_football_base", "https://api.test")
    from app.services import apifootball

    apifootball._rate_limited_until = 0.0
    calls = []

    def finished(team_id, fixture_id):
        return {
            "fixture": {
                "id": fixture_id,
                "date": (at - timedelta(days=20)).isoformat(),
                "status": {"short": "FT"},
            },
            "league": {"id": 10, "name": "Friendlies", "country": "World"},
            "teams": {
                "home": {
                    "id": int(team_id),
                    "name": "Portugal" if team_id == "27" else "Wales",
                },
                "away": {"id": 1094, "name": "Armenia"},
            },
            "goals": {"home": 2, "away": 0},
            "score": {"fulltime": {"home": 2, "away": 0}},
        }

    def handler(request):
        team = request.url.params.get("team")
        calls.append(team)
        if team in {"27", "767"}:
            return httpx.Response(
                200,
                json={"response": [finished(team, 9000 + int(team))]},
            )
        return httpx.Response(200, json={"response": []})

    mock_http(monkeypatch, handler)
    monkeypatch.setattr(
        statistics_feed, "ingest_statistics", lambda *a, **kw: {"written": 0}
    )
    monkeypatch.setattr(
        "app.services.h2h.sync_head_to_head", lambda *a, **kw: {"written": 0}
    )
    report = match_data.collect_match_data(db, [match.id])
    assert set(calls) == {"27", "767"}
    assert report["national"]["history_written"] == 2
    assert db.query(Match).filter(Match.status == "finished").count() == 2
    assert match_data.collect_match_data(db, [match.id])["national"]["history_requests"] == 0


def test_provider_failure_preserves_cache_and_stops_remaining_history(db, monkeypatch):
    upcoming(db)
    monkeypatch.setattr(settings, "football_data_token", "test")
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429, json={"message": "rate limited"})

    mock_http(monkeypatch, handler)
    monkeypatch.setattr(
        statistics_feed, "ingest_statistics", lambda *a, **kw: {"written": 0}
    )
    assert (
        match_data.collect_match_data(db)["history_reason"] == "provider_request_failed"
    )
    # No global cooldown: a later refresh may try again for remaining teams.
    assert (
        match_data.collect_match_data(db)["history_reason"] == "provider_request_failed"
    )
    assert len(calls) == 2
    assert db.get(Match, "fd-100") is not None


def test_targeted_statistics_are_stored_and_cached(db, monkeypatch):
    upcoming(db)
    from app.services.ingest import _upsert_match

    _upsert_match(db, {}, result(10, 1, 3), "epl")
    _upsert_match(db, {}, result(11, 2, 4), "epl")
    db.commit()
    monkeypatch.setattr(settings, "api_football_key", "test")
    calls = []
    match = db.get(Match, "fd-10")

    def handler(request):
        calls.append(request)
        if request.url.path == "/fixtures":
            return httpx.Response(
                200,
                json={
                    "response": [
                        {
                            "fixture": {
                                "id": 500,
                                "date": match.kickoff_utc.isoformat(),
                                "status": {"short": "FT"},
                            },
                            "league": {"name": "Premier League", "country": "England"},
                            "teams": {
                                "home": {"id": 101, "name": "Team 1"},
                                "away": {"id": 103, "name": "Team 3"},
                            },
                        }
                    ]
                },
            )
        assert request.url.params["fixture"] == "500"
        return httpx.Response(
            200,
            json={
                "response": [
                    {
                        "team": {"id": team},
                        "statistics": [{"type": "Total Shots", "value": 12}],
                    }
                    for team in (101, 103)
                ]
            },
        )

    mock_http(monkeypatch, handler)
    report = statistics_feed.ingest_statistics(db, match_ids=["fd-10"], max_requests=2)
    assert report["written"] == 2
    assert {s.match_id for s in db.query(StatObservation)} == {"fd-10"}
    assert (
        statistics_feed.ingest_statistics(db, match_ids=["fd-10"], max_requests=2)[
            "requests"
        ]
        == 0
    )
    assert len(calls) == 2


def test_statistics_request_budget_and_timeout(db, monkeypatch):
    upcoming(db)
    from app.services.ingest import _upsert_match

    _upsert_match(db, {}, result(10, 1, 3), "epl")
    db.commit()
    monkeypatch.setattr(settings, "api_football_key", "test")
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout("unavailable", request=request)

    mock_http(monkeypatch, handler)
    assert (
        statistics_feed.ingest_statistics(db, match_ids=["fd-10"], max_requests=1)[
            "attempted"
        ]
        == 0
    )
    report = statistics_feed.ingest_statistics(db, match_ids=["fd-10"], max_requests=2)
    assert report["reason"] == "provider_request_failed"
    assert report["requests"] == 1
    # Failed fixture keeps its own 24h attempt key; no global provider lock.
    assert (
        statistics_feed.ingest_statistics(db, match_ids=["fd-10"])["attempted"] == 0
    )
    assert len(calls) == 1


def test_refresh_orders_collection_odds_prediction_and_targets_match(db, monkeypatch):
    match = upcoming(db)
    from app.services import apifootball

    events = []
    monkeypatch.setattr(
        match_data, "collect_match_data", lambda db, ids: events.append(("data", ids))
    )
    monkeypatch.setattr(
        apifootball,
        "ingest_api_football_odds",
        lambda db, force=False, match_ids=None: events.append(("odds", match_ids)),
    )

    def predict(db, demo, match_ids=None):
        events.append(("prediction", match_ids))
        return 1

    monkeypatch.setattr(poisson, "refresh_predictions", predict)
    assert poisson.refresh_upcoming_predictions(db, match_ids=[match.id]) == 1
    assert events == [
        ("data", [match.id]),
        ("odds", [match.id]),
        ("prediction", [match.id]),
    ]
    assert poisson.refresh_upcoming_predictions(db, match_ids=[match.id]) == 0
    assert len(events) == 3


def test_statistics_targets_are_upcoming_teams_not_other_leagues(db):
    match = upcoming(db)
    at = now_utc()
    from app.models import Competition, StatisticsJob
    from app.services.statistics_worker import enqueue_history

    db.add(Competition(id="eredivisie", name="Eredivisie", provider="football-data"))
    db.add_all([Team(id="fd-9", name="Unrelated"), Team(id="fd-8", name="Also")])
    db.flush()
    for i, teams in enumerate((("fd-1", "fd-3"), ("fd-2", "fd-4"), ("fd-9", "fd-8"))):
        db.add(
            Match(
                id=f"fd-h{i}",
                competition_id="epl" if i < 2 else "eredivisie",
                home_team_id=teams[0],
                away_team_id=teams[1],
                kickoff_utc=at - timedelta(days=i + 1),
                status="finished",
                provider="football-data",
                updated_at=at,
                home_score=1,
                away_score=0,
            )
        )
    db.commit()
    targets = match_data.upcoming_team_history_ids(db, [match.id])
    assert targets["teams"] == ["fd-1", "fd-2"]
    assert set(targets["match_ids"]) == {"fd-h0", "fd-h1"}
    enqueue_history(db)
    assert {job.match_id for job in db.query(StatisticsJob)} == {"fd-h0", "fd-h1"}
