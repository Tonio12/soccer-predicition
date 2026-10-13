from datetime import datetime, timedelta, timezone

from app.config import settings
from app.modeling.core import market_probabilities, score_grid
from app.services.count_mismatch import (
    adjust_count_means,
    form_ppg_delta,
    mismatch_signal,
    mismatch_under_reason,
)


def _kickoff(days_ago: int):
    return datetime(2026, 9, 16, tzinfo=timezone.utc) - timedelta(days=days_ago)


def _rows(team, results, opponent="z"):
    rows = []
    for index, (scored, conceded) in enumerate(results):
        home = index % 2 == 0
        rows.append(
            {
                "home": team if home else opponent,
                "away": opponent if home else team,
                "kickoff": _kickoff(index + 1),
                "home_value": scored if home else conceded,
                "away_value": conceded if home else scored,
            }
        )
    return rows


def test_form_ppg_flags_a_mismatch():
    home = _rows("a", ((3, 0), (2, 0), (4, 1), (2, 1), (3, 0)))
    away = _rows("b", ((0, 2), (1, 3), (0, 1), (0, 2), (1, 2)), opponent="y")
    delta = form_ppg_delta(home + away, "a", "b")
    assert delta is not None
    assert delta > 0.4


def test_even_form_is_not_a_mismatch():
    rows = _rows("a", ((1, 1), (2, 1), (1, 2), (0, 0), (2, 2)), opponent="b")
    assert abs(form_ppg_delta(rows, "a", "b") or 0) < 0.2


def test_favorite_shot_rate_is_not_capped_against_a_weak_side():
    lh, la, meta = adjust_count_means(12.0, 8.0, 0.6, "shots")
    assert meta["applied"] is True
    assert meta["favorite"] == "home"
    assert lh > 12.0
    assert la == 8.0
    raw = market_probabilities(score_grid(12.0, 8.0), "shots_ou_31.5")
    boosted = market_probabilities(
        score_grid(lh, la, 0.0, meta["dispersion"]), "shots_ou_31.5"
    )
    assert boosted["under"] < raw["under"]


def test_even_matchup_keeps_the_sample_rate():
    lh, la, meta = adjust_count_means(12.0, 8.0, 0.05, "shots")
    assert meta["applied"] is False
    assert lh == 12.0
    assert la == 8.0


def test_favorite_goal_rate_is_not_capped_against_a_weak_side():
    lh, la, meta = adjust_count_means(1.8, 1.1, 0.8, "goals")
    assert meta["applied"] is True
    assert meta["favorite"] == "home"
    assert lh > 1.8
    assert la == 1.1
    raw = market_probabilities(score_grid(1.8, 1.1), "goals_ou_2.5")
    boosted = market_probabilities(
        score_grid(lh, la, 0.0, meta["dispersion"]), "goals_ou_2.5"
    )
    assert boosted["under"] < raw["under"]


def test_corners_family_is_not_inflated():
    lh, la, meta = adjust_count_means(6.0, 4.0, 0.8, "corners")
    assert meta["applied"] is False
    assert meta["skipped"] == "family_without_blowout_tail"
    assert lh == 6.0
    assert la == 4.0


def test_mismatch_signal_prefers_the_larger_gap():
    rows = _rows("a", ((3, 0), (3, 0), (2, 0), (2, 0), (3, 1))) + _rows(
        "b", ((0, 2), (0, 3), (1, 2), (0, 1), (0, 2)), opponent="y"
    )
    signal = mismatch_signal({"ppg_delta": 0.1}, rows, "a", "b")
    assert signal > 0.3


def test_close_under_is_withheld_when_the_favorite_can_overproduce():
    forecast = type(
        "F",
        (),
        {
            "market": "shots_ou_31.5",
            "evidence": {
                "expected_home": 22.0,
                "expected_away": 8.0,
                "mismatch": {"applied": True},
            },
        },
    )()
    assert mismatch_under_reason(forecast, "under") == "mismatch_under_uncapped"
    assert mismatch_under_reason(forecast, "over") is None
    forecast.market = "shots_ou_45.5"
    assert mismatch_under_reason(forecast, "under") is None
    forecast.market = "goals_ou_2.5"
    forecast.evidence["expected_home"] = 2.4
    forecast.evidence["expected_away"] = 0.8
    assert mismatch_under_reason(forecast, "under") == "mismatch_under_uncapped"
    forecast.market = "corners_ou_3.5"
    assert mismatch_under_reason(forecast, "under") is None
    forecast.market = "corners_ou_9.5"
    assert mismatch_under_reason(forecast, "under") is None


def test_blowout_does_not_cap_the_favorite_at_mixed_opposition_form():
    raw = market_probabilities(score_grid(3.09, 0.88), "goals_ou_7.5")
    lh, la, meta = adjust_count_means(3.09, 0.88, 1.94, "goals")
    assert meta["applied"] is True
    assert meta["blowout"] is True
    assert meta["boost"] > settings.count_mismatch_boost_cap
    assert lh > 6.0
    assert la == 0.88
    boosted = market_probabilities(
        score_grid(lh, la, 0.0, meta["dispersion"]), "goals_ou_7.5"
    )
    assert raw["under"] > 0.8
    assert boosted["under"] < raw["under"] - 0.2
    modest_h, _, modest = adjust_count_means(3.09, 0.88, 0.6, "goals")
    assert modest["blowout"] is False
    assert modest["boost"] <= settings.count_mismatch_boost_cap
    assert modest_h < lh


def test_blowout_under_is_withheld_even_on_a_high_line():
    forecast = type(
        "F",
        (),
        {
            "market": "goals_ou_7.5",
            "evidence": {
                "expected_home": 4.3,
                "expected_away": 1.2,
                "mismatch": {"applied": True, "mismatch": 1.94},
            },
        },
    )()
    assert mismatch_under_reason(forecast, "under") == "mismatch_under_uncapped"
    assert mismatch_under_reason(forecast, "over") is None
    forecast.market = "corners_ou_7.5"
    assert mismatch_under_reason(forecast, "under") is None
    forecast.evidence["mismatch"] = {"applied": True, "mismatch": 0.4, "blowout": False}
    forecast.market = "goals_ou_7.5"
    assert mismatch_under_reason(forecast, "under") is None
