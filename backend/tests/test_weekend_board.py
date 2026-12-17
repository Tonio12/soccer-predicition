from datetime import datetime, timezone

from test_model_engine import fixture, forecast, prices

from app.services.evidence import now_utc
from app.services.weekend_board import (
    _trivial_total,
    weekend_board,
    weekend_day_keys,
)


def _at(iso: str) -> datetime:
    return datetime.fromisoformat(iso).replace(tzinfo=timezone.utc)


def test_weekend_keys_are_saturday_and_sunday():
    saturday, sunday = weekend_day_keys("UTC", at=_at("2026-09-16T12:00:00"))
    assert saturday == "2026-09-19"
    assert sunday == "2026-09-20"
    saturday, sunday = weekend_day_keys("UTC", at=_at("2026-09-19T08:00:00"))
    assert saturday == "2026-09-19"
    assert sunday == "2026-09-20"
    saturday, sunday = weekend_day_keys("UTC", at=_at("2026-09-20T18:00:00"))
    assert saturday == "2026-09-19"
    assert sunday == "2026-09-20"


def test_trivial_totals_skip_free_rolls():
    forecast = type(
        "F",
        (),
        {
            "market": "goals_ou_6.5",
            "evidence": {"expected_home": 1.8, "expected_away": 1.1},
        },
    )()
    assert _trivial_total(forecast, "under") is True
    assert _trivial_total(forecast, "over") is False
    forecast.market = "goals_ou_2.5"
    assert _trivial_total(forecast, "under") is False
    forecast.market = "goals_ou_0.5"
    assert _trivial_total(forecast, "over") is True
    forecast.market = "corners_ou_9.5"
    assert _trivial_total(forecast, "under") is True


def _weekend_match(db, match_id, day, hour):
    match = fixture(db, match_id, offset=24)
    match.kickoff_utc = datetime.fromisoformat(f"{day}T{hour:02d}:00:00+00:00")
    match.status = "scheduled"
    prices(db, match)
    forecast(db, match)
    return match


def test_weekend_board_curates_each_day_and_both_days(db):
    saturday, sunday = weekend_day_keys("UTC")
    if datetime.fromisoformat(f"{saturday}T12:00:00+00:00") <= now_utc():
        import pytest

        pytest.skip("this weekend’s Saturday kickoffs are no longer pre-match")
    for index, hour in enumerate((12, 14, 16, 18), start=1):
        _weekend_match(db, f"sat-{index}", saturday, hour)
    for index, hour in enumerate((13, 15), start=1):
        _weekend_match(db, f"sun-{index}", sunday, hour)
    db.commit()
    board = weekend_board(db, "UTC")
    assert board.saturday is not None
    assert len(board.saturday.legs) == 4
    assert board.saturday.book == "Bet365"
    assert all(leg.modelP >= 0.70 for leg in board.saturday.legs)
    assert board.sunday is not None
    assert len(board.sunday.legs) == 2
    assert board.weekend is not None
    assert len(board.weekend.legs) == 6
    assert {leg.matchId for leg in board.weekend.legs} == {
        "sat-1",
        "sat-2",
        "sat-3",
        "sat-4",
        "sun-1",
        "sun-2",
    }
    sat_odds = 1.0
    for leg in board.saturday.legs:
        sat_odds *= leg.odds
    assert abs(board.saturday.combinedOdds - sat_odds) < 1e-6
    assert board.weekend.minimumProbability == 0.70


def test_weekend_board_keeps_one_book_and_one_pick_per_match(db):
    saturday, sunday = weekend_day_keys("UTC")
    if datetime.fromisoformat(f"{saturday}T12:00:00+00:00") <= now_utc():
        import pytest

        pytest.skip("this weekend’s Saturday kickoffs are no longer pre-match")
    _weekend_match(db, "sat-a", saturday, 12)
    _weekend_match(db, "sat-b", saturday, 14)
    db.commit()
    board = weekend_board(db, "UTC")
    assert board.saturday is not None
    match_ids = [leg.matchId for leg in board.saturday.legs]
    assert len(match_ids) == len(set(match_ids))
    assert {leg.book for leg in board.saturday.legs} == {"Bet365"}
