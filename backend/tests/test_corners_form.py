from datetime import datetime, timedelta, timezone

from app.config import settings
from app.modeling.core import baseline
from app.models import Match, StatObservation
from app.services.corners_form import apply_corner_means, team_corner_rates
from app.services.evidence import now_utc
from app.services.poisson import make_forecast
from test_model_engine import history


AT = datetime(2026, 9, 18, tzinfo=timezone.utc)


def _row(match_id, home, away, home_corners, away_corners, days):
    return {
        "id": match_id,
        "home": home,
        "away": away,
        "home_value": home_corners,
        "away_value": away_corners,
        "kickoff": AT - timedelta(days=days),
        "available_at": AT - timedelta(days=days),
        "observation_ids": [match_id],
    }


def _sevilla_barca_rows():
    # Same recent strip that produced venue-only ~3.8 Barcelona corners.
    return [
        _row("s1", "dep", "sev", 4, 4, 2),
        _row("s2", "sev", "val", 6, 4, 7),
        _row("s3", "esp", "sev", 0, 4, 12),
        _row("s4", "sev", "atm", 4, 2, 20),
        _row("s5", "ath", "sev", 10, 3, 27),
        _row("s6", "sev", "ray", 1, 2, 34),
        _row("b1", "bar", "rac", 18, 0, 2),
        _row("b2", "lev", "bar", 3, 5, 5),
        _row("b3", "bar", "fey", 4, 1, 9),
        _row("b4", "val", "bar", 1, 4, 12),
        _row("b5", "bar", "ray", 9, 5, 18),
        _row("b6", "bar", "ath", 12, 5, 22),
    ]


def test_corner_rates_use_every_venue():
    rows = _sevilla_barca_rows()
    barca = team_corner_rates(rows, "bar", AT, settings.count_half_life_days)
    assert barca["matches"] == 6
    assert barca["for"] > 7.5


def test_overall_corners_do_not_treat_barcelona_as_a_four_corner_away_side():
    rows = _sevilla_barca_rows()
    venue = baseline(
        rows,
        AT,
        "sev",
        "bar",
        settings.count_half_life_days,
        prior=settings.count_shrinkage_prior,
        league=(5.5, 4.5),
    )
    lh, la, meta = apply_corner_means(rows, AT, "sev", "bar", venue)
    assert meta["applied"] is True
    assert venue[1] < 5.0
    assert la > venue[1]
    assert lh + la > 8.5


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


def test_corner_forecast_uses_overall_form(db):
    history(db, n=6)
    at = now_utc()
    for i in range(6):
        match_id = f"h{i}"
        kickoff = at - timedelta(days=i + 2)
        # Team b wins many corners even in the two away games (odd i: b is away).
        home_corners = 4 if i % 2 == 0 else 3
        away_corners = 12 if i % 2 == 0 else 11
        _stat(
            db,
            match_id,
            "a" if i % 2 == 0 else "b",
            kickoff + timedelta(hours=2),
            corners=home_corners,
            shots=10,
        )
        _stat(
            db,
            match_id,
            "b" if i % 2 == 0 else "a",
            kickoff + timedelta(hours=2),
            corners=away_corners if i % 2 == 0 else 3,
            shots=10,
        )
    db.commit()
    match = db.get(Match, "future")
    match.status = "scheduled"
    db.commit()
    forecast = make_forecast(db, match, "corners_ou_10.5", at)
    assert forecast is not None
    form = forecast.evidence["corners_form"]
    assert form["applied"] is True
    assert form["away"]["for"] > 7
    assert forecast.evidence["expected_home"] + forecast.evidence["expected_away"] > 8
    assert forecast.evidence["evaluation_mode"] == "corners_form"
