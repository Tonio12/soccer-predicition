from datetime import timedelta

import httpx
import pytest

from app.config import settings
from app.models import Competition, LIVE_PROVIDERS, Match, ProviderFixture, Team
from app.services.apifootball import ingest_api_football_fixtures, names_match
from app.services.evidence import now_utc


def mock_http(monkeypatch, handler):
    client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: client(**kwargs, transport=httpx.MockTransport(handler)),
    )


def europa_payload(kickoff, home_id=98, away_id=1903, fixture_id=1636207):
    return {
        "fixture": {
            "id": fixture_id,
            "date": kickoff.isoformat(),
            "status": {"short": "NS"},
        },
        "league": {"id": 3, "name": "UEFA Europa League", "country": "World"},
        "teams": {
            "home": {"id": home_id, "name": "AC Milan", "logo": None},
            "away": {"id": away_id, "name": "Benfica", "logo": None},
        },
        "goals": {"home": None, "away": None},
        "score": {"fulltime": {"home": None, "away": None}},
    }


def fixtures_handler(by_league: dict[str, list]):
    def handler(request):
        league = request.url.params.get("league")
        assert "page" not in request.url.params
        rows = by_league.get(str(league), [])
        return httpx.Response(
            200, json={"paging": {"current": 1, "total": 1}, "response": rows}
        )

    return handler


@pytest.fixture(autouse=True)
def reset_api_football_gates():
    from app.services import apifootball

    apifootball._rate_limited_until = 0.0
    yield
    apifootball._rate_limited_until = 0.0


@pytest.mark.parametrize(
    "left,right",
    [
        ("Sport Lisboa e Benfica", "Benfica"),
        ("Olympique Lyonnais", "Lyon"),
        ("RC Celta de Vigo", "Celta Vigo"),
        ("AZ", "AZ Alkmaar"),
        ("PAE Olympiakos SFP", "Olympiakos Piraeus"),
        ("Club Atlético de Madrid", "Atletico Madrid"),
    ],
)
def test_europa_club_aliases_match_football_data_names(left, right):
    assert names_match(left, right)


def test_ingest_europa_reuses_existing_clubs_and_shows_in_catalog(db, monkeypatch):
    at = now_utc()
    kickoff = at + timedelta(hours=8)
    db.add(Competition(id="laliga", name="La Liga", provider="football-data"))
    db.add(Team(id="fd-98", name="AC Milan"))
    db.add(Team(id="fd-1903", name="Sport Lisboa e Benfica"))
    db.add(
        Match(
            id="fd-1",
            competition_id="laliga",
            home_team_id="fd-98",
            away_team_id="fd-1903",
            kickoff_utc=kickoff + timedelta(days=3),
            status="scheduled",
            provider="football-data",
            updated_at=at,
        )
    )
    db.commit()
    monkeypatch.setattr(settings, "api_football_key", "test")
    mock_http(monkeypatch, fixtures_handler({"3": [europa_payload(kickoff)]}))
    assert ingest_api_football_fixtures(db) == 1
    match = db.get(Match, "af-1636207")
    assert match is not None
    assert match.competition_id == "europa"
    assert match.provider == "api-football"
    assert match.home_team_id == "fd-98"
    assert match.away_team_id == "fd-1903"
    mapping = (
        db.query(ProviderFixture)
        .filter_by(provider="api-football", fixture_id="1636207")
        .one()
    )
    assert mapping.match_id == "af-1636207"
    live = db.query(Match).filter(Match.provider.in_(LIVE_PROVIDERS)).all()
    assert {item.id for item in live} == {"fd-1", "af-1636207"}


def test_ingest_europa_creates_unknown_clubs(db, monkeypatch):
    at = now_utc()
    kickoff = at + timedelta(hours=8)
    monkeypatch.setattr(settings, "api_football_key", "test")
    row = europa_payload(kickoff, home_id=555, away_id=777, fixture_id=9)
    row["teams"]["home"]["name"] = "Omonia Nicosia"
    row["teams"]["away"]["name"] = "Celje"
    mock_http(monkeypatch, fixtures_handler({"3": [row]}))
    ingest_api_football_fixtures(db)
    match = db.get(Match, "af-9")
    assert match.home_team_id == "af-555"
    assert match.away_team_id == "af-777"


