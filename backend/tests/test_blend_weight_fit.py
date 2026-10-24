"""The model's share of the headline probability: fitted on priced history, gated against the market."""

import numpy as np
import pytest

from app.modeling import layer_backtest as lb
from app.modeling.pipeline import market_policy


def _sigmoid(x):
    return 1 / (1 + np.exp(-x))


def _records(n, market_noise, model_noise, seed=7):
    """Binary market. The market and the model each see the truth through independent noise."""
    rng = np.random.default_rng(seed)
    truth = rng.normal(0, 1, n)
    rows = []
    for i in range(n):
        p_true = _sigmoid(truth[i])
        p_market = _sigmoid(truth[i] + rng.normal(0, market_noise)) if market_noise else p_true
        p_model = _sigmoid(truth[i] + rng.normal(0, model_noise))
        won = rng.random() < p_true
        rows.append(
            {
                "block": "anchor_fit" if i < n // 2 else "report",
                "actual": "over" if won else "under",
                "date": f"2026-{1 + (i % 6):02d}-{1 + (i % 25):02d}",
                "model": {"over": p_model, "under": 1 - p_model},
                "implied": {"over": p_market, "under": 1 - p_market},
            }
        )
    return rows


def test_weight_is_zero_when_model_adds_nothing():
    result = lb.fit_model_weight(_records(600, 0.0, 0.8), "goals_ou_2.5", 0.35, 100)
    assert result["enabled"] is False
    assert result["model_weight"] == 0.0


def test_weight_is_positive_when_model_has_extra_signal():
    result = lb.fit_model_weight(_records(3000, 0.45, 0.45), "goals_ou_2.5", 0.35, 100)
    assert result["enabled"] is True
    assert 0 < result["model_weight"] <= 0.35
    assert result["interval"][1] < 0
    assert result["loss_blend"] < result["loss_market"]


def test_below_sample_threshold_stays_zero():
    result = lb.fit_model_weight(_records(3000, 0.45, 0.45)[:1500] + [], "goals_ou_2.5", 0.35, 100000)
    assert result["enabled"] is False
    assert result["model_weight"] == 0.0
    assert "need" in result["reason"]


def test_too_few_priced_fixtures_stays_zero():
    result = lb.fit_model_weight(_records(40, 0.45, 0.45), "goals_ou_2.5", 0.35, 100)
    assert result["enabled"] is False
    assert result["model_weight"] == 0.0


def test_weight_never_exceeds_max():
    result = lb.fit_model_weight(_records(3000, 0.45, 0.45), "goals_ou_2.5", 0.2, 100)
    assert result["model_weight"] <= 0.2


def test_fixtures_without_a_price_are_ignored():
    rows = _records(3000, 0.45, 0.45)
    for row in rows[::2]:
        row["implied"] = None
    result = lb.fit_model_weight(rows, "goals_ou_2.5", 0.35, 100)
    assert result["fit_n"] == 750 and result["report_n"] == 750


def test_policy_reads_blend_from_config():
    on = {"markets": {"1x2": {"blend": {"enabled": True, "model_weight": 0.15}}}}
    off = {"markets": {"1x2": {"blend": {"enabled": False, "model_weight": 0.15}}}}
    assert market_policy("1x2", on).model_weight == pytest.approx(0.15)
    assert market_policy("1x2", off).model_weight == 0.0
    assert market_policy("1x2", {}).model_weight == 0.0


def test_mix_is_a_normalised_convex_combination():
    mixed = lb._mix({"a": 0.6, "b": 0.4}, {"a": 0.2, "b": 0.8}, 0.25)
    assert mixed == {"a": pytest.approx(0.5), "b": pytest.approx(0.5)}
