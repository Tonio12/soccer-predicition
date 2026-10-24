"""Campaign legs: validated forecasts, value at the lower bound, fresh prices."""

import pytest

from app.config import settings
from app.models import Forecast
from app.services import campaigns
from app.services.campaigns import (
    _match_ranked_picks,
    create_campaign,
    joint_probability,
    leg_correlation_discount,
    serialize_campaign,
)
from app.services.evidence import now_utc
from app.services.quotes import screen_selection
from test_model_engine import fixture, forecast, prices


def _unvalidated(db, match):
    f = forecast(db, match)
    db.expunge(f)
    row = Forecast(
        match_id=match.id, market=f.market, generated_at=now_utc(),
        data_cutoff=now_utc(), model_version="baseline", raw=f.raw,
        calibrated=f.calibrated, lower=f.lower, is_demo=False,
        evidence={"validated": False, "sufficient_data": True},
    )
    db.add(row)
    db.flush()
    return row


def test_early_estimates_fill_campaigns_but_the_strict_pool_still_excludes_them(db):
    assert settings.campaign_require_validated is True
    for mid in ("plain-a", "plain-b"):
        match = fixture(db, mid)
        prices(db, match)
        _unvalidated(db, match)
    db.commit()
    from app.models import Match

    assert _match_ranked_picks(db, db.get(Match, "plain-a")) == []
    # The ranked flow includes early estimates in goals, 1X2 and BTTS, labelled as such.
    campaign = create_campaign(db, 2.0, 1, "UTC")
    legs = serialize_campaign(db, campaign, "UTC").legs
    assert len(legs) == 2 and all(leg.validated is False for leg in legs)


def test_validated_forecasts_still_build_a_slip(db):
    for mid in ("valid-a", "valid-b"):
        match = fixture(db, mid)
        prices(db, match)
        forecast(db, match)
    db.commit()
    campaign = create_campaign(db, 2.0, 1, "UTC")
    output = serialize_campaign(db, campaign, "UTC")
    assert len(output.legs) == 2
    assert all(leg.validated for leg in output.legs)


def test_leg_needs_value_at_the_calibrated_lower_bound(db, monkeypatch):
    match = fixture(db, "thin-value")
    prices(db, match)
    forecast(db, match)
    db.commit()
    assert _match_ranked_picks(db, match)
    # 0.75 lower bound at 1.414 is 6% value; demanding 10% removes the leg.
    monkeypatch.setattr(settings, "selection_min_ev", 0.10)
    assert _match_ranked_picks(db, match) == []


def _age_capture(db, minutes):
    from datetime import timedelta

    from app.models import OddsSnapshot

    for row in db.query(OddsSnapshot):
        row.captured_at = now_utc() - timedelta(minutes=minutes)
    db.commit()


def test_price_age_counts_from_our_capture_not_the_bookmakers_last_change(db, monkeypatch):
    match = fixture(db, "stable-price")
    prices(db, match, age=48 * 60)  # the bookmaker last changed this price two days ago
    forecast(db, match)
    db.commit()
    monkeypatch.setattr(settings, "odds_max_age_minutes", 0)
    assert len(_match_ranked_picks(db, match)) == 1  # but we re-read it just now


def test_leg_needs_odds_newer_than_the_campaign_age(db, monkeypatch):
    match = fixture(db, "old-price")
    prices(db, match, age=7 * 60)
    forecast(db, match)
    db.commit()
    _age_capture(db, 7 * 60)
    monkeypatch.setattr(settings, "odds_max_age_minutes", 0)
    assert _match_ranked_picks(db, match) == []
    monkeypatch.setattr(settings, "campaign_odds_max_age_minutes", 8 * 60)
    assert len(_match_ranked_picks(db, match)) == 1


def test_joint_probability_uses_the_estimated_discount(monkeypatch):
    monkeypatch.setattr(
        "app.modeling.pipeline.load_config",
        lambda path=None: {"correlation": {"lower_95": 0.9}},
    )
    assert leg_correlation_discount() == (0.9, "estimated")
    assert joint_probability([0.8, 0.8, 0.8]) == pytest.approx(0.8**3 * 0.9**2)


def test_joint_probability_never_inflates_and_falls_back_to_judgement(monkeypatch):
    monkeypatch.setattr(
        "app.modeling.pipeline.load_config",
        lambda path=None: {"correlation": {"lower_95": 1.2}},
    )
    assert leg_correlation_discount()[0] == 1.0
    monkeypatch.setattr("app.modeling.pipeline.load_config", lambda path=None: {})
    factor, source = leg_correlation_discount()
    assert (factor, source) == (settings.campaign_leg_correlation_discount, "judgement")
    assert joint_probability([0.7]) == pytest.approx(0.7)
    assert joint_probability([]) is None
    assert "judgement" in campaigns._probability_assumption()


