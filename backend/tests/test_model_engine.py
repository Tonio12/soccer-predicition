import math
from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from app.modeling.core import (
    baseline,
    expected_counts,
    fit_model,
    market_probabilities,
    score_grid,
)
from app.modeling.evaluation import probability_metrics, selection_metrics
from app.models import (
    Competition,
    Forecast,
    Match,
    OddsSnapshot,
    ProviderFixture,
    ResultObservation,
    Settlement,
    Team,
)
from app.services.apifootball import _parse_book_bets, _store_book_odds, names_match
from app.services.campaigns import (
    SlipPick,
    _choose_slip,
    advance_campaign,
    create_campaign,
    restore_campaign,
    stop_campaign,
)
from app.services.evidence import now_utc, results_as_of
from app.services.poisson import latest_forecast, refresh_predictions
from app.services.quotes import latest_batches, screen_selection
from app.services.settlement import outcome, settle_campaigns
from app.services.statistics_feed import parse_statistics


def fixture(db, id="one", offset=6):
    if not db.get(Competition, "league"):
        db.add(Competition(id="league", name="League", provider="football-data"))
        for t in ("a", "b", "c", "d"):
            db.add(Team(id=t, name=t))
        db.flush()
    at = now_utc()
    match = Match(
        id=id,
        competition_id="league",
        home_team_id="a",
        away_team_id="b",
        kickoff_utc=at + timedelta(hours=offset),
        status="scheduled",
        updated_at=at,
        provider="football-data",
    )
    db.add(match)
    db.flush()
    db.add(
        ProviderFixture(
            provider="api-football",
            fixture_id=id,
            match_id=id,
            home_id="1",
            away_id="2",
            verified_at=at,
        )
    )
    db.flush()
    return match


def prices(db, match, book="Bet365", age=0):
    at = now_utc() - timedelta(minutes=age)
    _store_book_odds(
        db,
        match.id,
        book,
        [("1x2", "home", math.sqrt(2)), ("1x2", "draw", 5.0), ("1x2", "away", 8.0)],
        at,
        match.id,
    )
    db.flush()
    return latest_batches(db, match.id)


def forecast(db, match):
    at = now_utc()
    row = Forecast(
        match_id=match.id,
        market="1x2",
        generated_at=at,
        data_cutoff=at,
        model_version="test",
        raw={"home": 0.8, "draw": 0.12, "away": 0.08},
        calibrated={"home": 0.8, "draw": 0.12, "away": 0.08},
        lower={"home": 0.75, "draw": 0.07, "away": 0.03},
        is_demo=False,
        evidence={"validated": True, "sufficient_data": True},
    )
    db.add(row)
    db.flush()
    return row


def history(db, n=40, late=False):
    at = now_utc()
    fixture(db, "future")
    for i in range(n):
        match = Match(
            id=f"h{i}",
            competition_id="league",
            home_team_id="a" if i % 2 else "b",
            away_team_id="b" if i % 2 else "a",
            kickoff_utc=at - timedelta(days=i + 2),
            status="finished",
            updated_at=at,
            provider="football-data",
            home_score=2,
            away_score=1,
        )
        db.add(match)
        db.flush()
        db.add(
            ResultObservation(
                match_id=match.id,
                available_at=now_utc()
                if late
                else match.kickoff_utc + timedelta(hours=2),
                source="archive",
                status="finished",
                home_score=2,
                away_score=1,
                is_demo=False,
            )
        )
    db.commit()


def test_average_team_baseline_preserves_home_advantage():
    at = now_utc()
    rows = [
        dict(
            home="a",
            away="b",
            home_value=1.45,
            away_value=1.15,
            kickoff=at - timedelta(days=i),
        )
        for i in range(1, 30)
    ]
    assert baseline(rows, at, "a", "b") == pytest.approx((1.45, 1.15))


def test_league_target_stops_a_strong_team_inflating_its_opponent():
    """A fixture sample's own mean is lifted by the stronger side's scoring.

    Shrinking toward it credits the weak team with goals the strong team scored,
    which flattens the mismatch. A competition mean is not moved by either team.
    """
    at = now_utc()
    rows = [
        dict(home="a", away="b", home_value=4, away_value=0, kickoff=at - timedelta(days=i))
        for i in range(1, 7)
    ] + [
        dict(home="b", away="a", home_value=0, away_value=3, kickoff=at - timedelta(days=i))
        for i in range(7, 13)
    ]
    paired = baseline(rows, at, "a", "b")
    league = baseline(rows, at, "a", "b", league=(1.5, 1.1))
    assert league[1] < paired[1]
    home_paired = market_probabilities(score_grid(*paired), "1x2")["home"]
    home_league = market_probabilities(score_grid(*league), "1x2")["home"]
    assert home_league > home_paired


