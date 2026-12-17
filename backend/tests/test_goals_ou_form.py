from datetime import datetime, timedelta, timezone

from test_model_engine import fixture

from app.models import Match, ResultObservation
from app.services.evidence import now_utc
from app.services.evidence_layers import apply_evidence_layers
from app.services.goals_ou_form import (
    apply_goals_ou_form_layer,
    is_goals_total,
    line_hits,
    mix_weighted,
    smoothed_over_rate,
    team_goal_form,
)


def _kickoff(days_ago: int) -> datetime:
    return datetime(2026, 9, 16, tzinfo=timezone.utc) - timedelta(days=days_ago)


def _rows(team, scored_conceded, opponent="z"):
    rows = []
    for index, (scored, conceded) in enumerate(scored_conceded):
        home = index % 2 == 0
        rows.append(
            {
                "id": f"{team}-{index}",
                "home": team if home else opponent,
                "away": opponent if home else team,
                "kickoff": _kickoff(index + 1),
                "home_value": scored if home else conceded,
                "away_value": conceded if home else scored,
            }
        )
    return rows


def test_is_goals_total_only_for_match_ou():
    assert is_goals_total("goals_ou_2.5")
    assert not is_goals_total("1x2")
    assert not is_goals_total("corners_ou_9.5")
    assert not is_goals_total("goals_home_ou_1.5")


def test_team_goal_form_uses_last_five_gpg_and_conceded():
    rows = _rows("a", ((3, 0), (2, 1), (4, 1), (1, 0), (2, 2), (8, 0)))
    form = team_goal_form(rows, "a", limit=5)
    assert form["matches"] == 5
    assert form["gpg"] == 2.4
    assert form["gapg"] == 0.8
    assert 8.0 not in form["totals"]


def test_line_hits_and_laplace_smoothing():
    over, under = line_hits([4, 3, 3, 2, 1], 2.5)
    assert over == 3
    assert under == 2
    assert smoothed_over_rate(5, 5) == 6 / 7
    assert smoothed_over_rate(0, 5) == 1 / 7


def test_mix_drops_missing_xg_and_renormalizes():
    mixed, meta = mix_weighted(
        {
            "baseline": {"weight": 0.35, "probs": {"over": 0.5, "under": 0.5}},
            "rates": {"weight": 0.30, "probs": {"over": 0.8, "under": 0.2}},
            "line": {"weight": 0.25, "probs": {"over": 0.7, "under": 0.3}},
            "xg": {"weight": 0.10, "probs": None},
        }
    )
    assert meta["applied"] is True
    assert "xg" not in meta["weights"]
    assert abs(sum(meta["weights"].values()) - 1.0) < 1e-9
    assert mixed["over"] > 0.5


def _finished(db, match_id, home, away, home_score, away_score, days_ago, at):
    kickoff = at - timedelta(days=days_ago)
    db.add(
        Match(
            id=match_id,
            competition_id="league",
            home_team_id=home,
            away_team_id=away,
            kickoff_utc=kickoff,
            status="finished",
            updated_at=at,
            provider="football-data",
            home_score=home_score,
            away_score=away_score,
        )
    )
    db.flush()
    db.add(
        ResultObservation(
            match_id=match_id,
            available_at=kickoff + timedelta(hours=2),
            source="archive",
            status="finished",
            home_score=home_score,
            away_score=away_score,
            is_demo=False,
        )
    )


def test_form_layer_skips_corners(db):
    match = fixture(db, id="ou-corners")
    out, layer = apply_goals_ou_form_layer(
        db,
        match,
        "corners_ou_9.5",
        {"over": 0.7, "under": 0.3},
        now_utc(),
        demo=False,
    )
    assert out == {"over": 0.7, "under": 0.3}
    assert layer["applied"] is False
    assert layer["skipped"] == "not_goals_total"


def test_form_layer_skips_thin_last_five(db):
    match = fixture(db, id="ou-thin")
    at = now_utc()
    _finished(db, "thin-a", "a", "c", 3, 1, 2, at)
    db.commit()
    out, layer = apply_goals_ou_form_layer(
        db,
        match,
        "goals_ou_2.5",
        {"over": 0.55, "under": 0.45},
        at,
        demo=False,
    )
    assert layer["applied"] is False
    assert layer["formReady"] is False
    assert out["over"] == 0.55


def test_high_gpg_and_line_hits_lift_over(db):
    match = fixture(db, id="ou-hot")
    at = now_utc()
    for i in range(5):
        _finished(db, f"hot-a-{i}", "a", "c", 3, 1, i + 1, at)
        _finished(db, f"hot-b-{i}", "d", "b", 1, 3, i + 1, at)
    db.commit()
    baseline = {"over": 0.52, "under": 0.48}
    out, layer = apply_goals_ou_form_layer(
        db, match, "goals_ou_2.5", baseline, at, demo=False
    )
    assert layer["applied"] is True
    assert layer["formReady"] is True
    assert layer["home"]["gpg"] == 3.0
    assert layer["away"]["gpg"] == 3.0
    assert layer["home"]["gapg"] == 1.0
    assert layer["home"]["lineHitsOver"] == 5
    assert layer["away"]["lineHitsOver"] == 5
    assert layer["line"]["over"] == round(smoothed_over_rate(5, 5), 3)
    assert "rates" in layer["weights"]
    assert "line" in layer["weights"]
    assert out["over"] > baseline["over"]