def test_ingest_attaches_to_existing_football_data_match(db, monkeypatch):
    at = now_utc()
    kickoff = at + timedelta(hours=8)
    db.add(Competition(id="laliga", name="La Liga", provider="football-data"))
    db.add(Team(id="fd-78", name="Club Atlético de Madrid"))
    db.add(Team(id="fd-79", name="CA Osasuna"))
    db.add(
        Match(
            id="fd-564684",
            competition_id="laliga",
            home_team_id="fd-78",
            away_team_id="fd-79",
            kickoff_utc=kickoff,
            status="scheduled",
            provider="football-data",
            updated_at=at,
        )
    )
    db.commit()
    monkeypatch.setattr(settings, "api_football_key", "test")
    row = {
        "fixture": {
            "id": 999,
            "date": kickoff.isoformat(),
            "status": {"short": "NS"},
        },
        "league": {"id": 140, "name": "La Liga", "country": "Spain"},
        "teams": {
            "home": {"id": 530, "name": "Atletico Madrid"},
            "away": {"id": 727, "name": "Osasuna"},
        },
        "goals": {"home": None, "away": None},
        "score": {"fulltime": {"home": None, "away": None}},
    }
    mock_http(monkeypatch, fixtures_handler({"140": [row]}))
    assert ingest_api_football_fixtures(db) == 1
    assert db.get(Match, "af-999") is None
    match = db.get(Match, "fd-564684")
    assert match.provider == "football-data"
    assert match.competition_id == "laliga"
    mapping = db.query(ProviderFixture).filter_by(fixture_id="999").one()
    assert mapping.match_id == "fd-564684"


def test_rate_limit_stops_further_fixture_calls(db, monkeypatch):
    from app.services import apifootball

    apifootball._rate_limited_until = 0.0
    calls = []

    def handler(request):
        calls.append(request.url.params.get("league"))
        return httpx.Response(
            200,
            json={
                "errors": {
                    "requests": "You have reached the request limit for the day"
                },
                "response": [],
            },
        )

    monkeypatch.setattr(settings, "api_football_key", "test")
    mock_http(monkeypatch, handler)
    try:
        assert ingest_api_football_fixtures(db) == 0
        assert calls == ["39"]
        assert ingest_api_football_fixtures(db) == 0
        assert calls == ["39"]
    finally:
        apifootball._rate_limited_until = 0.0


def test_pending_campaign_fixtures_ingest_finished_score(db, monkeypatch):
    from app.models import Campaign, CampaignLeg, CampaignTemplate
    from app.services.apifootball import ingest_pending_campaign_fixtures
    from app.services import apifootball

    apifootball._rate_limited_until = 0.0
    at = now_utc()
    kickoff = at - timedelta(hours=3)
    db.add(Competition(id="epl", name="Premier League", provider="api-football"))
    db.add(Team(id="fd-66", name="Manchester United FC"))
    db.add(Team(id="fd-397", name="Brighton & Hove Albion FC"))
    db.flush()
    db.add(
        Match(
            id="af-1635565",
            competition_id="epl",
            home_team_id="fd-66",
            away_team_id="fd-397",
            kickoff_utc=kickoff,
            status="scheduled",
            provider="api-football",
            updated_at=at,
        )
    )
    db.flush()
    db.add(
        ProviderFixture(
            provider="api-football",
            fixture_id="1635565",
            match_id="af-1635565",
            home_id="33",
            away_id="51",
            verified_at=at,
        )
    )
    db.add(
        CampaignTemplate(
            id="t", name="t", days=7, odds_min=2, odds_max=2.2, markets=[]
        )
    )
    db.flush()
    db.add(
        Campaign(
            id="c",
            template_id="t",
            status="live",
            created_at=at,
            start_date="2026-09-16",
        )
    )
    db.flush()
    db.add(
        CampaignLeg(
            campaign_id="c",
            day_index=1,
            match_id="af-1635565",
            label="Manchester United FC vs Brighton & Hove Albion FC · Over 2.5 goals",
            market="goals_ou_2.5",
            probability=0.8,
            fair_odds=1.43,
            status="pending",
        )
    )
    db.commit()

    def handler(request):
        assert request.url.params.get("ids") == "1635565"
        return httpx.Response(
            200,
            json={
                "paging": {"current": 1, "total": 1},
                "response": [
                    {
                        "fixture": {
                            "id": 1635565,
                            "date": kickoff.isoformat(),
                            "status": {"short": "FT"},
                        },
                        "league": {
                            "id": 39,
                            "name": "Premier League",
                            "country": "England",
                        },
                        "teams": {
                            "home": {"id": 33, "name": "Manchester United"},
                            "away": {"id": 51, "name": "Brighton"},
                        },
                        "goals": {"home": 3, "away": 1},
                        "score": {"fulltime": {"home": 3, "away": 1}},
                    }
                ],
            },
        )

    monkeypatch.setattr(settings, "api_football_key", "test")
    mock_http(monkeypatch, handler)
    try:
        assert ingest_pending_campaign_fixtures(db) == 1
        match = db.get(Match, "af-1635565")
        assert match.status == "finished"
        assert match.home_score == 3
        assert match.away_score == 1
    finally:
        apifootball._rate_limited_until = 0.0


