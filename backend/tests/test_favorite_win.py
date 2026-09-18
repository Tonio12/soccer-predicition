from datetime import timedelta

from app.models import Forecast, Match
from app.services.apifootball import _store_book_odds
from app.services.catalog import assemble_bundle
from app.services.evidence import now_utc
from app.services.favorite_win import (
    clear_favorite_side,
    consistent_favorite_side,
    wins_consistently,
)
from test_model_engine import fixture


def test_clear_favorite_is_the_win_not_a_draw_or_coin_flip():
    assert clear_favorite_side({"home": 0.64, "draw": 0.18, "away": 0.18}) == "home"
    assert clear_favorite_side({"home": 0.18, "draw": 0.18, "away": 0.64}) == "away"
    assert clear_favorite_side({"home": 0.50, "draw": 0.25, "away": 0.25}) is None
    assert clear_favorite_side({"home": 0.40, "draw": 0.35, "away": 0.25}) is None
    assert clear_favorite_side({"home": 0.22, "draw": 0.56, "away": 0.22}) is None


def test_wins_consistently_needs_a_winning_strip():
    assert wins_consistently({"played": 5, "wins": 5, "draws": 0, "losses": 0})
    assert wins_consistently({"played": 5, "wins": 4, "draws": 0, "losses": 1})
    assert not wins_consistently({"played": 5, "wins": 3, "draws": 1, "losses": 1})
    assert not wins_consistently({"played": 4, "wins": 4, "draws": 0, "losses": 0})


def _win_strip(db, team, opponent, at, count=5):
    for index in range(count):
        db.add(
            Match(
                id=f"win-{team}-{index}",
                competition_id="league",
                home_team_id=team,
                away_team_id=opponent,
                kickoff_utc=at - timedelta(days=index + 1),
                status="finished",
                updated_at=at,
                provider="football-data",
                home_score=2,
                away_score=0,
            )
        )


def _mixed_strip(db, team, opponent, at):
    for index, (gf, ga) in enumerate(((2, 0), (0, 1), (1, 1), (0, 2), (2, 1))):
        db.add(
            Match(
                id=f"mix-{team}-{index}",
                competition_id="league",
                home_team_id=team,
                away_team_id=opponent,
                kickoff_utc=at - timedelta(days=index + 1),
                status="finished",
                updated_at=at,
                provider="football-data",
                home_score=gf,
                away_score=ga,
            )
        )


def _priced_forecasts(db, match, at, *, home=0.18, draw=0.18, away=0.64, over=0.82):
    db.add(
        Forecast(
            match_id=match.id,
            market="1x2",
            generated_at=at,
            data_cutoff=at,
            model_version="test",
            raw={"home": home, "draw": draw, "away": away},
            calibrated={"home": home, "draw": draw, "away": away},
            lower={"home": max(0.05, home - 0.05), "draw": max(0.05, draw - 0.05), "away": max(0.05, away - 0.05)},
            is_demo=False,
            evidence={"validated": True, "sufficient_data": True},
        )
    )
    db.add(
        Forecast(
            match_id=match.id,
            market="goals_ou_1.5",
            generated_at=at,
            data_cutoff=at,
            model_version="test",
            raw={"over": over, "under": 1 - over},
            calibrated={"over": over, "under": 1 - over},
            lower={"over": over - 0.05, "under": 1 - over - 0.05},
            is_demo=False,
            evidence={"validated": True, "sufficient_data": True},
        )
    )
    _store_book_odds(
        db,
        match.id,
        "Bet365",
        [
            ("1x2", "home", 8.0 if away > home else 1.30),
            ("1x2", "draw", 5.0),
            ("1x2", "away", 1.30 if away > home else 8.0),
            ("goals_ou_1.5", "over", 1.20),
            ("goals_ou_1.5", "under", 4.50),
        ],
        at,
        match.id,
    )


def test_consistent_favorite_needs_both_the_model_and_the_win_strip(db):
    match = fixture(db, id="future")
    at = now_utc()
    _win_strip(db, "b", "c", at)
    db.commit()
    calibrated = {"home": 0.18, "draw": 0.18, "away": 0.64}
    assert consistent_favorite_side(db, match, calibrated) == "away"
    _mixed_strip(db, "a", "c", at)
    db.commit()
    assert (
        consistent_favorite_side(db, match, {"home": 0.64, "draw": 0.18, "away": 0.18})
        is None
    )


def test_headline_uses_the_win_when_the_favourite_keeps_winning(db):
    match = fixture(db, id="future")
    at = now_utc()
    _win_strip(db, "b", "c", at)
    _priced_forecasts(db, match, at)
    db.commit()
    bundle = assemble_bundle(db, match, compact=True)
    assert bundle.headlinePick is not None
    assert bundle.headlinePick.market == "1x2"
    assert bundle.headlinePick.selection == "away"
    assert bundle.headlinePick.label.startswith("b win")


def test_headline_stays_on_the_total_when_the_favourite_is_not_winning(db):
    match = fixture(db, id="future-mixed")
    at = now_utc()
    _mixed_strip(db, "b", "c", at)
    _priced_forecasts(db, match, at)
    db.commit()
    bundle = assemble_bundle(db, match, compact=True)
    assert bundle.headlinePick is not None
    assert bundle.headlinePick.market == "goals_ou_1.5"
    assert bundle.headlinePick.selection == "over"
