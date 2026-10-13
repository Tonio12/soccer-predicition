from datetime import datetime, timedelta, timezone

import pytest

from app.config import settings
from app.modeling.core import baseline
from app.models import Match, StatObservation
from app.services.corners_form import (
    apply_corner_means,
    apply_possession_squeeze,
    team_corner_rates,
)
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


def _corner_fixture(db):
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
    return match, at


def test_corner_forecast_uses_overall_form_when_the_gate_enables_it(db, monkeypatch):
    match, at = _corner_fixture(db)
    monkeypatch.setattr(
        "app.modeling.pipeline.load_config",
        lambda path=None: {
            "markets": {
                "corners_ou_10.5": {"layers": {"corners_form": {"enabled": True, "scale": 1.0}}}
            }
        },
    )
    forecast = make_forecast(db, match, "corners_ou_10.5", at)
    assert forecast is not None
    form = forecast.evidence["corners_form"]
    assert form["applied"] is True
    assert form["away"]["for"] > 7
    assert forecast.evidence["expected_home"] + forecast.evidence["expected_away"] > 8
    assert forecast.evidence["layers"]["order"] == ["corners_form", "calibration"]
    assert forecast.evidence["validated"] is False


def test_corner_form_is_off_until_the_backtest_enables_it(db, monkeypatch):
    match, at = _corner_fixture(db)
    monkeypatch.setattr("app.modeling.pipeline.load_config", lambda path=None: {})
    forecast = make_forecast(db, match, "corners_ou_10.5", at)
    assert forecast is not None
    assert forecast.evidence["corners_form"] is None
    assert forecast.evidence["layers"]["order"] == ["calibration"]
    assert forecast.evidence["raw_source"] == "baseline"


def test_possession_squeeze_cuts_the_side_without_the_ball():
    lh, la, meta = apply_possession_squeeze(5.0, 8.5, 0.38, 0.62, -1.2)
    assert meta["applied"] is True
    assert meta["favorite"] == "away"
    assert lh < 5.0
    assert la == 8.5
    even_h, even_a, even = apply_possession_squeeze(5.0, 8.5, 0.51, 0.49, -1.2)
    assert even["applied"] is False
    assert even_h == 5.0
    strong_no_ball_h, _, skipped = apply_possession_squeeze(5.0, 8.5, 0.62, 0.38, -1.2)
    assert skipped["skipped"] == "strength_without_the_ball"
    assert strong_no_ball_h == 5.0


def test_barca_possession_reduces_the_other_side_corner_line():
    rows = _sevilla_barca_rows()
    for row in rows:
        if row["home"] == "bar" or row["away"] == "bar":
            row["home_possession"] = 0.68 if row["home"] == "bar" else 0.32
            row["away_possession"] = 0.68 if row["away"] == "bar" else 0.32
        else:
            row["home_possession"] = 0.50
            row["away_possession"] = 0.50
    venue = baseline(
        rows,
        AT,
        "sev",
        "bar",
        settings.count_half_life_days,
        prior=settings.count_shrinkage_prior,
        league=(5.5, 4.5),
    )
    raw_h, raw_a, raw = apply_corner_means(rows, AT, "sev", "bar", venue, club_delta=None)
    squeezed_h, squeezed_a, meta = apply_corner_means(
        rows, AT, "sev", "bar", venue, club_delta=-1.1
    )
    assert raw["possession"]["applied"] is False
    assert meta["possession"]["applied"] is True
    assert squeezed_h < raw_h
    assert squeezed_a == raw_a


def test_same_game_builder_pairs_the_win_with_team_corners():
    from app.schemas import CandidateOut
    from app.services.catalog import same_game_builder

    win = CandidateOut(
        market="1x2",
        family="1x2",
        selection="home",
        label="FC Barcelona win · 70% model probability",
        probability=0.70,
        quotedOdds=1.40,
        book="Bet365",
        status="priced",
        isProMarket=False,
    )
    corners = CandidateOut(
        market="corners_most",
        family="corners",
        selection="home",
        label="FC Barcelona to win corners · 72% model probability",
        probability=0.72,
        quotedOdds=1.50,
        book="Bet365",
        status="priced",
        isProMarket=True,
    )
    overs = CandidateOut(
        market="corners_ou_9.5",
        family="corners",
        selection="over",
        label="Over 9.5 corners · 80% model probability",
        probability=0.80,
        quotedOdds=1.45,
        book="Bet365",
        status="priced",
        isProMarket=True,
    )
    builder = same_game_builder(None, [win, overs, corners])
    assert builder is not None
    assert builder.book == "Bet365"
    assert builder.quotedOdds == pytest.approx(2.1)
    assert "to win corners" in builder.label
    mixed = CandidateOut(**{**corners.model_dump(), "book": "1xBet"})
    assert same_game_builder(None, [win, mixed]) is None
