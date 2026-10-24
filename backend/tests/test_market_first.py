"""Market-first forecasts: the bookmaker consensus is the headline, the model a bounded adjustment."""

from datetime import timedelta

import pytest

from app.models import Match, OddsSnapshot, QuoteEvidence, ResultObservation
from app.modeling.pipeline import MarketPolicy
from app.services.evidence import now_utc
from app.services.poisson import blend_with_market, forecast_basis, make_forecast
from test_model_engine import fixture, history, prices

MODEL = {"home": 0.50, "draw": 0.30, "away": 0.20}
MARKET = {"home": 0.70, "draw": 0.20, "away": 0.10}


@pytest.fixture
def market_first(monkeypatch):
    monkeypatch.setattr("app.config.settings.market_first_enabled", True)


def _priced_future(db):
    history(db)
    match = db.get(Match, "future")
    prices(db, match, "Bet365")
    prices(db, match, "1xBet")
    return match


def test_blend_zero_weight_returns_consensus_exactly():
    assert blend_with_market(MODEL, MARKET, 0.0) == pytest.approx(MARKET)


def test_blend_is_a_convex_combination():
    blended = blend_with_market(MODEL, MARKET, 0.2)
    assert blended["home"] == pytest.approx(0.8 * 0.70 + 0.2 * 0.50)
    assert sum(blended.values()) == pytest.approx(1.0)


def test_blend_clamps_to_the_configured_maximum():
    assert blend_with_market(MODEL, MARKET, 0.9) == pytest.approx(
        blend_with_market(MODEL, MARKET, 0.35)
    )


def test_blend_without_consensus_or_with_other_keys_returns_the_model():
    assert blend_with_market(MODEL, None, 0.2) == MODEL
    assert blend_with_market(MODEL, {"yes": 0.6, "no": 0.4}, 0.2) == MODEL


def test_forecast_basis_values():
    assert forecast_basis(None, MODEL, 0.2) == "model_only"
    assert forecast_basis({"yes": 0.6, "no": 0.4}, MODEL, 0.2) == "model_only"
    assert forecast_basis(MARKET, MODEL, 0.0) == "market"
    assert forecast_basis(MARKET, MODEL, 0.2) == "market+model"


def test_priced_market_is_served_as_the_consensus(db, market_first):
    match = _priced_future(db)
    row = make_forecast(db, match, "1x2", now_utc())
    assert row.evidence["basis"] == "market"
    assert row.evidence["validated"] is False
    assert row.evidence["model_weight"] == 0.0
    for key, value in row.market_probabilities.items():
        assert row.calibrated[key] == pytest.approx(value, abs=1e-9)
    assert row.evidence["market_anchor"]["books"] == 2
    assert row.evidence["market_anchor"]["spread"] == pytest.approx(0.0)


def test_unpriced_market_is_model_only_and_not_validated(db, market_first):
    history(db)
    row = make_forecast(db, db.get(Match, "future"), "1x2", now_utc())
    assert row.evidence["basis"] == "model_only"
    assert row.evidence["validated"] is False


def test_incomplete_market_is_model_only(db, market_first):
    match = _priced_future(db)
    for snapshot in db.query(OddsSnapshot).filter(OddsSnapshot.selection == "away"):
        db.query(QuoteEvidence).filter(QuoteEvidence.quote_id == snapshot.id).delete()
        db.delete(snapshot)
    db.flush()
    row = make_forecast(db, match, "1x2", now_utc())
    assert row.evidence["basis"] == "model_only"


def test_demo_fixture_is_model_only(db, market_first):
    match = _priced_future(db)
    db.query(Match).update({"provider": "bootstrap"})
    db.query(ResultObservation).update({"is_demo": True})
    db.flush()
    row = make_forecast(db, match, "1x2", now_utc())
    assert row is not None  # demo history serves a demo forecast
    assert row.is_demo is True
    assert row.evidence["basis"] == "model_only"


def test_flag_off_keeps_the_current_numbers(db, monkeypatch):
    monkeypatch.setattr("app.config.settings.market_first_enabled", False)
    monkeypatch.setattr("app.config.settings.devig_method", "proportional")
    match = _priced_future(db)
    row = make_forecast(db, match, "1x2", now_utc())
    assert row.evidence["basis"] == "model_only"
    assert row.calibrated["home"] == pytest.approx(0.6057031411240853, abs=1e-6)


def test_positive_weight_gives_market_plus_model(db, market_first, monkeypatch):
    match = _priced_future(db)
    monkeypatch.setattr(
        "app.modeling.pipeline.market_policy",
        lambda market, config=None: MarketPolicy(model_weight=0.2),
    )
    row = make_forecast(db, match, "1x2", now_utc())
    assert row.evidence["basis"] == "market+model"
    assert row.evidence["validated"] is True
    assert row.evidence["model_weight"] == pytest.approx(0.2)
    low, high = sorted([row.market_probabilities["home"], row.raw["home"]])
    assert low < row.calibrated["home"] < high


def test_corners_and_shots_are_always_model_only(db, market_first):
    from app.services.apifootball import _store_book_odds

    match = _priced_future(db)
    _store_book_odds(
        db, match.id, "Bet365",
        [("corners_ou_10.5", "over", 1.9), ("corners_ou_10.5", "under", 1.9)],
        now_utc(), match.id,
    )
    db.flush()
    row = make_forecast(db, match, "corners_ou_10.5", now_utc())
    if row is not None:  # no stored corner history may mean no forecast at all
        assert row.evidence["basis"] == "model_only"


def test_shipped_defaults_are_market_first_with_the_backtested_devig():
    from app.config import Settings

    defaults = Settings(_env_file=None)
    assert defaults.market_first_enabled is True
    assert defaults.devig_method == "shin"
    assert defaults.blend_max_model_weight == pytest.approx(0.35)


def test_artifact_validation_survives_when_market_first_did_not_engage():
    from app.services.poisson import served_validated

    assert served_validated(True, market_first=False, basis="model_only") is True
    assert served_validated(True, market_first=True, basis="market") is False
    assert served_validated(False, market_first=True, basis="market+model") is True