def test_result_availability_dates_an_archived_score_from_the_fixture():
    from app.config import settings
    from app.services.evidence import result_availability

    at = now_utc()
    old = SimpleNamespace(status="finished", kickoff_utc=at - timedelta(days=200))
    settled = result_availability(old, at)
    assert settled == old.kickoff_utc + timedelta(minutes=settings.result_settle_minutes)
    # A match that has only just ended is dated when this service saw it.
    fresh = SimpleNamespace(status="finished", kickoff_utc=at - timedelta(minutes=100))
    assert result_availability(fresh, at) == at
    live = SimpleNamespace(status="live", kickoff_utc=at - timedelta(minutes=30))
    assert result_availability(live, at) == at


def test_archive_corrections_expose_history_to_chronological_queries(db):
    from app.modeling.data import training_rows
    from app.services.evidence import backfill_result_availability

    history(db, late=True)
    at = now_utc()
    assert training_rows(db, at - timedelta(days=10), "league") == []
    assert backfill_result_availability(db) == 40
    db.commit()
    assert len(training_rows(db, at - timedelta(days=10), "league")) > 20
    # Corrections are append-only and settle after one pass.
    assert backfill_result_availability(db) == 0


def test_a_partly_validated_model_does_not_inherit_the_markets_it_lost(db):
    """A pooled fit can win the match result and lose the goal totals."""
    from app.models import ModelArtifact
    from app.services.poisson import make_forecast

    history(db, n=40)
    at = now_utc()
    db.add(
        ModelArtifact(
            id="pooled-test",
            competition_id="league",
            family="goals",
            trained_at=at - timedelta(seconds=1),
            data_cutoff=at - timedelta(seconds=1),
            parameters={
                "kind": "poisson",
                "intercept": 0.2,
                "home_advantage": 0.2,
                "attack": {"a": 0.1, "b": -0.1},
                "defence": {"a": -0.1, "b": 0.1},
                "coefficients": {},
                "rho": 0.0,
                "alpha": 0.0,
                "calibrations": {},
            },
            metrics={"validated_markets": ["1x2"]},
            promoted=True,
        )
    )
    db.commit()
    match = db.get(Match, "future")
    assert make_forecast(db, match, "1x2", now_utc()).artifact_id == "pooled-test"
    assert make_forecast(db, match, "btts", now_utc()).artifact_id is None


def test_market_anchor_pulls_probabilities_toward_the_consensus():
    from app.services.poisson import calibrated_probabilities

    raw = {"home": 0.60, "draw": 0.20, "away": 0.20}
    consensus = {"home": 0.90, "draw": 0.07, "away": 0.03}
    anchored = calibrated_probabilities(raw, consensus, None, anchor=0.25)
    assert anchored["home"] == pytest.approx(0.675)
    assert sum(anchored.values()) == pytest.approx(1)
    # Without a price there is nothing to anchor to.
    assert calibrated_probabilities(raw, None, None, anchor=0.25) == raw
    # A fitted weight is never reduced by the floor.
    fitted = calibrated_probabilities(
        raw, consensus, {"market_weight": 0.5, "temperature": 1.0}, anchor=0.25
    )
    assert fitted["home"] == pytest.approx(0.75)


def test_campaign_stacks_the_most_likely_lines_until_the_target():
    """A longer pair can clear the target, but the likelier short lines are stacked."""

    def pick(i, probability, odds, market):
        return SlipPick(
            SimpleNamespace(id=str(i), kickoff_utc=now_utc()),
            market,
            "over",
            "A",
            odds,
            probability,
        )

    groups = [
        [
            pick(i, 0.80, 1.26, "goals_ou_0.5"),
            pick(i, 0.74, 1.42, "goals_ou_2.5"),
        ]
        for i in range(6)
    ]
    chosen = _choose_slip(groups, 2.0)
    assert len(chosen) == 3
    assert all(pick.market == "goals_ou_0.5" for pick in chosen)
    assert all(pick.model_p == 0.80 for pick in chosen)
    assert 2.0 <= math.prod(pick.odds for pick in chosen) <= 2.2


def test_campaign_uses_a_longer_line_rather_than_a_fifth_match():
    """Four short prices miss 3.00, so the next line on those matches is used."""

    def pick(i, probability, odds, market):
        return SlipPick(
            SimpleNamespace(id=str(i), kickoff_utc=now_utc()),
            market,
            "over",
            "A",
            odds,
            probability,
        )

    groups = [
        [
            pick(i, 0.92, 1.08, "goals_ou_0.5"),
            pick(i, 0.76, 1.32, "goals_ou_2.5"),
        ]
        for i in range(8)
    ]
    chosen = _choose_slip(groups, 3.0)
    assert len(chosen) == 4
    assert all(pick.market == "goals_ou_2.5" for pick in chosen)
    assert 3.0 <= math.prod(pick.odds for pick in chosen) <= 3.3