def test_campaign_record_bins_legs_and_prices_tickets(db):
    from datetime import timedelta

    from app.models import CampaignLeg, CampaignLegEvidence, Campaign, Settlement
    from app.modeling.reporting import campaign_record

    match = fixture(db, "record")
    batches = prices(db, match)
    f = forecast(db, match)
    quote = batches[("Bet365", "1x2")]["home"]
    from app.services.campaigns import ensure_template

    db.add(Campaign(id="c1", template_id=ensure_template(db).id, status="active", day_count=2, created_at=now_utc()))
    db.flush()
    for day, status, multiplier, p in ((1, "won", 1.5, 0.82), (1, "won", 1.4, 0.72), (2, "lost", 0.0, 0.78)):
        leg = CampaignLeg(campaign_id="c1", day_index=day, match_id=match.id, label="x", market="1x2", probability=p, fair_odds=1.5, status=status)
        db.add(leg)
        db.flush()
        db.add(CampaignLegEvidence(leg_id=leg.id, forecast_id=f.id, quote_id=quote.id, selection="home", book="Bet365", published_at=now_utc() - timedelta(days=3 - day), kickoff_utc=match.kickoff_utc, policy_version="t", probability_lower=p - 0.05))
        db.add(Settlement(leg_id=leg.id, settled_at=now_utc(), status=status, return_multiplier=multiplier, evidence={}))
    db.flush()
    record = campaign_record(db)
    assert record["settled_legs"] == 3
    assert record["leg_hit_rate"] == pytest.approx(2 / 3)
    assert record["tickets"] == 2
    assert record["ticket_hit_rate"] == 0.5
    assert record["ticket_return_per_unit"] == pytest.approx((1.5 * 1.4 + 0.0) / 2 - 1)
    by_bin = {tuple(b["bin"]): b["n"] for b in record["leg_bins"]}
    assert by_bin[(0.70, 0.75)] == 1 and by_bin[(0.80, 0.85)] == 1


def test_market_cards_state_validation_status():
    from types import SimpleNamespace

    from app.services.markets import model_status_factor

    assert model_status_factor(SimpleNamespace(evidence={"validated": True}))["explanation"].startswith("Tested on past results")
    assert "Early estimate" in model_status_factor(SimpleNamespace(evidence={}))["explanation"]


def test_layer_copy_lists_only_applied_gated_layers():
    from app.services.poisson import _layers_copy

    text = _layers_copy({
        "order": ["mismatch", "h2h", "calibration"],
        "mismatch": {"applied": True},
        "h2h": {"applied": False},
        "calibration": {"market_weight": 0.3, "temperature": 1.0},
    })
    assert text == "backtest-gated layers: mismatch · market weight 0.3"
    assert "no extra layers" in _layers_copy({"order": ["calibration"], "calibration": {}})


def _market_forecast(db, match, p=0.72):
    from test_board import _market_forecast as make

    return make(db, match, p)


def test_market_legs_are_eligible_for_the_strict_pool_without_the_early_estimate_switch(db):
    from app.models import Match

    match = fixture(db, "mk-a")
    prices(db, match)
    _market_forecast(db, match, 0.72)
    db.commit()
    picks = _match_ranked_picks(db, db.get(Match, "mk-a"))
    assert picks and all(p.basis == "market" for p in picks)
    assert all(p.model_p >= 0.70 for p in picks)


def test_market_leg_below_the_seventy_percent_floor_is_excluded(db):
    from app.models import Match

    match = fixture(db, "mk-b")
    prices(db, match)
    _market_forecast(db, match, 0.65)
    db.commit()
    assert _match_ranked_picks(db, db.get(Match, "mk-b")) == []


def test_market_basis_skips_the_value_rule_but_model_only_keeps_it(db):
    match = fixture(db, "mk-c")
    batches = prices(db, match)
    quote = batches[("Bet365", "1x2")]["home"]
    market = _market_forecast(db, match, 0.72)
    # price 1.414 x lower bound 0.67 is below 1.02: only a market pick may pass anyway
    assert screen_selection(match, market, "home", quote, batches, require_value=True) is None
    model_only = _unvalidated(db, match)
    model_only.lower = {"home": 0.60, "draw": 0.07, "away": 0.03}
    assert screen_selection(match, model_only, "home", quote, batches, require_value=True) == "insufficient_value"


def test_withhold_screens_still_apply_to_bookmaker_based_picks(db, monkeypatch):
    match = fixture(db, "mk-w")
    batches = prices(db, match)
    quote = batches[("Bet365", "1x2")]["home"]
    market = _market_forecast(db, match, 0.72)
    assert screen_selection(match, market, "home", quote, batches) is None
    for module, name, reason in (
        ("app.services.selection_preference", "selection_withhold_reason", "btts_no_difficult"),
        ("app.services.count_mismatch", "mismatch_under_reason", "mismatch_under"),
        ("app.services.goals_ou_form", "goals_over_reason", "tight_over"),
    ):
        monkeypatch.setattr(f"{module}.{name}", lambda *args, _r=reason: _r)
        assert screen_selection(match, market, "home", quote, batches) == reason
        monkeypatch.undo()
    market.evidence = dict(market.evidence, h2h_conflict_selection="home")
    assert screen_selection(match, market, "home", quote, batches) == "h2h_conflict"
