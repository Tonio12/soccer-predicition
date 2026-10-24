"""Ranked probability score and the bookmaker benchmark interval."""

import pytest

from app.modeling.evaluation import benchmark_interval, probability_metrics, rps


def test_perfect_forecast_scores_zero():
    assert rps({"home": 1, "draw": 0, "away": 0}, "home") == 0.0


def test_worst_forecast_scores_one():
    assert rps({"home": 0, "draw": 0, "away": 1}, "home") == 1.0


def test_draw_example():
    p = {"home": 0.5, "draw": 0.3, "away": 0.2}
    assert rps(p, "draw") == pytest.approx(0.145)


def test_two_outcome_market_uses_sorted_keys():
    assert rps({"over": 0.7, "under": 0.3}, "over") == pytest.approx(0.09)


def test_explicit_order_is_respected():
    p = {"a": 0.2, "b": 0.3, "c": 0.5}
    assert rps(p, "a", order=["c", "b", "a"]) == pytest.approx(
        ((0.5 - 0) ** 2 + (0.8 - 0) ** 2) / 2
    )


def test_metrics_report_mean_rps_and_none_when_empty():
    assert probability_metrics([])["rps"] is None
    record = {
        "p": {"home": 0.5, "draw": 0.3, "away": 0.2},
        "actual": "draw",
        "date": "2026-01-01",
    }
    assert probability_metrics([record])["rps"] == pytest.approx(0.145)


def test_benchmark_interval_compares_against_bookmaker_key():
    records = []
    for day in range(1, 31):
        records.append(
            {
                "p": {"home": 0.8, "draw": 0.1, "away": 0.1},
                "bookmaker": {"home": 0.5, "draw": 0.25, "away": 0.25},
                "actual": "home",
                "date": f"2026-02-{day:02d}",
            }
        )
    low, high = benchmark_interval(records)
    assert high < 0  # the better forecast beats the bookmaker on every day
