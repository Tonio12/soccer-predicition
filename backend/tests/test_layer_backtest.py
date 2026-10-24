"""Layer backtest on a small synthetic league: as-of samples, stages and gates."""

from datetime import timedelta

import numpy as np
import pytest

from app.modeling import layer_backtest as lb
from app.models import Competition, Match, ResultObservation, Team
from app.services.evidence import now_utc


def league(db, days=420, teams=8, seed=7):
    rng = np.random.default_rng(seed)
    db.add(Competition(id="sim", name="Sim", provider="football-data"))
    names = [f"t{i}" for i in range(teams)]
    for name in names:
        db.add(Team(id=name, name=name))
    db.flush()
    strength = {name: 0.5 * (i / teams - 0.5) for i, name in enumerate(names)}
    start = now_utc() - timedelta(days=days)
    index = 0
    for day in range(0, days, 3):
        order = rng.permutation(names)
        for home, away in zip(order[::2], order[1::2]):
            kickoff = start + timedelta(days=day, hours=15)
            h = int(rng.poisson(1.5 * np.exp(strength[home] - strength[away])))
            a = int(rng.poisson(1.1 * np.exp(strength[away] - strength[home])))
            mid = f"m{index}"
            index += 1
            db.add(Match(id=mid, competition_id="sim", home_team_id=home, away_team_id=away,
                         kickoff_utc=kickoff, status="finished", updated_at=kickoff,
                         provider="football-data", home_score=h, away_score=a))
            db.flush()
            db.add(ResultObservation(match_id=mid, available_at=kickoff + timedelta(hours=2),
                                     source="sim", status="finished", home_score=h,
                                     away_score=a, is_demo=False))
    db.commit()
    return index


def test_replay_sample_sees_only_earlier_results(db):
    league(db, days=90)
    replay = lb.Replay(db)
    fixture = replay.rows[-1]
    at = fixture["kickoff"] - lb.LEAD
    sample = replay.sample(fixture["home"], fixture["away"], at, "goals")
    assert sample["rows"]
    assert all(r["kickoff"] < at and r["available_at"] <= at for r in sample["rows"])
    assert sample["coverage"]["home"]["matches"] <= 12


def test_meetings_exclude_the_fixture_and_later_games(db):
    league(db, days=200)
    replay = lb.Replay(db)
    fixture = replay.rows[-1]
    meetings = replay.meetings(fixture["home"], fixture["away"], fixture["kickoff"], "goals")
    assert all(m["kickoffUtc"] < fixture["kickoff"].isoformat() for m in meetings)
    assert fixture["id"] not in {m["fixtureId"] for m in meetings}


def test_gate_needs_an_interval_below_zero_and_enough_fixtures():
    records = []
    for day in range(30):
        for _ in range(5):
            records.append({"date": f"2026-01-{day + 1:02d}T15:00", "actual": "home",
                            "new": {"home": 0.6, "away": 0.4}, "old": {"home": 0.5, "away": 0.5}})
    assert lb.gate(records, "new", "old")["passed"] is True
    assert lb.gate(records, "new", "old", require_n=1000)["passed"] is False
    assert lb.gate(records, "old", "new")["passed"] is False


def test_correlation_discount_needs_enough_pairs():
    assert lb.correlation_discount({"1x2": []})["ratio"] is None


def test_lower_bins_use_wilson_bounds_with_thirty_forecasts():
    records = [{"p": {"home": 0.75, "away": 0.25}, "actual": "home" if i % 4 else "away"} for i in range(40)]
    bins = lb.lower_bins(records)
    assert 0.5 < bins["home"]["7"] < 0.75
    assert "2" in bins["away"]


def test_full_run_writes_gated_config(db, monkeypatch, tmp_path):
    league(db)
    monkeypatch.setattr(lb, "START", now_utc() - timedelta(days=300))
    monkeypatch.setattr(lb, "PENALTIES", (20.0,))
    monkeypatch.setattr(lb, "UNKNOWN_ATTACK", (0.0, -0.2))
    monkeypatch.setattr(lb, "UNKNOWN_DEFENCE", (0.0,))
    monkeypatch.setattr(lb, "FIT_MIN_ROWS", 60)
    monkeypatch.setattr("app.config.settings.prediction_min_team_matches", 6)
    monkeypatch.setattr("app.config.settings.baseline_league_min_matches", 20)
    written = lb.write_reports(db, tmp_path, families=("goals",), config_out=tmp_path / "layers.json")
    import json

    before = json.loads((tmp_path / "before.json").read_text())
    after = json.loads((tmp_path / "after.json").read_text())
    config = json.loads((tmp_path / "layers.json").read_text())
    assert set(written) == {"before", "after", "config"}
    assert before["markets"]["1x2"]["stages"][:2] == ["raw", "mismatch"]
    assert before["markets"]["goals_ou_2.5"]["stages"][-2:] == ["form", "h2h"]
    assert after["markets"]["1x2"]["report"]["n"] > 0
    entry = config["markets"]["1x2"]
    assert entry["raw"] in ("fitted", "baseline")
    # Without priced fixtures the market weight cannot be fitted, so it stays off.
    assert entry["layers"]["anchor"]["enabled"] is False
    # The fitted blend weight must reach the served policy, not only the report.
    assert entry["blend"]["enabled"] is False
    from app.modeling.pipeline import market_policy

    assert market_policy("1x2", config).model_weight == 0.0
    for name, layer in entry["layers"].items():
        gate = entry["gates"].get(name)
        if layer.get("enabled"):
            assert gate["passed"] and gate["interval_95"][1] < 0
    assert config["families"]["goals"]["fitted"]["penalty"] == 20.0


def _priced_record(i, hit):
    return {
        "id": f"m{i}",
        "date": f"2026-03-{1 + i % 28:02d}T12:00:00+00:00",
        "actual": "home" if hit else "away",
        "implied": {"home": 0.60, "away": 0.40},
        "p": {"home": 0.70, "away": 0.30},
        "raw": {"home": 0.65, "away": 0.35},
    }


def test_bookmaker_comparison_scores_every_series_against_the_price():
    records = [_priced_record(i, hit=i % 3 != 0) for i in range(120)]
    legacy = {r["id"]: {"final": {"home": 0.62, "away": 0.38}} for r in records}
    table = lb.bookmaker_comparison(records, legacy, model_weight=0.2)
    assert table["n"] == 120
    for name in ("bookmaker", "served_before", "model_only", "served_after", "raw_model"):
        assert table[name]["n"] == 120
        assert table[name]["rps"] is not None and table[name]["log_loss"] is not None
    assert table["bookmaker"]["vs_bookmaker_95"] is None
    assert table["served_after"]["vs_bookmaker_95"] is not None
    blended = lb._mix(records[0]["implied"], records[0]["p"], 0.2)
    assert blended["home"] == pytest.approx(0.62)


def test_bookmaker_comparison_skips_unpriced_fixtures():
    records = [_priced_record(i, True) for i in range(40)]
    for r in records[:10]:
        r["implied"] = None
    assert lb.bookmaker_comparison(records, {}, model_weight=0.0)["n"] == 30


def test_policy_from_decision_carries_an_enabled_blend_weight():
    decision = {
        "layers": {}, "calibration": {"temperature": 1.0, "market_weight": 0.0},
        "raw": "baseline", "validated": False,
        "blend": {"enabled": True, "model_weight": 0.2},
    }
    assert lb.policy_from_decision(decision, {}).model_weight == pytest.approx(0.2)
    decision["blend"]["enabled"] = False
    assert lb.policy_from_decision(decision, {}).model_weight == 0.0