def test_football_data_score_copies_onto_api_football_twin(db):
    from app.services.ingest import _upsert_match

    at = now_utc()
    kickoff = at - timedelta(hours=2)
    db.add(Competition(id="epl", name="Premier League", provider="football-data"))
    db.add(Team(id="fd-66", name="Manchester United FC"))
    db.add(Team(id="fd-397", name="Brighton & Hove Albion FC"))
    db.add(
        Match(
            id="af-1",
            competition_id="epl",
            home_team_id="fd-66",
            away_team_id="fd-397",
            kickoff_utc=kickoff,
            status="scheduled",
            provider="api-football",
            updated_at=at,
        )
    )
    db.flush()
    item = {
        "id": 100,
        "utcDate": kickoff.isoformat().replace("+00:00", "Z"),
        "status": "FINISHED",
        "homeTeam": {"id": 66, "name": "Manchester United FC", "crest": None},
        "awayTeam": {"id": 397, "name": "Brighton & Hove Albion FC", "crest": None},
        "score": {"fullTime": {"home": 2, "away": 1}},
    }
    assert _upsert_match(db, {}, item, "epl")
    twin = db.get(Match, "af-1")
    assert twin.status == "finished"
    assert twin.home_score == 2
    assert twin.away_score == 1


def test_pending_campaign_fixtures_skip_finished_rows(db, monkeypatch):
    from app.models import Campaign, CampaignLeg, CampaignTemplate
    from app.services.apifootball import ingest_pending_campaign_fixtures
    from app.services import apifootball

    apifootball._rate_limited_until = 0.0
    at = now_utc()
    kickoff = at - timedelta(hours=3)
    db.add(Competition(id="epl", name="Premier League", provider="api-football"))
    db.add(Team(id="fd-66", name="Manchester United FC"))
    db.add(Team(id="fd-397", name="Brighton & Hove Albion FC"))
    db.flush()
    db.add(
        Match(
            id="af-1635565",
            competition_id="epl",
            home_team_id="fd-66",
            away_team_id="fd-397",
            kickoff_utc=kickoff,
            status="finished",
            home_score=3,
            away_score=1,
            provider="api-football",
            updated_at=at,
        )
    )
    db.flush()
    db.add(
        ProviderFixture(
            provider="api-football",
            fixture_id="1635565",
            match_id="af-1635565",
            home_id="33",
            away_id="51",
            verified_at=at,
        )
    )
    db.add(
        CampaignTemplate(
            id="t", name="t", days=7, odds_min=2, odds_max=2.2, markets=[]
        )
    )
    db.flush()
    db.add(
        Campaign(
            id="c",
            template_id="t",
            status="live",
            created_at=at,
            start_date="2026-09-16",
        )
    )
    db.flush()
    db.add(
        CampaignLeg(
            campaign_id="c",
            day_index=1,
            match_id="af-1635565",
            label="Manchester United FC vs Brighton & Hove Albion FC · Over 2.5 goals",
            market="goals_ou_2.5",
            probability=0.8,
            fair_odds=1.43,
            status="pending",
        )
    )
    db.commit()
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"paging": {"current": 1, "total": 1}, "response": []})

    monkeypatch.setattr(settings, "api_football_key", "test")
    mock_http(monkeypatch, handler)
    assert ingest_pending_campaign_fixtures(db) == 0
    assert calls == []


