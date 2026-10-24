"""Ranked picks and slips: ranking, de-duplication, closest combination, the board endpoint."""

import math

import pytest
from starlette.requests import Request

from app.models import Match, ProviderFixture, Team
from app.services import board
from app.services.evidence import now_utc
from test_campaign_rules import _unvalidated
from test_model_engine import fixture, forecast, prices


def cand(mid, odds, p, tested=True, enough=True, good=False, book="Bet365", market="1x2", sel="home"):
    return board.Candidate(mid, f"{mid} vs x", mid, "x", "c", "C", "2026-01-01T00:00:00+00:00", market,
                           board._family(market), sel, sel, book, odds, p, None, tested, enough, good,
                           p * odds - 1, board.rank_score(p, odds, tested, enough, good), 1, 1)


def test_rank_score_prefers_tested_data_backed_good_value_picks():
    base = board.rank_score(0.70, 1.60, True, True, False)
    assert board.rank_score(0.70, 1.60, False, True, False) == pytest.approx(base - 0.05)
    assert board.rank_score(0.70, 1.60, True, False, False) == pytest.approx(base - 0.05)
    assert board.rank_score(0.70, 1.60, True, True, True) == pytest.approx(base + 0.03)
    assert board.rank_score(0.90, 1.20, True, True, False) < board.rank_score(0.90, 1.50, True, True, False)


def test_best_pick_per_match_is_listed_best_first_and_nothing_is_dropped_for_being_untested():
    pool = {
        "a": [cand("a", 1.5, 0.62, tested=False), cand("a", 2.2, 0.40)],
        "b": [cand("b", 1.7, 0.66)],
        "c": [cand("c", 1.9, 0.52, tested=False, enough=False)],
    }
    best = board.best_per_match(pool)
    assert [c.match_id for c in best] == ["b", "a", "c"]
    assert [c.tested for c in best] == [True, False, False]


def test_closest_slip_hits_a_reachable_target_with_distinct_matches_and_one_book():
    pool = {m: [cand(m, 1.4, 0.7), cand(m, 1.6, 0.6, sel="away")] for m in "abcd"}
    slip, reach = board.closest_slip(pool, 2.0)
    assert slip and abs(math.log(slip.product / 2.0)) <= board.TOLERANCE
    assert len({c.match_id for c in slip.legs}) == len(slip.legs) >= 2
    assert len({c.book for c in slip.legs}) == 1
    assert reach >= slip.product


def test_unreachable_target_returns_the_closest_with_the_exact_reason():
    pool = {m: [cand(m, 1.3, 0.75)] for m in "ab"}
    slip, reach = board.closest_slip(pool, 6.0)
    assert slip and slip.product == pytest.approx(1.69)
    reason = board.unreachable_reason(pool, 6.0, reach, slip)
    assert "1.69" in reason and "6.00" in reason
    assert board.unreachable_reason(pool, 1.7, reach, slip) is None


def test_a_single_priced_match_cannot_make_a_combination():
    slip, _ = board.closest_slip({"a": [cand("a", 1.5, 0.7)]}, 1.5)
    assert slip is None
    assert "Fewer than two" in board.unreachable_reason({"a": [cand("a", 1.5, 0.7)]}, 1.5, 0.0, None)


def test_a_fixture_listed_by_two_providers_appears_once_with_its_price(db):
    priced = fixture(db, "af-1")
    db.get(Team, "a").name = "Wolverhampton Wanderers"
    db.get(Team, "b").name = "Bolton Wanderers"
    db.flush()
    twin = Match(id="fd-1", competition_id="league", home_team_id="a", away_team_id="b",
                 kickoff_utc=priced.kickoff_utc, status="scheduled", updated_at=now_utc(), provider="football-data")
    db.add(twin)
    db.commit()
    db.refresh(priced)
    for m in (priced, twin):
        m.home_team = db.get(Team, "a")
        m.away_team = db.get(Team, "b")
    kept = board.dedupe_matches([twin, priced], {"af-1"})
    assert [m.id for m in kept] == ["af-1"]


def make_day(db, n=4):
    for i in range(n):
        match = fixture(db, f"bd{i}", offset=3 + i)
        prices(db, match)
        (forecast if i % 2 == 0 else _unvalidated)(db, match)
    db.commit()


