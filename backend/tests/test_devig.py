"""Margin removal: proportional and Shin, and the consensus metadata."""

from collections import namedtuple

import pytest

from app.services.quotes import consensus_meta, devig, market_consensus, no_vig

Q = namedtuple("Q", "odds")


def quotes(**odds):
    return {selection: Q(value) for selection, value in odds.items()}


def test_proportional_sums_to_one():
    result = devig(quotes(home=2.0, draw=3.5, away=4.0), "proportional")
    assert sum(result.values()) == pytest.approx(1.0, abs=1e-9)


def test_shin_sums_to_one_and_matches_proportional_for_two_outcomes():
    for odds in (dict(over=1.90, under=1.90), dict(over=1.50, under=2.60)):
        shin = devig(quotes(**odds), "shin")
        proportional = devig(quotes(**odds), "proportional")
        assert sum(shin.values()) == pytest.approx(1.0, abs=1e-9)
        for key in odds:
            assert shin[key] == pytest.approx(proportional[key], abs=1e-6)


def test_shin_shifts_probability_from_longshot_to_favourite():
    book = quotes(home=1.20, draw=6.50, away=13.0)
    shin = devig(book, "shin")
    proportional = devig(book, "proportional")
    assert sum(shin.values()) == pytest.approx(1.0, abs=1e-9)
    assert shin["home"] > proportional["home"]
    assert shin["away"] < proportional["away"]


def test_unknown_method_raises_value_error():
    with pytest.raises(ValueError):
        devig(quotes(home=2.0, draw=3.5, away=4.0), "magic")


def test_no_vig_follows_the_configured_method(monkeypatch):
    book = quotes(home=1.20, draw=6.50, away=13.0)
    monkeypatch.setattr("app.config.settings.devig_method", "shin")
    assert no_vig(book) == devig(book, "shin")
    monkeypatch.setattr("app.config.settings.devig_method", "proportional")
    assert no_vig(book) == devig(book, "proportional")


def test_consensus_meta_single_book():
    batches = {("Bet365", "1x2"): quotes(home=2.0, draw=3.5, away=4.0)}
    assert consensus_meta(batches, "1x2") == {"books": 1, "spread": 0.0}


def test_consensus_meta_two_books_spread():
    batches = {
        ("Bet365", "1x2"): quotes(home=2.0, draw=3.5, away=4.0),
        ("1xBet", "1x2"): quotes(home=2.2, draw=3.4, away=3.6),
    }
    meta = consensus_meta(batches, "1x2")
    assert meta["books"] == 2
    assert meta["spread"] > 0
    assert sum(market_consensus(batches, "1x2").values()) == pytest.approx(1.0)


def test_consensus_meta_ignores_other_markets():
    batches = {("Bet365", "btts"): quotes(yes=1.8, no=2.0)}
    assert consensus_meta(batches, "1x2") == {"books": 0, "spread": 0.0}
