from app.models import Team
from app.services.campaigns import create_campaign, serialize_campaign
from app.services.sportybet import (
    _find_code,
    _flatten_events,
    book_campaign_slips,
    classify_market,
    country_for_zone,
    find_outcome,
    outcome_selection,
    slip_fingerprint,
)
from tests.test_model_engine import fixture, forecast, prices


def test_country_follows_west_africa_zones():
    assert country_for_zone("Africa/Lagos") == "ng"
    assert country_for_zone("Africa/Accra") == "gh"


def test_fingerprint_is_stable_and_order_independent():
    left = slip_fingerprint([("m1", "1x2", "home"), ("m2", "btts", "yes")])
    right = slip_fingerprint([("m2", "btts", "yes"), ("m1", "1x2", "home")])
    assert left == right
    assert left != slip_fingerprint([("m1", "1x2", "away"), ("m2", "btts", "yes")])


def test_find_outcome_maps_standard_sportybet_markets():
    markets = [
        {
            "id": "1",
            "name": "1X2",
            "specifier": "",
            "outcomes": [
                {"id": "1", "desc": "Home", "odds": "1.80"},
                {"id": "2", "desc": "Draw", "odds": "3.40"},
                {"id": "3", "desc": "Away", "odds": "4.20"},
            ],
        },
        {
            "id": "18",
            "name": "Over/Under",
            "specifier": "total=2.5",
            "outcomes": [
                {"id": "12", "desc": "Over", "odds": "1.70"},
                {"id": "13", "desc": "Under", "odds": "2.10"},
            ],
        },
        {
            "id": "29",
            "name": "GG/NG",
            "specifier": "",
            "outcomes": [
                {"id": "74", "desc": "Yes", "odds": "1.65"},
                {"id": "76", "desc": "No", "odds": "2.20"},
            ],
        },
        {
            "id": "66",
            "name": "Over/Under Corners",
            "specifier": "total=9.5",
            "outcomes": [
                {"id": "12", "desc": "Over", "odds": "1.90"},
                {"id": "13", "desc": "Under", "odds": "1.90"},
            ],
        },
        {
            "id": "80",
            "name": "Most Corners",
            "specifier": "",
            "outcomes": [
                {"id": "1", "desc": "Home", "odds": "1.55"},
                {"id": "2", "desc": "Draw", "odds": "8.00"},
                {"id": "3", "desc": "Away", "odds": "3.20"},
            ],
        },
    ]
    home = find_outcome(markets, "1x2", "home")
    assert home["marketId"] == "1" and home["outcomeId"] == "1"
    over = find_outcome(markets, "goals_ou_2.5", "over")
    assert over["marketId"] == "18" and over["specifier"] == "total=2.5"
    btts = find_outcome(markets, "btts", "yes")
    assert btts["outcomeId"] == "74"
    corners = find_outcome(markets, "corners_ou_9.5", "under")
    assert corners["marketId"] == "66"
    most = find_outcome(markets, "corners_most", "home")
    assert most["marketId"] == "80" and most["outcomeId"] == "1"
    assert find_outcome(markets, "goals_ou_3.5", "over") is None
    assert find_outcome(markets, "1x2", "home")["odds"] == "1.80"


def test_classify_does_not_treat_corners_as_goals():
    kind, line = classify_market(
        {"id": "66", "name": "Over/Under Corners", "specifier": "total=9.5"}
    )
    assert kind == "corners"
    assert line == 9.5
    assert classify_market({"id": "1", "name": "1X2"})[0] == "1x2"
    assert classify_market({"id": "80", "name": "Most Corners"})[0] == "corners_most"
    assert outcome_selection("1x2", {"id": "2", "desc": "Draw"}) == "draw"


def test_flatten_events_reads_nested_sportybet_payloads():
    events = _flatten_events(
        {
            "data": [
                {
                    "events": [
                        {
                            "eventId": "sr:match:1",
                            "homeTeamName": "Arsenal",
                            "awayTeamName": "Chelsea",
                            "estimateStartTime": 1_720_000_000_000,
                            "markets": [{"id": "1", "name": "1X2", "outcomes": []}],
                        }
                    ]
                }
            ]
        }
    )
    assert len(events) == 1
    assert events[0]["home"] == "Arsenal"
    assert events[0]["markets"][0]["id"] == "1"
    assert _find_code({"bizCode": 10000, "data": {"shareCode": "V08G7Y"}}) == "V08G7Y"
    assert _find_code({"code": "no"}) is None


def _named_campaign(db):
    a = fixture(db, "a-match")
    b = fixture(db, "b-match")
    db.get(Team, "a").name = "Arsenal"
    db.get(Team, "b").name = "Chelsea"
    db.get(Team, "c").name = "Liverpool"
    db.get(Team, "d").name = "Brighton"
    b.home_team_id = "c"
    b.away_team_id = "d"
    db.expire(b, ["home_team", "away_team"])
    for match in (a, b):
        prices(db, match)
        forecast(db, match)
    db.commit()
    db.expire_all()
    return create_campaign(db, 2.0, 1, "Africa/Lagos")