def test_board_has_a_pick_for_every_priced_match_and_ready_made_slips(db):
    make_day(db)
    result = board.build_board(db)
    assert result["matchesWithPrice"] == len(result["picks"]) >= 2
    assert {s["name"] for s in result["slips"]} == {"Safer", "Balanced", "Bigger"}
    balanced = [s for s in result["slips"] if s["name"] == "Balanced"][0]
    assert balanced["legs"] and balanced["combinedOdds"] > 1.5
    # Early estimates appear, honestly labelled, rather than being dropped.
    assert any(not p["tested"] for p in result["picks"])
    assert all("Early" not in p["pick"] for p in result["picks"])


def test_board_endpoint_serves_a_snapshot_and_304(db):
    from app.routers.matches import get_board

    make_day(db)

    def req(etag=None):
        return Request({"type": "http", "headers": [(b"if-none-match", etag.encode())] if etag else []})

    first = get_board(req(), "UTC", db)
    assert first.status_code == 200 and b'"slips"' in first.body
    second = get_board(req(first.headers["etag"]), "UTC", db)
    assert second.status_code == 304


def test_twins_with_different_spellings_merge_but_other_fixtures_stay_apart(db):
    from datetime import timedelta

    for tid, name in (("tw", "Wolves"), ("tW", "Wolverhampton Wanderers FC"), ("tb", "Bolton Wanderers FC"),
                      ("tx", "Wrexham AFC"), ("ty", "West Brom"), ("tz", "West Bromwich Albion FC")):
        db.add(Team(id=tid, name=name))
    fixture(db, "seed")  # creates the competition and base teams
    at = now_utc() + timedelta(hours=5)

    def match(mid, home, away, provider, shift=0):
        m = Match(id=mid, competition_id="league", home_team_id=home, away_team_id=away,
                  kickoff_utc=at + timedelta(minutes=shift), status="scheduled", updated_at=now_utc(), provider=provider)
        db.add(m)
        db.flush()
        m.home_team, m.away_team = db.get(Team, home), db.get(Team, away)
        return m

    a = match("af-w", "tw", "tb", "api-football")
    b = match("fd-w", "tW", "tb", "football-data")
    c = match("af-x", "tx", "ty", "api-football")
    d = match("fd-x", "tx", "tz", "football-data")
    other_day = match("fd-late", "tw", "tb", "football-data", shift=600)
    kept = board.dedupe_matches([b, a, d, c, other_day], {"af-w", "af-x"})
    assert {m.id for m in kept} == {"af-w", "af-x", "fd-late"}


def _market_forecast(db, match, p=0.72, market="1x2"):
    from app.models import Forecast

    rest = (1 - p) / 2
    probs = {"home": p, "draw": rest, "away": rest}
    row = Forecast(
        match_id=match.id, market=market, generated_at=now_utc(), data_cutoff=now_utc(),
        model_version="test", raw=probs, calibrated=probs, market_probabilities=probs,
        lower={k: max(0.0, v - 0.05) for k, v in probs.items()}, is_demo=False,
        evidence={"basis": "market", "validated": False, "sufficient_data": False},
    )
    db.add(row)
    db.flush()
    return row


def test_market_basis_is_not_penalised_like_an_untested_model_pick():
    assert board.rank_score(0.70, 1.60, False, False, False, basis="market") == pytest.approx(
        board.rank_score(0.70, 1.60, True, True, False)
    )
    assert board.rank_score(0.70, 1.60, False, False, False, basis="model_only") == pytest.approx(
        board.rank_score(0.70, 1.60, True, True, False) - 0.10
    )


def test_a_market_forecast_becomes_a_bookmaker_implied_candidate(db):
    match = fixture(db, "mkt")
    prices(db, match)
    _market_forecast(db, match)
    db.commit()
    match = db.get(Match, "mkt")
    home = [c for c in board.candidates_for(db, match) if c.selection == "home"][0]
    assert home.basis == "market"
    assert home.tested is False
    assert home.public()["basis"] == "market"
    assert home.score == pytest.approx(board.rank_score(home.probability, home.odds, False, False, home.good_value, basis="market"))


def test_a_forecast_without_basis_reads_as_model_only(db):
    match = fixture(db, "old")
    prices(db, match)
    _unvalidated(db, match)
    db.commit()
    candidates = board.candidates_for(db, db.get(Match, "old"))
    assert candidates and all(c.basis == "model_only" for c in candidates)


def test_slip_of_market_legs_multiplies_odds_across_distinct_matches():
    from dataclasses import replace

    pool = {m: [replace(cand(m, 1.4, 0.72), basis="market")] for m in "abcd"}
    slip, _ = board.closest_slip(pool, 2.0)
    assert slip and len({c.match_id for c in slip.legs}) == len(slip.legs)
    assert slip.product == pytest.approx(math.prod(c.odds for c in slip.legs))
