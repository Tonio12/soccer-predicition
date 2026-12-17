"""The basis reaches the API: status wording, candidate labels, slip flags, schemas."""

from types import SimpleNamespace

from test_board import _market_forecast, cand
from test_model_engine import fixture, prices

from app.models import Match
from app.schemas import CampaignLegOut, CandidateOut, HeadlinePickOut, PredictionOut
from app.services import board
from app.services.catalog import _selection_candidates
from app.services.evidence import now_utc
from app.services.markets import model_status_factor
from app.services.quotes import latest_batches


def _forecast(basis=None, validated=False):
    evidence = {"validated": validated}
    if basis:
        evidence["basis"] = basis
    return SimpleNamespace(evidence=evidence)


def test_status_wording_for_each_basis():
    market = model_status_factor(_forecast("market"))["explanation"]
    assert "bookmaker" in market.lower() and "edge" not in market.lower().replace("no edge", "")
    blended = model_status_factor(_forecast("market+model", True))["explanation"]
    assert "bookmaker" in blended.lower() and "model" in blended.lower()
    early = model_status_factor(_forecast("model_only"))["explanation"]
    assert early.startswith("Early estimate")
    assert model_status_factor(_forecast())["explanation"].startswith("Early estimate")


def test_schemas_default_to_model_only():
    assert CampaignLegOut.model_fields["basis"].default == "model_only"
    for model in (PredictionOut, CandidateOut, HeadlinePickOut):
        assert model.model_fields["basis"].default == "model_only"


def test_market_candidates_do_not_claim_a_model_probability(db):
    match = fixture(db, "lbl")
    prices(db, match)
    _market_forecast(db, match)
    db.commit()
    match = db.get(Match, "lbl")
    batches = latest_batches(db, match.id)
    items = _selection_candidates(db, match, ("1x2",), now_utc(), batches)
    home = [i for i in items if i.selection == "home"][0]
    assert home.basis == "market"
    assert "model probability" not in home.label
    assert "implied by the bookmaker price" in home.label


def test_slip_early_estimate_flag_ignores_bookmaker_based_legs():
    from dataclasses import replace

    market = [replace(cand(m, 1.4, 0.72), tested=False, basis="market") for m in "ab"]
    model_only = [replace(cand(m, 1.4, 0.72), tested=False) for m in "ab"]
    assert board.has_early_estimates(market) is False
    assert board.has_early_estimates(model_only) is True