def test_campaign_uses_more_high_probability_picks_instead_of_low_probability_pair():
    def pick(i, p, odds, book="Bet365"):
        return SlipPick(
            SimpleNamespace(id=str(i), kickoff_utc=now_utc()),
            "1x2",
            "home",
            book,
            odds,
            p,
        )

    first = [pick(i, 0.65, 2**0.5) for i in range(2)]
    second = [pick(i + 2, 0.82, 2 ** (1 / 3)) for i in range(3)]
    chosen = _choose_slip([[p] for p in first + second], 2.0)
    assert len(chosen) == 3
    assert {p.match.id for p in chosen} == {"2", "3", "4"}


def test_no_forced_or_mixed_book_slips():
    def pick(i, odds, book):
        return SlipPick(
            SimpleNamespace(id=i, kickoff_utc=now_utc()), "1x2", "home", book, odds, 0.8
        )

    assert _choose_slip([[pick("a", 1.42, "A")], [pick("b", 1.42, "B")]], 2.0) == []
    assert _choose_slip([[pick("a", 1.1, "A")], [pick("b", 1.1, "A")]], 2.0) == []
    assert _choose_slip([[pick("a", 2.0, "A")]], 2.0) == []


def test_market_distributions_are_coherent():
    grid = score_grid(1.5, 1.1, rho=-0.06)
    for market in ("1x2", "btts", "goals_ou_2.5", "shots_most", "shots_home_ou_10.5"):
        p = market_probabilities(grid, market)
        assert sum(p.values()) == pytest.approx(1)
        assert all(0 <= v <= 1 for v in p.values())
    assert market_probabilities(grid, "goals_ou_2") is None
    assert market_probabilities(grid, "shots_ou_2.25") is None


def test_nb_has_greater_variance():
    grid = score_grid(10, 8, alpha=0.3)
    h = np.arange(grid.shape[0])
    marginal = grid.sum(axis=1)
    mean = (h * marginal).sum()
    variance = ((h - mean) ** 2 * marginal).sum()
    assert mean == pytest.approx(10, rel=0.001)
    assert variance == pytest.approx(40, rel=0.001)


def test_fitter_and_time_filter():
    rng = np.random.default_rng(10)
    at = now_utc()
    rows = [
        dict(
            home="a" if i % 2 else "b",
            away="b" if i % 2 else "a",
            home_value=int(rng.poisson(1.5)),
            away_value=int(rng.poisson(1.1)),
            kickoff=at - timedelta(days=i + 2),
            available_at=at - timedelta(days=i + 1),
        )
        for i in range(100)
    ]
    fit = fit_model(rows, at, "dixon_coles")
    assert fit["training_matches"] == 100
    assert all(0 < v < 5 for v in expected_counts(fit, "a", "b"))
    rows.append(dict(rows[0], available_at=at + timedelta(days=1), home_value=999))
    fit2 = fit_model(rows, at, "dixon_coles")
    assert fit2["intercept"] == pytest.approx(fit["intercept"])

def test_dixon_coles_loss_never_jumps_to_a_wall(monkeypatch):
    from app.modeling import core

    rng = np.random.default_rng(10)
    at = now_utc()
    rows = [
            dict(
                home="a" if i % 2 else "b",
                away="b" if i % 2 else "a",
                home_value=int(rng.poisson(1.5)),
                away_value=int(rng.poisson(1.1)),
                kickoff=at - timedelta(days=i + 2),
                available_at=at - timedelta(days=i + 1),
            )
            for i in range(100)
        ]
    losses = []
    search = core.minimize

    def watched(loss, start, **settings):
        def recorded(theta):
            losses.append(loss(theta))
            return losses[-1]
        return search(recorded, start, **settings)
    monkeypatch.setattr(core, "minimize", watched)
    fit_model(rows, at, "dixon_coles")
    assert max(losses) < 1e6


def test_intraday_cutoff_and_result_revisions(db):
    match = fixture(db, offset=-3)
    at = now_utc()
    db.add(
        ResultObservation(
            match_id=match.id,
            available_at=at - timedelta(hours=1),
            source="feed",
            status="finished",
            home_score=1,
            away_score=0,
            is_demo=False,
        )
    )
    db.flush()
    assert not results_as_of(db, at - timedelta(hours=2), "league")
    assert results_as_of(db, at, "league")[0][0].home_score == 1
    db.add(
        ResultObservation(
            match_id=match.id,
            available_at=at + timedelta(hours=1),
            source="feed",
            status="finished",
            home_score=3,
            away_score=0,
            is_demo=False,
        )
    )
    db.flush()
    assert results_as_of(db, at, "league")[0][0].home_score == 1


def test_quote_freshness_append_only_and_complete_batch(db, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "odds_max_age_minutes", 30)
    match = fixture(db)
    assert prices(db, match, age=31) == {}
    fresh = prices(db, match)
    assert ("Bet365", "1x2") in fresh
    assert db.query(OddsSnapshot).count() == 6
    _store_book_odds(
        db, match.id, "Bet365", [("1x2", "home", 1.5)], now_utc(), match.id
    )
    db.flush()
    assert latest_batches(db, match.id) == {}


