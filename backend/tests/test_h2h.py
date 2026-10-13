from datetime import timedelta

from app.services.evidence import now_utc
from app.services.evidence_layers import apply_evidence_layers, apply_support_layer
from app.services.h2h import blend_probabilities, conflicting_selection, empirical_rates


def _meetings(*totals):
    rows = []
    for index, total in enumerate(totals):
        home = total // 2
        away = total - home
        rows.append(
            {
                "fixtureId": str(index),
                "kickoffUtc": f"2026-0{index + 1}-01T00:00:00Z",
                "competition": "La Liga",
                "homeName": "Valencia",
                "awayName": "Alaves",
                "homeApiId": "home-api",
                "awayApiId": "away-api",
                "homeGoals": home,
                "awayGoals": away,
                "totalGoals": total,
            }
        )
    return rows


CONTEXT = {"home_api_id": "home-api", "away_api_id": "away-api"}


def test_empirical_under_15_from_last_meetings():
    meetings = _meetings(1, 0, 1, 3, 2)
    rates, n = empirical_rates(meetings, "goals_ou_1.5")
    assert n == 5
    assert rates["under"] == 0.6
    assert rates["over"] == 0.4


def test_blend_shrinks_over_toward_h2h_without_pinning_it():
    meetings = _meetings(1, 0, 1, 3, 2)
    blended, evidence = blend_probabilities(
        {"over": 0.82, "under": 0.18}, meetings, "goals_ou_1.5"
    )
    assert evidence is not None
    assert evidence["conflict"]["selection"] == "over"
    # Shrunk toward the record, but the team sample still counts: the result
    # sits between the model's 0.82 and the observed 0.4.
    assert 0.4 < blended["over"] < 0.82
    assert abs(sum(blended.values()) - 1.0) < 1e-9


def test_unanimous_meetings_never_produce_certainty():
    """Barcelona v Racing: five straight unders must not imply under is certain."""
    meetings = _meetings(2, 2, 3, 3, 3)
    blended, evidence = blend_probabilities(
        {"over": 0.5646, "under": 0.4354}, meetings, "goals_ou_3.5"
    )
    assert evidence["rates"] == {"over": 0.0, "under": 1.0}
    # Influence is capped, so five straight unders nudge the model without flipping it.
    assert 0.1 < blended["over"] < 0.5646
    assert blended["under"] < 1


def test_two_recent_meetings_move_the_probability():
    meetings = _meetings(0, 1)
    rates, n = empirical_rates(meetings, "goals_ou_1.5")
    assert n == 2
    assert rates == {"over": 0.0, "under": 1.0}
    blended, evidence = blend_probabilities(
        {"over": 0.71, "under": 0.29}, meetings, "goals_ou_1.5"
    )
    assert evidence["meetings"] == 2
    assert evidence["conflict"] is None
    assert blended["over"] < 0.71
    assert abs(sum(blended.values()) - 1.0) < 1e-9


def test_one_recent_meeting_does_not_move_the_probability():
    assert empirical_rates(_meetings(0), "goals_ou_1.5") is None


def test_stale_meetings_do_not_inform_the_layer():
    """Four meetings from 2010–2012 plus one recent leaves too small a sample."""
    meetings = _meetings(2, 3, 3, 3)
    for index, meeting in enumerate(meetings):
        meeting["kickoffUtc"] = f"201{index}-05-01T00:00:00Z"
    meetings.append(_meetings(2)[0])
    assert empirical_rates(meetings, "goals_ou_3.5") is None
    probs = {"over": 0.5646, "under": 0.4354}
    blended, evidence = blend_probabilities(probs, meetings, "goals_ou_3.5")
    assert evidence is None
    assert blended == probs


def test_1x2_uses_h2h_when_one_side_dominates():
    meetings = []
    for index, (home, away) in enumerate(((2, 0), (1, 0), (3, 1), (0, 0), (2, 1))):
        meetings.append(
            {
                "fixtureId": str(index),
                "kickoffUtc": f"2026-0{index + 1}-01T00:00:00Z",
                "homeName": "Home",
                "awayName": "Away",
                "homeApiId": "home-api",
                "awayApiId": "away-api",
                "homeGoals": home,
                "awayGoals": away,
                "totalGoals": home + away,
            }
        )
    blended, evidence = blend_probabilities(
        {"home": 0.2, "draw": 0.2, "away": 0.6}, meetings, "1x2", CONTEXT
    )
    assert evidence["conflict"]["selection"] == "away"
    # The capped blend moves toward the history but cannot override a 60% model view.
    assert blended["home"] > 0.2
    assert blended["away"] < 0.6


def test_support_layer_noops_without_shot_coverage(db):
    from test_model_engine import fixture

    match = fixture(db, id="layers-empty")
    probs = {"over": 0.8, "under": 0.2}
    out, layer = apply_support_layer(
        db, match, "goals_ou_2.5", probs, now_utc(), demo=False
    )
    assert out == probs
    assert layer["applied"] is False
    assert layer["skipped"] == "insufficient_support_coverage"


