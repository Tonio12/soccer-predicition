from datetime import timedelta

from test_model_engine import history

from app.config import settings
from app.modeling.data import match_sample
from app.models import Match, StatObservation
from app.services.evidence import now_utc
from app.services.poisson import make_forecast


def _stat(db, match_id, team_id, at, **values):
    db.add(
        StatObservation(
            match_id=match_id,
            team_id=team_id,
            available_at=at,
            source="archive",
            period="regular_time",
            values=values,
            is_demo=False,
        )
    )


def test_shot_sample_keeps_recent_matches_and_drops_old_outliers(db):
    history(db, n=20)
    at = now_utc()
    for i in range(20):
        match_id = f"h{i}"
        kickoff = at - timedelta(days=i + 2)
        shots = 40 if i >= 10 else 8
        saves = 1 if i >= 10 else 4
        for team in ("a", "b"):
            _stat(db, match_id, team, kickoff + timedelta(hours=2), shots=shots, saves=saves)
    db.commit()
    match = db.get(Match, "future")
    sample = match_sample(db, match, at, "shots")
    assert sample["per_team"] == settings.count_history_matches
    assert len(sample["rows"]) <= settings.count_history_matches * 2
    assert max(row["home_value"] for row in sample["rows"]) < 20
    assert sample["coverage"]["home"]["fields"]["shots"] <= settings.count_history_matches
    assert sample["coverage"]["away"]["fields"]["shots"] <= settings.count_history_matches


def test_shot_forecast_uses_recency_gate_not_eight_match_floor(db, monkeypatch):
    history(db, n=6)
    at = now_utc()
    for i in range(6):
        match_id = f"h{i}"
        kickoff = at - timedelta(days=i + 2)
        for team in ("a", "b"):
            _stat(db, match_id, team, kickoff + timedelta(hours=2), shots=10, saves=3)
    db.commit()
    match = db.get(Match, "future")
    match.status = "scheduled"
    db.commit()
    forecast = make_forecast(db, match, "shots_ou_22.5", at)
    assert forecast is not None
    assert forecast.evidence["sufficient_data"] is True
    assert forecast.evidence["selection_policy"]["min_team_matches"] == 5
    assert forecast.evidence["selection_policy"]["half_life_days"] == 45
    assert forecast.artifact_id is None
    assert forecast.evidence["family"] == "shots"


def test_goals_forecast_still_requires_eight_matches(db):
    history(db, n=6)
    at = now_utc()
    match = db.get(Match, "future")
    match.status = "scheduled"
    db.commit()
    forecast = make_forecast(db, match, "1x2", at)
    assert forecast is not None
    assert forecast.evidence["sufficient_data"] is False
    assert forecast.evidence["selection_policy"]["min_team_matches"] == 8
    assert forecast.evidence["selection_policy"]["half_life_days"] == 180