def test_unknown_legacy_quotes_fail_closed(db):
    match = fixture(db)
    db.add(
        OddsSnapshot(
            match_id=match.id,
            book="Bet365",
            market="1x2",
            selection="home",
            odds=1.4,
            captured_at=now_utc(),
        )
    )
    db.flush()
    assert latest_batches(db, match.id) == {}


def test_screen_covers_value_validation_and_anomaly(db, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "selection_require_validated_model", True)
    match = fixture(db)
    batches = prices(db, match)
    f = forecast(db, match)
    q = batches[("Bet365", "1x2")]["home"]
    assert screen_selection(match, f, "home", q, batches) is None
    # Transient detached copies test rejection without mutating evidence.
    p = SimpleNamespace(
        **{
            key: getattr(f, key)
            for key in (
                "match_id",
                "market",
                "is_demo",
                "generated_at",
                "data_cutoff",
                "evidence",
                "calibrated",
                "raw",
                "lower",
            )
        }
    )
    p.lower = {"home": 0.6}
    assert screen_selection(match, p, "home", q, batches) == "insufficient_value"
    p.evidence = {"validated": False, "sufficient_data": True}
    assert screen_selection(match, p, "home", q, batches) == "model_not_validated"


def test_forecast_history_and_finished_projection_are_frozen(db):
    history(db)
    refresh_predictions(db, False)
    first = latest_forecast(db, "future", "1x2")
    refresh_predictions(db, False)
    assert db.query(Forecast).filter_by(match_id="future").count() == 2
    match = db.get(Match, "future")
    match.status = "finished"
    db.commit()
    refresh_predictions(db, False)
    assert db.query(Forecast).filter_by(match_id="future").count() == 2
    first.raw = {"home": 1.0}
    with pytest.raises(ValueError, match="append-only"):
        db.flush()


def test_published_campaign_freezes_and_settles(db):
    a = fixture(db, "a-match")
    b = fixture(db, "b-match")
    for match in (a, b):
        prices(db, match)
        forecast(db, match)
    db.commit()
    campaign = create_campaign(db, 2.0, 1, "UTC")
    assert len(campaign.legs) == 2
    ids = {l.id for l in campaign.legs}
    a.status = "live"
    db.commit()
    campaign = advance_campaign(db, campaign, "UTC")
    assert {l.id for l in campaign.legs} == ids
    for match, score in ((a, (0, 1)), (b, (2, 0))):
        match.status = "finished"
        db.add(
            ResultObservation(
                match_id=match.id,
                available_at=now_utc(),
                source="feed",
                status="finished",
                home_score=score[0],
                away_score=score[1],
                is_demo=False,
            )
        )
    db.flush()
    campaign = advance_campaign(db, campaign, "UTC")
    assert campaign.status == "lost"
    assert {l.status for l in campaign.legs} == {"won", "lost"}
    assert db.query(Settlement).count() == 2
    assert settle_campaigns(db) == 0


def test_finished_scores_settle_legs_and_the_campaign_day(db):
    from app.services.campaigns import serialize_campaign
    from app.services.evidence import observe_existing_results

    a = fixture(db, "stale-a")
    b = fixture(db, "stale-b")
    for match in (a, b):
        prices(db, match)
        forecast(db, match)
        db.add(
            ResultObservation(
                match_id=match.id,
                available_at=now_utc(),
                source="feed",
                status="scheduled",
                home_score=None,
                away_score=None,
                is_demo=False,
            )
        )
    db.commit()
    campaign = create_campaign(db, 2.0, 1, "UTC")
    assert campaign.legs
    assert all(leg.status == "pending" for leg in campaign.legs)
    for match in (a, b):
        match.status = "finished"
        match.home_score = 2
        match.away_score = 0
    db.flush()
    assert observe_existing_results(db) == 2
    assert settle_campaigns(db) == len(campaign.legs)
    db.expire(campaign, ["legs", "status"])
    assert {leg.status for leg in campaign.legs} == {"won"}
    payload = serialize_campaign(db, campaign, "UTC")
    assert payload.track[0].status == "won"
    assert all(leg.status == "won" for leg in payload.track[0].legs)