def _event(event_id, home, away):
    return {
        "eventId": event_id,
        "homeTeamName": home,
        "awayTeamName": away,
        "markets": [
            {
                "id": "1",
                "name": "1X2",
                "outcomes": [
                    {"id": "1", "desc": "Home", "odds": "1.41"},
                    {"id": "2", "desc": "Draw", "odds": "5.0"},
                    {"id": "3", "desc": "Away", "odds": "8.0"},
                ],
            }
        ],
    }


def test_booking_stores_share_code(db, monkeypatch):
    campaign = _named_campaign(db)
    monkeypatch.setattr("app.services.sportybet.settings.sportybet_enabled", True)
    monkeypatch.setattr(
        "app.services.sportybet._get",
        lambda country, path, params=None: {
            "data": [
                {
                    "events": [
                        _event("sr:match:a", "Arsenal", "Chelsea"),
                        _event("sr:match:b", "Liverpool", "Brighton"),
                    ]
                }
            ]
        },
    )
    monkeypatch.setattr(
        "app.services.sportybet._post",
        lambda country, path, body: {
            "data": {
                "shareCode": "ABC12D",
                "shareURL": "https://www.sportybet.com/ng/m/share/ABC12D",
            }
        },
    )
    assert book_campaign_slips(db, campaign.id) == 1
    day = serialize_campaign(db, campaign, "Africa/Lagos").track[0]
    assert day.sportybet.status == "ready"
    assert day.sportybet.code == "ABC12D"
    assert day.sportybet.shareUrl.endswith("ABC12D")
    assert book_campaign_slips(db, campaign.id) == 0


def test_unmapped_leg_does_not_invent_a_code(db, monkeypatch):
    campaign = _named_campaign(db)
    monkeypatch.setattr("app.services.sportybet.settings.sportybet_enabled", True)
    monkeypatch.setattr("app.services.sportybet._get", lambda *args, **kwargs: {"data": []})
    monkeypatch.setattr(
        "app.services.sportybet._post",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("must not share a partial slip")
        ),
    )
    assert book_campaign_slips(db, campaign.id) == 1
    day = serialize_campaign(db, campaign, "Africa/Lagos").track[0]
    assert day.sportybet.status == "unavailable"
    assert day.sportybet.code is None


def test_upcoming_page_does_not_send_a_date_timeline(monkeypatch):
    seen = []
    monkeypatch.setattr(
        "app.services.sportybet._get",
        lambda country, path, params=None: seen.append(params) or {"data": {"tournaments": []}},
    )
    from app.services.sportybet import _upcoming_page

    _upcoming_page("ng", 2)
    assert seen and "timeline" not in seen[0]
    assert seen[0]["pageNum"] == "2"
    assert seen[0]["order"] == "startTime"


class _Session:
    def close(self):
        return None


def test_load_sportybet_code_books_when_missing(monkeypatch):
    from app.schemas import BookingCodeOut
    from app.services.sportybet import load_sportybet_code

    pending = BookingCodeOut(status="pending", note="Preparing", country="ng")
    monkeypatch.setattr(
        "app.services.sportybet._read_booking",
        lambda *_args, **_kwargs: (pending, False),
    )
    booked = []
    monkeypatch.setattr(
        "app.services.sportybet.book_async",
        lambda *args, **kwargs: booked.append(
            (kwargs.get("force"), kwargs.get("day_index"))
        )
        or True,
    )
    out = load_sportybet_code("campaign-1", 2, session_factory=_Session, refresh=True)
    assert out.status == "pending"
    assert out.code is None
    assert booked == [(True, 2)]
    booked.clear()
    later = load_sportybet_code("campaign-1", 2, session_factory=_Session, refresh=False)
    assert later.status == "pending"
    assert booked == []


def test_load_sportybet_code_skips_http_when_ready(monkeypatch):
    from app.schemas import BookingCodeOut
    from app.services.sportybet import load_sportybet_code

    ready = BookingCodeOut(
        status="ready",
        note="Ready",
        country="ng",
        code="ABC12D",
        shareUrl="https://www.sportybet.com/ng/m/share/ABC12D",
    )
    monkeypatch.setattr(
        "app.services.sportybet._read_booking",
        lambda *_args, **_kwargs: (ready, True),
    )
    monkeypatch.setattr(
        "app.services.sportybet.book_campaign_slips_isolated",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("must not book")),
    )
    out = load_sportybet_code("campaign-1", 1, session_factory=_Session)
    assert out.code == "ABC12D"


def test_force_retries_unmapped_skip(db, monkeypatch):
    campaign = _named_campaign(db)
    monkeypatch.setattr("app.services.sportybet.settings.sportybet_enabled", True)
    hits = {"n": 0}

    def get(*_args, **_kwargs):
        hits["n"] += 1
        return {"data": []}

    monkeypatch.setattr("app.services.sportybet._get", get)
    monkeypatch.setattr(
        "app.services.sportybet._post",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("must not share a partial slip")
        ),
    )
    assert book_campaign_slips(db, campaign.id) == 1
    first = hits["n"]
    assert first >= 1
    assert book_campaign_slips(db, campaign.id) == 0
    assert hits["n"] == first
    assert book_campaign_slips(db, campaign.id, force=True) == 1
    assert hits["n"] > first