def test_fixture_window_is_not_fetched_twice(db, monkeypatch):
    from app.services import apifootball

    apifootball._rate_limited_until = 0.0
    calls = []

    def handler(request):
        calls.append(request.url.params.get("league"))
        return httpx.Response(
            200, json={"paging": {"current": 1, "total": 1}, "response": []}
        )

    monkeypatch.setattr(settings, "api_football_key", "test")
    mock_http(monkeypatch, handler)
    assert ingest_api_football_fixtures(db) == 0
    first = len(calls)
    assert first == len(apifootball.API_FOOTBALL_COMPETITIONS)
    assert ingest_api_football_fixtures(db) == 0
    assert len(calls) == first


def _nations_row(kickoff, fixture_id=1528864):
    return {
        "fixture": {
            "id": fixture_id,
            "date": kickoff.isoformat(),
            "status": {"short": "NS"},
        },
        "league": {"id": 5, "name": "UEFA Nations League", "country": "World"},
        "teams": {
            "home": {"id": 27, "name": "Portugal", "logo": None, "national": True},
            "away": {"id": 767, "name": "Wales", "logo": None, "national": True},
        },
        "goals": {"home": None, "away": None},
        "score": {"fulltime": {"home": None, "away": None}},
    }


def test_afcon_uses_the_odd_tournament_year():
    from datetime import datetime, timezone

    from app.services.apifootball import _league_season, _national_side

    at = datetime(2026, 9, 25, tzinfo=timezone.utc)
    assert _league_season(36, at) == 2027
    assert _league_season(5, at) == 2026
    assert _national_side({"national": None}, "afcon")


def test_national_fixture_stays_on_the_country_not_a_club(db):
    from app.services.apifootball import _upsert_api_fixture

    at = now_utc()
    db.add(Competition(id="nations", name="UEFA Nations League", provider="api-football"))
    db.add(Team(id="fd-498", name="Sporting Clube de Portugal"))
    db.commit()
    teams = db.query(Team).all()
    assert _upsert_api_fixture(db, teams, _nations_row(at + timedelta(hours=6)), "nations")
    match = db.get(Match, "af-1528864")
    assert match.home_team_id == "af-27"
    assert db.get(Team, "af-27").name == "Portugal"
    assert match.away_team_id == "af-767"
    assert match.home_team_id != "fd-498"


def test_national_reupsert_replaces_a_club_binding(db):
    from app.services.apifootball import _upsert_api_fixture

    at = now_utc()
    db.add(Competition(id="nations", name="UEFA Nations League", provider="api-football"))
    db.add(Team(id="fd-498", name="Sporting Clube de Portugal"))
    db.add(Team(id="af-767", name="Wales"))
    kickoff = at + timedelta(hours=6)
    db.add(
        Match(
            id="af-1528864",
            competition_id="nations",
            home_team_id="fd-498",
            away_team_id="af-767",
            kickoff_utc=kickoff,
            status="scheduled",
            provider="api-football",
            updated_at=at,
        )
    )
    db.flush()
    db.add(
        ProviderFixture(
            provider="api-football",
            fixture_id="1528864",
            match_id="af-1528864",
            home_id="27",
            away_id="767",
            verified_at=at,
        )
    )
    db.commit()
    teams = db.query(Team).all()
    assert _upsert_api_fixture(db, teams, _nations_row(kickoff), "nations")
    match = db.get(Match, "af-1528864")
    assert match.home_team_id == "af-27"
    assert db.get(Team, "af-27").name == "Portugal"


def test_live_snapshot_reuses_stored_window(db, monkeypatch):
    from app.config import settings as app_settings
    from app.services import ingest

    ingest._last_live_refresh = None
    hits = []
    monkeypatch.setattr(app_settings, "football_data_token", "")
    monkeypatch.setattr(
        "app.services.apifootball.ingest_pending_campaign_fixtures",
        lambda _db: hits.append("pending") or 1,
    )
    monkeypatch.setattr(
        "app.services.apifootball.ingest_api_football_fixtures",
        lambda _db: hits.append("full") or 1,
    )
    assert ingest.refresh_live_snapshot(db) == 2
    assert hits == ["pending", "full"]
    ingest._last_live_refresh = None
    assert ingest.refresh_live_snapshot(db) == 0
    assert hits == ["pending", "full"]