def test_stopped_campaign_can_be_restored(db):
    a = fixture(db, "restore-a")
    b = fixture(db, "restore-b")
    for match in (a, b):
        prices(db, match)
        forecast(db, match)
    db.commit()
    campaign = create_campaign(db, 2.0, 2, "UTC")
    assert campaign.status == "live"
    stopped = stop_campaign(db, campaign.id)
    assert stopped.status == "stopped"
    with pytest.raises(ValueError, match="only stopped"):
        # Force a non-restorable status.
        stopped.status = "lost"
        db.commit()
        restore_campaign(db, campaign.id, "UTC")
    stopped = db.get(type(campaign), campaign.id)
    stopped.status = "stopped"
    db.commit()
    other = create_campaign(db, 2.0, 1, "UTC")
    assert other.status == "live"
    restored = restore_campaign(db, campaign.id, "UTC")
    assert restored.id == campaign.id
    assert restored.status in ("live", "open", "complete")
    assert db.get(type(campaign), other.id).status == "live"


def test_multiple_live_campaigns(db):
    a = fixture(db, "multi-a")
    b = fixture(db, "multi-b")
    c = fixture(db, "multi-c")
    d = fixture(db, "multi-d")
    for match in (a, b, c, d):
        prices(db, match)
        forecast(db, match)
    db.commit()
    first = create_campaign(db, 2.0, 3, "UTC")
    second = create_campaign(db, 2.5, 5, "UTC")
    assert first.status == "live"
    assert second.status == "live"
    assert first.id != second.id
    assert first.target_odds == 2.0
    assert second.target_odds == 2.5
    assert first.day_count == 3
    assert second.day_count == 5
    assert first.template_id != second.template_id
    from app.services.campaigns import list_active_campaigns

    assert {row.id for row in list_active_campaigns(db)} == {first.id, second.id}


def test_new_campaign_starts_at_day_one_for_higher_target(db):
    """A 3.00 campaign must not inherit day 2 when today cannot hit 3.00."""
    from datetime import datetime
    from datetime import timezone as tz

    from app.services.campaigns import _shift_day, serialize_campaign, today_key

    at = now_utc()
    today = today_key("UTC")
    tomorrow = _shift_day(today, 1)
    if (at + timedelta(minutes=100)).strftime("%Y-%m-%d") != today:
        pytest.skip("the scenario needs two kickoffs left in the UTC day")

    def place(match_id, kickoff, home_odds):
        match = fixture(db, match_id, offset=1)
        match.kickoff_utc = kickoff
        # Keep a coherent 1X2 overround so quote batches stay eligible.
        draw, away = 4.0, 5.5
        _store_book_odds(
            db,
            match.id,
            "Bet365",
            [("1x2", "home", home_odds), ("1x2", "draw", draw), ("1x2", "away", away)],
            at,
            match.id,
        )
        forecast(db, match)
        return match

    # Two short-priced homes ≈ 2.00 for today — cannot reach a 3.00 target.
    place("today-a", at + timedelta(minutes=30), math.sqrt(2))
    place("today-b", at + timedelta(minutes=90), math.sqrt(2))
    # Three 1.45 homes ≈ 3.05 tomorrow (still inside odds_too_long vs 80% raw).
    for idx, hour in enumerate((16, 18, 20), start=1):
        place(
            f"tom-{idx}",
            datetime.fromisoformat(f"{tomorrow}T{hour:02d}:00:00").replace(tzinfo=tz.utc),
            1.45,
        )
    db.commit()

    low = create_campaign(db, 2.0, 5, "UTC")
    low_out = serialize_campaign(db, low, "UTC")
    assert low.start_date == today
    assert low_out.currentDayIndex == 1
    assert any(day.dayIndex == 1 and day.legs for day in low_out.track)

    high = create_campaign(db, 3.0, 5, "UTC")
    high_out = serialize_campaign(db, high, "UTC")
    assert high.start_date == tomorrow
    assert high_out.currentDayIndex == 1
    day_one = next(day for day in high_out.track if day.dayIndex == 1)
    assert day_one.legs
    assert abs(day_one.combinedOdds - 3.0) < 0.31
    assert not any(day.dayIndex == 2 and day.legs for day in high_out.track)


@pytest.mark.parametrize(
    "market,selection,h,a,expected",
    [
        ("1x2", "draw", 1, 1, "won"),
        ("btts", "no", 0, 1, "won"),
        ("goals_ou_2.5", "over", 1, 1, "lost"),
        ("corners_ou_9.5", "over", 6, 5, "won"),
        ("corners_home_ou_4.5", "over", 5, 3, "won"),
        ("corners_most", "home", 6, 4, "won"),
        ("shots_home_ou_10.5", "over", 11, 8, "won"),
        ("shots_most", "draw", 10, 10, "won"),
        ("saves_home_ou_3.5", "over", 4, 2, "won"),
        ("offsides_ou_3.5", "under", 1, 1, "won"),
        ("goal_kicks_ou_15.5", "under", 6, 8, "won"),
        ("goals_ou_2", "over", 1, 1, None),
    ],
)
def test_settlement_contract(market, selection, h, a, expected):
    assert outcome(market, selection, h, a) == expected


