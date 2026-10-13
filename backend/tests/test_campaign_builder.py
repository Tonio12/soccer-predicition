"""Free-form campaign builder: targets, allowed markets, leagues, pins, preview."""

import math

import pytest
from pydantic import ValidationError

from app.models import Campaign, Competition, Match
from app.schemas import CampaignCreateIn
from app.services.campaigns import BuildRules, create_campaign, preview_campaign
from test_campaign_rules import _unvalidated
from test_model_engine import fixture, forecast, prices


def two_matches(db):
    for mid in ("ba", "bb"):
        match = fixture(db, mid)
        prices(db, match)
        forecast(db, match)
    db.commit()


def test_any_target_in_range_is_accepted_and_out_of_range_rejected():
    assert CampaignCreateIn(targetOdds=2.37, days=9).targetOdds == 2.37
    assert CampaignCreateIn(targetOdds=50, days=30)
    for bad in (1.1, 50.5):
        with pytest.raises(ValidationError):
            CampaignCreateIn(targetOdds=bad, days=3)
    with pytest.raises(ValidationError):
        CampaignCreateIn(targetOdds=2, days=31)
    with pytest.raises(ValidationError):
        CampaignCreateIn(targetOdds=2, days=3, allowedMarkets=["lottery"])


def test_preview_shows_every_leg_and_the_product_of_distinct_matches(db):
    two_matches(db)
    result = preview_campaign(db, 2.0, 1, "UTC")
    assert result["feasible"]
    assert result["daysPreviewed"] >= 1
    assert result["message"] is None
    slip = result["slips"][0]
    assert len({leg["matchId"] for leg in slip["legs"]}) == len(slip["legs"]) == 2
    assert slip["combinedOdds"] == pytest.approx(math.prod(l["odds"] for l in slip["legs"]), rel=1e-3)
    assert all(l["validated"] and l["valuePasses"] for l in slip["legs"])
    assert 0 < slip["jointProbability"] < 1


def test_preview_legs_multiply_to_the_combined_odds_with_no_leg_dropped(db):
    two_matches(db)
    from app.services import campaigns

    picked = campaigns._pick_legs(db, "UTC", campaigns.first_fillable_day(db, "UTC", 2.0), 2.0)
    assert len({p.match.id for p in picked}) == len(picked) == 2
    assert math.prod(p.odds for p in picked) == pytest.approx(2.0, rel=0.01)


def test_preview_stores_nothing(db):
    two_matches(db)
    preview_campaign(db, 2.0, 3, "UTC")
    assert db.query(Campaign).count() == 0


def test_excluded_markets_never_fill_a_slip(db):
    two_matches(db)
    result = preview_campaign(db, 2.0, 1, "UTC", BuildRules(markets=("btts",)))
    assert not result["feasible"]
    assert "no priced selections" in result["message"]


def test_excluded_leagues_never_fill_a_slip(db):
    two_matches(db)
    db.add(Competition(id="other", name="Other", provider="football-data"))
    db.commit()
    result = preview_campaign(db, 2.0, 1, "UTC", BuildRules(competitions=("other",)))
    assert not result["feasible"]
    assert "chosen leagues" in result["message"]


def test_pinned_matches_restrict_the_pool_and_explain_when_the_target_is_out_of_reach(db):
    two_matches(db)
    result = preview_campaign(db, 2.0, 1, "UTC", BuildRules(pinned_matches=("ba",)))
    assert not result["feasible"]
    assert result["message"]


def test_early_estimates_are_included_by_default_and_labelled(db):
    for mid in ("ua", "ub"):
        match = fixture(db, mid)
        prices(db, match)
        _unvalidated(db, match)
    db.commit()
    result = preview_campaign(db, 2.0, 1, "UTC")
    assert result["feasible"] and result["unvalidatedIncluded"]
    assert all(not leg["validated"] for leg in result["slips"][0]["legs"])


def test_corners_and_shots_need_the_explicit_switch():
    from app.services.board import Candidate, allows

    def cand(family):
        return Candidate("m", "A vs B", "A", "B", "c", "C", "2026-01-01T00:00:00+00:00", f"{family}_ou_9.5",
                         family, "over", "Over", "Bet365", 1.8, 0.6, 0.55, False, False, False, 0.08, 0.5, 1, 1)

    assert allows(BuildRules(), cand("goals")) and allows(BuildRules(), cand("1x2"))
    assert not allows(BuildRules(), cand("corners")) and not allows(BuildRules(), cand("shots"))
    assert allows(BuildRules(include_unvalidated=True), cand("corners"))
    assert not allows(BuildRules(markets=("goals",), include_unvalidated=True), cand("corners"))


def test_created_campaign_remembers_its_rules(db):
    two_matches(db)
    rules = BuildRules(markets=("1x2",), competitions=("league",))
    campaign = create_campaign(db, 2.0, 2, "UTC", rules)
    stored = db.get(Campaign, campaign.id)
    assert BuildRules.from_json(stored.rules) == rules
    assert len(stored.legs) == 2


def test_default_rules_keep_earlier_behaviour(db):
    two_matches(db)
    campaign = create_campaign(db, 2.0, 1, "UTC")
    assert len(db.get(Campaign, campaign.id).legs) == 2
    assert BuildRules.from_json(db.get(Campaign, campaign.id).rules) == BuildRules()


def test_stale_prices_are_named_as_the_reason(db):
    for mid in ("sa", "sb"):
        match = fixture(db, mid)
        prices(db, match, age=900)
        forecast(db, match)
    db.commit()
    from test_campaign_rules import _age_capture

    _age_capture(db, 900)
    result = preview_campaign(db, 2.0, 1, "UTC")
    assert not result["feasible"]
    assert "price newer than 6 hours" in result["message"]


def test_copy_uses_plain_words_not_validation_jargon(db):
    two_matches(db)
    text = preview_campaign(db, 2.0, 1, "UTC", BuildRules(markets=("btts",)))["message"]
    assert "validated" not in text.lower()


def test_preview_funnel_counts_what_was_checked_and_what_the_choices_left_out(db):
    for mid in ("fa", "fb"):
        match = fixture(db, mid)
        prices(db, match)
        forecast(db, match)
    db.commit()
    result = preview_campaign(db, 2.0, 1, "UTC", BuildRules(markets=("btts",)))
    funnel = result["funnel"]
    assert funnel["matches"] == 2 and funnel["matchesWithFreshPrice"] == 2
    assert funnel["pricesChecked"] >= 2 and funnel["passing"] == 0
    assert [r for r in funnel["removed"] if r["rule"] == "your_choices"][0]["count"] >= 2
    assert not result["feasible"] and result["message"]


def test_the_closest_combination_is_returned_when_the_target_is_out_of_reach(db):
    two_matches(db)
    result = preview_campaign(db, 9.0, 1, "UTC")
    assert not result["feasible"]
    assert result["closest"] and result["closest"]["onTarget"] is False
    assert result["closest"]["combinedOdds"] < 9.0
    assert "closest is" in result["message"]


def test_no_early_estimate_option_when_the_user_already_included_them(db):
    for mid in ("ga", "gb"):
        match = fixture(db, mid)
        prices(db, match)
        _unvalidated(db, match)
    db.commit()
    result = preview_campaign(db, 2.0, 1, "UTC", BuildRules(include_unvalidated=True))
    assert result["feasible"] and result["withEarlyEstimates"] is None
    assert result["funnel"]["passing"] >= 2