def test_low_line_hits_cut_an_over_lean(db):
    match = fixture(db, id="ou-cold")
    at = now_utc()
    for i in range(5):
        _finished(db, f"cold-a-{i}", "a", "c", 1, 0, i + 1, at)
        _finished(db, f"cold-b-{i}", "d", "b", 0, 1, i + 1, at)
    db.commit()
    baseline = {"over": 0.72, "under": 0.28}
    out, layer = apply_goals_ou_form_layer(
        db, match, "goals_ou_2.5", baseline, at, demo=False
    )
    assert layer["applied"] is True
    assert layer["home"]["lineHitsOver"] == 0
    assert layer["away"]["lineHitsOver"] == 0
    assert out["over"] < baseline["over"]


def test_evidence_layers_record_form_for_totals(db):
    match = fixture(db, id="ou-layers")
    at = now_utc()
    for i in range(5):
        _finished(db, f"ly-a-{i}", "a", "c", 2, 2, i + 1, at)
        _finished(db, f"ly-b-{i}", "d", "b", 2, 2, i + 1, at)
    db.commit()
    probs, layers = apply_evidence_layers(
        db,
        match,
        "goals_ou_2.5",
        {"over": 0.6, "under": 0.4},
        at,
        sufficient_data=True,
    )
    assert layers["form"]["applied"] is True
    assert layers["form"]["home"]["matches"] == 5
    assert "line" in layers["form"]["weights"]
    assert abs(sum(probs.values()) - 1.0) < 1e-9


def _forecast(
    market,
    *,
    expected=2.6,
    form=True,
    rates=None,
    season=None,
):
    rates = rates or {"expectedHome": 1.5, "expectedAway": 1.1, "over": 0.73, "under": 0.27}
    return type(
        "F",
        (),
        {
            "market": market,
            "evidence": {
                "expected_home": expected * 0.6,
                "expected_away": expected * 0.4,
                "layers": {
                    "form": {
                        "applied": form,
                        "formReady": form,
                        "rates": rates,
                        "season": season or {"applied": False},
                    }
                },
            },
        },
    )()


def test_open_game_keeps_easy_overs_and_only_grinds_the_high_line():
    from app.services.goals_ou_form import goals_over_reason

    # Barcelona-style: one attack is live, season total ~4. Easy Overs stay up.
    forecast = _forecast(
        "goals_ou_1.5",
        season={
            "applied": True,
            "expectedTotal": 4.08,
            "home": {"gpg": 1.5, "gapg": 1.0, "played": 6},
            "away": {"gpg": 4.7, "gapg": 1.0, "played": 6},
        },
    )
    assert goals_over_reason(forecast, "over") is None
    assert goals_over_reason(forecast, "under") is None
    forecast.market = "goals_ou_2.5"
    assert goals_over_reason(forecast, "over") is None
    forecast.market = "goals_ou_3.5"
    assert goals_over_reason(forecast, "over") == "tight_goals_over"


def test_ordinary_over_1_5_is_not_hidden_just_because_it_is_easy():
    from app.services.goals_ou_form import goals_over_reason

    forecast = _forecast("goals_ou_1.5")
    assert goals_over_reason(forecast, "over") is None
    forecast.market = "goals_ou_2.5"
    assert goals_over_reason(forecast, "over") == "tight_goals_over"


def test_tight_over_is_withheld_when_form_total_barely_clears_the_line():
    from app.services.goals_ou_form import goals_over_reason

    forecast = _forecast(
        "goals_ou_1.5",
        rates={"expectedHome": 0.8, "expectedAway": 0.7, "over": 0.48, "under": 0.52},
    )
    assert goals_over_reason(forecast, "over") == "tight_goals_over"
    forecast.market = "goals_ou_3.5"
    forecast.evidence["layers"]["form"]["rates"] = {
        "expectedHome": 1.5,
        "expectedAway": 1.1,
        "over": 0.26,
        "under": 0.74,
    }
    assert goals_over_reason(forecast, "over") == "tight_goals_over"


def test_low_scoring_side_with_leaky_defence_can_still_go_over():
    from app.services.goals_ou_form import goals_over_reason

    # 0.9 GPG but 1.6 conceded vs a 1.2/1.3 side → total ~2.5, Over 1.5 is fair.
    forecast = _forecast(
        "goals_ou_1.5",
        season={
            "applied": True,
            "expectedTotal": 2.5,
            "home": {"gpg": 0.9, "gapg": 1.6, "played": 8},
            "away": {"gpg": 1.2, "gapg": 1.3, "played": 8},
        },
    )
    assert goals_over_reason(forecast, "over") is None


def test_season_tight_sides_block_over_even_if_last_five_were_open():
    from app.services.goals_ou_form import goals_over_reason

    forecast = _forecast(
        "goals_ou_1.5",
        rates={"expectedHome": 1.5, "expectedAway": 1.1, "over": 0.73, "under": 0.27},
        season={
            "applied": True,
            "expectedTotal": 1.8,
            "home": {"gpg": 0.9, "gapg": 0.9, "played": 8},
            "away": {"gpg": 0.8, "gapg": 1.0, "played": 8},
        },
    )
    assert goals_over_reason(forecast, "over") == "tight_goals_over"


def test_over_survives_when_both_attacks_clear_the_line():
    from app.services.goals_ou_form import goals_over_reason

    forecast = _forecast(
        "goals_ou_2.5",
        rates={"expectedHome": 1.7, "expectedAway": 1.6, "over": 0.68, "under": 0.32},
    )
    assert goals_over_reason(forecast, "over") is None