def test_expanded_count_market_labels():
    from app.services.market_specs import market_label, parse_market

    assert parse_market("saves_home_ou_3.5").family == "saves"
    assert parse_market("corners_most").scope == "most"
    assert market_label("saves_home_ou_3.5", "over") == "Home saves over 3.5"
    assert market_label("corners_most", "away") == "Away to win corners"
    assert market_label("offsides_ou_3.5", "under") == "Under 3.5 offsides"

def test_strict_provider_parsing_and_missing_stats():
    assert not names_match("Manchester United", "Manchester City")
    assert names_match("Arsenal FC", "Arsenal")
    assert names_match("Real Racing Club de Santander", "Racing Santander")
    assert names_match("Deportivo Alavés", "Alaves")
    assert not names_match("Real Madrid", "Real Sociedad")
    values = parse_statistics(
        [
            {"type": "Total Shots", "value": None},
            {"type": "Corner Kicks", "value": 0},
            {"type": "expected_goals", "value": "1.2"},
        ]
    )
    assert values == {"corners": 0.0, "xg": 1.2}
    payload = {
        "bookmakers": [
            {
                "bets": [
                    {
                        "name": "Goals Over/Under First Half",
                        "values": [{"value": "Over 1.5", "odd": "2"}],
                    },
                    {
                        "name": "Goals Over/Under",
                        "values": [
                            {"value": "Over 2.5", "odd": "2"},
                            {"value": "Under 2.5", "odd": "nan"},
                        ],
                    },
                ]
            }
        ]
    }
    assert _parse_book_bets(payload) == [("goals_ou_2.5", "over", 2.0)]
    expanded = {
        "bookmakers": [
            {
                "bets": [
                    {
                        "name": "Home Team Total Saves",
                        "values": [
                            {"value": "Over 3.5", "odd": "1.9"},
                            {"value": "Under 3.5", "odd": "1.9"},
                        ],
                    },
                    {
                        "name": "Most Corners",
                        "values": [
                            {"value": "Home", "odd": "2.1"},
                            {"value": "Away", "odd": "2.2"},
                            {"value": "Draw", "odd": "3.4"},
                        ],
                    },
                    {
                        "name": "Total Offsides",
                        "values": [{"value": "Over 3.5", "odd": "1.85"}],
                    },
                ]
            }
        ]
    }
    assert ("saves_home_ou_3.5", "over", 1.9) in _parse_book_bets(expanded)
    assert ("corners_most", "home", 2.1) in _parse_book_bets(expanded)
    assert ("offsides_ou_3.5", "over", 1.85) in _parse_book_bets(expanded)


def test_metrics_no_fabricated_returns():
    assert selection_metrics([])["roi"] is None
    r = probability_metrics(
        [{"p": {"yes": 0.8, "no": 0.2}, "actual": "yes", "date": "2026-01-01"}]
    )
    assert r["log_loss"] == pytest.approx(-math.log(0.8))
    assert r["brier"] == pytest.approx(0.08)


def test_unvalidated_baseline_cannot_publish_extra_markets(db):
    from app.models import MarketSelection
    from app.services.markets import refresh_extra_markets

    history(db)
    refresh_predictions(db, False)
    match = db.get(Match, "future")
    prices(db, match)
    assert not latest_forecast(db, match.id, "1x2").evidence["validated"]
    assert refresh_extra_markets(db) == 0
    assert db.query(MarketSelection).filter_by(published=True).count() == 0


def test_candidate_requires_real_historical_availability(db):
    from app.modeling.training import train_candidate

    history(db, 180, late=True)
    with pytest.raises(ValueError, match="available|availability"):
        train_candidate(db, "league")


def test_train_without_odds_never_claims_market_validation(db):
    from app.modeling.training import promote, train_candidate

    history(db, 240)
    artifact = train_candidate(db, "league")
    assert not artifact.promoted
    assert artifact.metrics["validated_markets"] == []
    assert artifact.metrics["markets"]["1x2"]["n"] > 0
    assert artifact.metrics["markets"]["1x2"]["market"]["n"] == 0
    with pytest.raises(ValueError, match="No markets passed"):
        promote(db, artifact.id)


def test_promoted_candidate_is_fitted_on_every_known_match(db):
    from app.modeling.training import train_candidate

    history(db, 240)
    artifact = train_candidate(db, "league")
    assert artifact.parameters["training_matches"] == 240 
def test_walk_forward_requires_prior_observations(db):
    from app.modeling.walk_forward import walk_forward

    history(db, 240)
    report = walk_forward(db, "league", min_train=30)
    assert report["folds"]
    assert report["models"]["poisson/1x2"]["model"]["n"] > 0
    assert report["models"]["poisson/1x2"]["market"]["n"] == 0