def test_support_layer_shrinks_high_over_when_shots_imply_low_scoring(db):
    from app.models import Match, ResultObservation, StatObservation
    from test_model_engine import fixture

    match = fixture(db, id="layers-shots")
    at = now_utc()
    # Low-shot, low-goal history for both sides → support implies fewer goals.
    for i in range(6):
        mid = f"ls-{i}"
        kickoff = at - timedelta(days=i + 1)
        home_id, away_id = ("a", "c") if i % 2 == 0 else ("b", "d")
        if i >= 3:
            home_id, away_id = ("c", "a") if i % 2 == 0 else ("d", "b")
        home_score = 0 if i % 3 else 1
        away_score = 0
        db.add(
            Match(
                id=mid,
                competition_id="league",
                home_team_id=home_id,
                away_team_id=away_id,
                kickoff_utc=kickoff,
                status="finished",
                updated_at=at,
                provider="football-data",
                home_score=home_score,
                away_score=away_score,
            )
        )
        db.flush()
        db.add(
            ResultObservation(
                match_id=mid,
                available_at=kickoff + timedelta(hours=2),
                source="archive",
                status="finished",
                home_score=home_score,
                away_score=away_score,
                is_demo=False,
            )
        )
        for team_id, shots in ((home_id, 8), (away_id, 7)):
            db.add(
                StatObservation(
                    match_id=mid,
                    team_id=team_id,
                    available_at=kickoff + timedelta(hours=2),
                    source="archive",
                    values={"shots": shots},
                    is_demo=False,
                )
            )
    db.commit()
    future = db.get(Match, "layers-shots")
    probs = {"over": 0.85, "under": 0.15}
    out, layer = apply_support_layer(
        db, future, "goals_ou_2.5", probs, at, demo=False
    )
    assert layer["applied"] is True
    assert layer["weight"] > 0
    assert out["over"] < probs["over"]


def test_apply_evidence_layers_records_gates(db, monkeypatch):
    from test_model_engine import fixture

    match = fixture(db, id="layers-gate")
    meetings = _meetings(1, 0, 1, 3, 2)

    monkeypatch.setattr(
        "app.services.evidence_layers.load_meetings",
        lambda db, match, at=None: meetings,
    )
    monkeypatch.setattr(
        "app.services.evidence_layers.fixture_context",
        lambda db, match: CONTEXT,
    )
    monkeypatch.setattr(
        "app.services.evidence_layers.apply_support_layer",
        lambda *args, **kwargs: (
            {"over": 0.82, "under": 0.18},
            {"applied": False, "weight": 0.0, "skipped": "insufficient_support_coverage"},
        ),
    )
    probs, layers = apply_evidence_layers(
        db,
        match,
        "goals_ou_1.5",
        {"over": 0.82, "under": 0.18},
        now_utc(),
        sufficient_data=True,
    )
    assert layers["gates"]["h2hConflictSelection"] == "over"
    assert 0.4 < probs["over"] < 0.82
    assert layers["h2h"]["applied"] is True


def test_corners_h2h_uses_meeting_stats_when_present():
    meetings = []
    for index, total in enumerate((7, 8, 6, 12, 11)):
        meetings.append(
            {
                "fixtureId": str(index),
                "kickoffUtc": f"2026-0{index + 1}-01T00:00:00Z",
                "homeApiId": "home-api",
                "awayApiId": "away-api",
                "homeGoals": 1,
                "awayGoals": 0,
                "totalGoals": 1,
                "homeStats": {"corners": total // 2},
                "awayStats": {"corners": total - total // 2},
            }
        )
    rates, n = empirical_rates(meetings, "corners_ou_9.5", CONTEXT)
    assert n == 5
    assert rates["under"] == 0.6
    assert conflicting_selection(meetings, "corners_ou_9.5", "over", CONTEXT)


def test_corners_unchanged_without_meeting_stats():
    meetings = _meetings(1, 0, 1, 3, 2)
    assert empirical_rates(meetings, "corners_ou_9.5", CONTEXT) is None


def test_enrich_h2h_statistics_stores_meeting_stats(db, monkeypatch):
    from datetime import timedelta
    from unittest.mock import patch

    from app.models import HeadToHeadSnapshot, Match
    from app.services.h2h import enrich_h2h_statistics
    from test_model_engine import fixture

    match = fixture(db, id="h2h-stats")
    at = now_utc()
    db.add(
        HeadToHeadSnapshot(
            match_id=match.id,
            fetched_at=at,
            source="api-football",
            home_api_id="10",
            away_api_id="20",
            meetings=[
                {
                    "fixtureId": "999",
                    "kickoffUtc": (at - timedelta(days=30)).isoformat(),
                    "homeName": "A",
                    "awayName": "B",
                    "homeApiId": "10",
                    "awayApiId": "20",
                    "homeGoals": 1,
                    "awayGoals": 0,
                    "totalGoals": 1,
                }
            ],
        )
    )
    db.commit()

    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "response": [
                    {
                        "team": {"id": 10},
                        "statistics": [
                            {"type": "Corner Kicks", "value": 5},
                            {"type": "Total Shots", "value": 12},
                        ],
                    },
                    {
                        "team": {"id": 20},
                        "statistics": [
                            {"type": "Corner Kicks", "value": 3},
                            {"type": "Total Shots", "value": 8},
                        ],
                    },
                ]
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, *args, **kwargs):
            return FakeResp()

    monkeypatch.setattr("app.services.h2h.settings.api_football_key", "x")
    monkeypatch.setattr("app.services.h2h.settings.h2h_statistics_request_limit", 5)
    with patch("app.services.h2h.httpx.Client", FakeClient):
        updated = enrich_h2h_statistics(db, db.get(Match, "h2h-stats"))
    assert updated == 1
    row = db.get(HeadToHeadSnapshot, "h2h-stats")
    assert row.meetings[0]["homeStats"]["corners"] == 5.0
    assert row.meetings[0]["awayStats"]["shots"] == 8.0