def test_settlement_correction_keeps_old_evidence(db):
    from app.models import CampaignLeg

    a = fixture(db, "a-match")
    b = fixture(db, "b-match")
    for match in (a, b):
        prices(db, match)
        forecast(db, match)
    db.commit()
    create_campaign(db, 2.0, 1, "UTC")
    for match in (a, b):
        db.add(
            ResultObservation(
                match_id=match.id,
                available_at=now_utc(),
                source="feed",
                status="finished",
                home_score=1,
                away_score=0,
                is_demo=False,
            )
        )
    db.flush()
    settle_campaigns(db)
    db.commit()
    db.add(
        ResultObservation(
            match_id=a.id,
            available_at=now_utc(),
            source="correction",
            status="finished",
            home_score=0,
            away_score=1,
            is_demo=False,
        )
    )
    db.flush()
    settle_campaigns(db)
    assert db.query(Settlement).count() == 3
    assert db.query(CampaignLeg).filter_by(match_id=a.id).one().status == "lost"


def test_stats_provenance_preserves_missing_values_and_history(db):
    from app.models import MatchStat, StatObservation
    from app.services.statistics_feed import store_statistics

    match = fixture(db)
    mapping = db.query(ProviderFixture).filter_by(match_id=match.id).one()
    payload = [
        {
            "team": {"id": 1},
            "statistics": [
                {"type": "Total Shots", "value": 12},
                {"type": "Corner Kicks", "value": None},
            ],
        }
    ]
    assert store_statistics(db, mapping, payload) == 1
    stat = db.query(StatObservation).one()
    assert stat.values == {"shots": 12.0}
    assert db.query(MatchStat).one().corners is None
    assert store_statistics(db, mapping, payload) == 0
    payload[0]["statistics"][0]["value"] = 13
    assert store_statistics(db, mapping, payload) == 1
    assert db.query(StatObservation).count() == 2


def test_new_stale_provider_batch_cannot_revive_an_old_quote(db, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "odds_max_age_minutes", 30)
    match = fixture(db)
    assert prices(db, match)
    assert not prices(db, match, age=60)


def test_statistics_sync_end_to_end_with_verified_fixture(db, monkeypatch):
    import httpx

    from app.config import settings
    from app.models import IngestionAttempt, StatObservation
    from app.services import apifootball, statistics_feed

    match = fixture(db, offset=-4)
    match.status = "finished"
    db.commit()
    monkeypatch.setattr(settings, "api_football_key", "unit-test")
    monkeypatch.setitem(
        apifootball.COMPETITION_IDENTITIES, "league", ("League", "Test")
    )
    original = httpx.Client

    def reply(request):
        if request.url.path.endswith("/fixtures/statistics"):
            return httpx.Response(
                200,
                json={
                    "response": [
                        {
                            "team": {"id": 1},
                            "statistics": [{"type": "Total Shots", "value": 12}],
                        },
                        {
                            "team": {"id": 2},
                            "statistics": [{"type": "Total Shots", "value": 8}],
                        },
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "response": [
                    {
                        "fixture": {
                            "id": "one",
                            "date": match.kickoff_utc.isoformat(),
                            "status": {"short": "FT"},
                        },
                        "league": {"name": "League", "country": "Test"},
                        "teams": {
                            "home": {"id": 1, "name": "a"},
                            "away": {"id": 2, "name": "b"},
                        },
                    }
                ]
            },
        )

    monkeypatch.setattr(
        statistics_feed.httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(reply), **kwargs),
    )
    report = statistics_feed.ingest_statistics(db, 1)
    assert report["written"] == 2
    assert db.query(StatObservation).count() == 2
    assert db.query(IngestionAttempt).one().outcome == "stored"
    assert statistics_feed.ingest_statistics(db, 1)["requests"] == 0


def test_list_campaigns_without_refresh_skips_provider_and_advance(db, monkeypatch):
    from app.services.campaigns import list_campaigns

    hits = []
    monkeypatch.setattr(
        "app.services.ingest.refresh_live_snapshot",
        lambda _db: hits.append("live") or 0,
    )
    monkeypatch.setattr(
        "app.services.campaigns.advance_campaign",
        lambda *_args, **_kwargs: hits.append("advance"),
    )
    assert list_campaigns(db, "UTC", refresh=False) == []
    assert hits == []


def test_baseline_campaigns_without_backtest_keep_quality_checks(db, monkeypatch):
    from app.config import settings
    from app.services.campaigns import serialize_campaign

    monkeypatch.setattr(settings, "selection_require_validated_model", False)
    # Operators can still opt out of the validated-only campaign rule.
    monkeypatch.setattr(settings, "campaign_require_validated", False)
    for mid in ("baseline-a", "baseline-b"):
        match = fixture(db, mid)
        batches = prices(db, match)
        f = forecast(db, match)
        # A new baseline forecast, not an edit of published evidence.
        db.expunge(f)
        baseline = Forecast(
            match_id=match.id, market=f.market, generated_at=now_utc(),
            data_cutoff=now_utc(), model_version="baseline", raw=f.raw,
            calibrated=f.calibrated, lower=f.lower, is_demo=False,
            evidence={"validated": False, "sufficient_data": True},
        )
        db.add(baseline)
        db.flush()
        q = batches[("Bet365", "1x2")]["home"]
        assert screen_selection(match, baseline, "home", q, batches) is None
        assert screen_selection(match, baseline, "home", q, {}) == "stale_or_unverified_quote"
    db.commit()
    campaign = create_campaign(db, 2.0, 1, "UTC")
    output = serialize_campaign(db, campaign, "UTC")
    assert len(output.legs) == 2
    assert all(leg.validated is False for leg in output.legs)
    assert output.combinedOdds == pytest.approx(2.0)


def test_latest_stored_odds_remain_eligible_without_expiry(db, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "odds_max_age_minutes", 0)
    match = fixture(db)
    batches = prices(db, match, age=1440)
    assert ("Bet365", "1x2") in batches
    f = forecast(db, match)
    assert screen_selection(match, f, "home", batches[("Bet365", "1x2")]["home"], batches) is None
    assert latest_batches(db, match.id, max_age_minutes=30) == {}
    # An incomplete newest batch still cannot borrow old outcomes.
    _store_book_odds(db, match.id, "Bet365", [("1x2", "home", 1.5)], now_utc(), match.id)
    db.flush()
    assert latest_batches(db, match.id) == {}


def test_one_and_a_half_odds_stop_at_four_selections():
    """Six short prices clear 1.50. The slip must still stay at three or four."""

    def pick(i, probability, odds, market="goals_ou_0.5"):
        return SlipPick(
            SimpleNamespace(id=str(i), kickoff_utc=now_utc()),
            market,
            "over",
            "A",
            odds,
            probability,
        )

    # 1.08 ** 6 is about 1.59, which is the six-leg slip. Four of them stay under 1.50.
    assert _choose_slip([[pick(i, 0.92, 1.08)] for i in range(8)], 1.5) == []
    groups = [
        [pick(i, 0.92, 1.08), pick(i, 0.80, 1.15, "goals_ou_1.5")]
        for i in range(8)
    ]
    chosen = _choose_slip(groups, 1.5)
    assert 3 <= len(chosen) <= 4
    assert 1.5 <= math.prod(pick.odds for pick in chosen) <= 1.65


def test_two_odds_stop_at_three_matches_and_three_odds_at_four():
    def pick(i, odds):
        return SlipPick(
            SimpleNamespace(id=str(i), kickoff_utc=now_utc()),
            "goals_ou_1.5",
            "over",
            "A",
            odds,
            0.9,
        )

    two = _choose_slip([[pick(i, 1.26)] for i in range(6)], 2.0)
    assert len(two) == 3
    assert 2.0 <= math.prod(p.odds for p in two) <= 2.2

    three = _choose_slip([[pick(i, 1.32)] for i in range(6)], 3.0)
    assert len(three) == 4
    assert 3.0 <= math.prod(p.odds for p in three) <= 3.3
    # Four legs at 1.20 stay under 3.00, and a fifth match is not allowed.
    assert _choose_slip([[pick(i, 1.20)] for i in range(8)], 3.0) == []


def test_campaign_will_not_use_a_sixth_match():
    picks = [SlipPick(SimpleNamespace(id=str(i), kickoff_utc=now_utc()),
                      "goals_ou_3.5", "under", "A", 1.1, 0.95) for i in range(14)]
    # Four legs at 1.10 stay under 3.00, and a fifth match is not allowed.
    assert _choose_slip([[p] for p in picks], 3.0) == []


def test_campaign_threshold_is_per_pick_and_not_rounded_or_averaged():
    def pick(i, p, odds):
        return SlipPick(SimpleNamespace(id=i, kickoff_utc=now_utc()),
                        "goals_ou_3.5", "under", "A", odds, p)
    assert not _choose_slip([[pick("a", .69999, 1.5)], [pick("b", .99, 1.5)]], 2.2)
    result = _choose_slip([[pick("a", .7, 1.5)], [pick("b", .7, 1.5)]], 2.2)
    assert len(result) == 2
    assert math.prod(p.model_p for p in result) == pytest.approx(.49)


def test_campaign_considers_all_matches_and_alternative_goal_lines():
    def pick(i, p, odds, market="goals_ou_3.5"):
        return SlipPick(SimpleNamespace(id=str(i), kickoff_utc=now_utc()),
                        market, "under", "A", odds, p)
    groups = [[pick(i, .5, 1.5, "goals_ou_2.5"), pick(i, .95, 1.32)] for i in range(30)]
    selected = _choose_slip(groups, 3.0)
    assert len(selected) == 4
    assert all(p.market == "goals_ou_3.5" for p in selected)
    assert len({p.match.id for p in selected}) == 4
    assert 3 <= math.prod(p.odds for p in selected) <= 3.3
    assert not _choose_slip(groups[:2], 3.0)
