from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pytest
from test_model_engine import fixture, history

from app.modeling.core import market_probabilities
from app.modeling.rich_counts import distribution, fit, predict
from app.modeling.team_context import snapshot
from app.models import ModelArtifact, StatObservation, StatPayload
from app.services.evidence import now_utc
from app.services.statistics_feed import (
    SCHEMA_VERSION,
    parse_statistics,
    store_statistics,
)


def test_extended_statistics_preserve_null_zero_and_percentages():
    values = parse_statistics([
        {"type":"Ball Possession","value":"62%"},
        {"type":"Total passes","value":200},
        {"type":"Passes accurate","value":150},
        {"type":"Red Cards","value":0},
        {"type":"Yellow Cards","value":None},
        {"type":"Free Kicks","value":12},
        {"type":"Goal Kicks","value":7},
        {"type":"Blocked Shots","value":4},
        {"type":"Corner Kicks","value":True},
        {"type":"Fouls","value":-1},
        {"type":"Shots off Goal","value":"NaN"},
    ])
    assert values == {"possession":.62,"passes":200,"passes_completed":150,"pass_accuracy":.75,
                      "red_cards":0,"free_kicks":12,"goal_kicks":7,"shots_blocked":4}
    assert parse_statistics([{"type":"Ball Possession","value":"101%"}]) == {}


def test_raw_payload_and_field_coverage_are_preserved_idempotently(db):
    m=fixture(db)
    from app.models import ProviderFixture
    mapping=db.query(ProviderFixture).filter_by(match_id=m.id).one()
    payload=[{"team":{"id":int(t)},"statistics":[{"type":"Total Shots","value":12},
                                                   {"type":"Ball Possession","value":"50%"}]} for t in (mapping.home_id,mapping.away_id)]
    assert store_statistics(db,mapping,payload)==2
    db.commit()
    assert store_statistics(db,mapping,payload)==0
    db.commit()
    assert db.query(StatPayload).count()==1
    assert db.query(StatObservation).count()==2
    raw=db.query(StatPayload).one()
    assert raw.schema_version==SCHEMA_VERSION
    assert "corners" in raw.coverage[m.home_team_id]["missing"]
    assert "possession" in raw.coverage[m.home_team_id]["available"]
    raw.coverage={}
    with pytest.raises(ValueError): db.commit()
    db.rollback()


def sample_history():
    at=now_utc()
    rows=[]
    for i in range(30):
        rows.append({"id":str(i),"competition":"league","kickoff":at-timedelta(days=32-i),
                     "home":"a","away":"b" if i%3==0 else "c",
                     "available_at":at-timedelta(days=31-i),
                     "stat_times":{"home":at-timedelta(days=31-i),"away":at-timedelta(days=31-i)},
                     "values":{"home":{"goals":2,"corners":5,"shots":12,"possession":.6},
                               "away":{"goals":1,"corners":3,"shots":8,"possession":.4}}})
    match=SimpleNamespace(id="future",home_team_id="a",away_team_id="b",kickoff_utc=at+timedelta(days=1))
    return at,rows,match


def test_context_excludes_future_and_unavailable_statistics():
    at,rows,m=sample_history()
    before=snapshot(rows,m,at)
    future={**rows[-1],"id":"future","kickoff":m.kickoff_utc,"values":{"home":{"goals":99},"away":{"goals":0}}}
    assert snapshot(rows+[future],m,at)==before
    # A correction that was only published after the decision cannot be an input.
    unavailable={**rows[-1],"id":"late","stat_times":{"home":at+timedelta(days=1),"away":at+timedelta(days=1)},
                 "values":{"home":{"goals":2,"corners":999},"away":{"goals":1,"corners":999}}}
    context=snapshot([unavailable],m,at)
    assert context["coverage"]["home"]["fields"]["corners"]==0
    assert context["features"]["home_corners_for_5"] is None
    research=snapshot([unavailable],m,at,reconstructed=True)
    assert research["coverage"]["home"]["fields"]["corners"]==1
    assert research["mode"]=="reconstructed_4h_lag"
    assert unavailable["stat_times"]["home"]>at


def test_context_h2h_and_recent_counts_are_not_duplicated():
    at,rows,m=sample_history()
    context=snapshot(rows,m,at)
    assert context["coverage"]["home"]["matches"]==20
    assert context["coverage"]["home"]["h2h_matches"]==10
    assert context["coverage"]["away"]["matches"]==10
    assert context["features"]["home_possession_for_5"]==pytest.approx(.6)
    assert context["features"]["home_possession_against_5"]==pytest.approx(.4)


def test_count_model_learns_statistics_and_preserves_line_order():
    rng=np.random.default_rng(42)
    records=[{"pressure":float(x),"optional":None if i%3 else 2.0} for i,x in enumerate(np.linspace(-2,2,180))]
    y=[[int(rng.poisson(np.exp(1+r['pressure']*.5))),int(rng.poisson(1.2))] for r in records]
    parameters=fit(records,y,penalty=10)
    assert predict(parameters,{"pressure":1.5})[0]>predict(parameters,{"pressure":-1.5})[0]
    parameters["temperature"]=1.2
    grid=distribution(parameters,{"pressure":1.0})
    assert grid.sum()==pytest.approx(1)
    probabilities=[market_probabilities(grid,f"goals_ou_{line}")["under"] for line in (1.5,2.5,3.5,4.5)]
    assert probabilities==sorted(probabilities)
    assert sum(market_probabilities(grid,"1x2").values())==pytest.approx(1)


def test_rich_model_serves_without_false_validation_claim(db):
    history(db, n=40)
    parameters=fit([{"home_goals_for_5":1.0+i/100} for i in range(50)], [[2,1] for _ in range(50)])
    at=now_utc()
    db.add(ModelArtifact(id="rich-test",competition_id="league",family="goals",trained_at=at-timedelta(seconds=1),
                        data_cutoff=at-timedelta(seconds=1),parameters=parameters,
                        metrics={"evaluation_mode":"reconstructed_4h_lag","validated_markets":[]},promoted=True))
    db.commit()
    from app.models import Match
    from app.services.poisson import make_forecast
    forecast=make_forecast(db,db.get(Match,"future"),"1x2",now_utc())
    assert forecast.artifact_id=="rich-test"
    assert forecast.evidence["validated"] is False
    assert forecast.evidence["evaluation_mode"]=="reconstructed_4h_lag"
    assert forecast.evidence["feature_coverage"]["home"]["matches"]==12
    assert forecast.evidence["sufficient_data"] is True
    assert forecast.evidence["coverage_mode"]=="fixture_sample"


def test_coverage_report_separates_two_team_payloads_from_missing_fields(db):
    from app.models import ProviderFixture
    from app.services.statistics_worker import coverage_report, enqueue_statistics

    match = fixture(db)
    match.status = "finished"
    match.provider = "football-data"
    match.home_score = 1
    match.away_score = 0
    match.kickoff_utc = now_utc() - timedelta(days=3)
    db.commit()
    mapping = db.query(ProviderFixture).filter_by(match_id=match.id).one()
    payload = [
        {
            "team": {"id": int(team)},
            "statistics": [
                {"type": "Total Shots", "value": 12},
                {"type": "Ball Possession", "value": "50%"},
            ],
        }
        for team in (mapping.home_id, mapping.away_id)
    ]
    assert store_statistics(db, mapping, payload) == 2
    db.commit()
    enqueue_statistics(db, [match.id])
    report = coverage_report(db)
    assert report["finished_matches"] == 1
    assert report["two_team_payloads"] == 1
    assert report["fields"]["shots"]["both_teams"] == 1
    assert report["fields"]["corners"]["none"] == 1
    assert report["fields"]["corners"]["rate"] == 0
    assert report["fields"]["goals"]["both_teams"] == 1
    assert report["queue"]["pending"] == 1


def test_baseline_forecast_records_fixture_sample_coverage(db):
    history(db, n=20)
    from app.models import Match
    from app.services.poisson import make_forecast

    forecast = make_forecast(db, db.get(Match, "future"), "1x2", now_utc())
    assert forecast.evidence["feature_coverage"]["home"]["matches"] > 0
    assert forecast.evidence["coverage_mode"] == "fixture_sample"
    assert "sample_match_ids" in forecast.evidence
    from app.services.poisson import _projection

    copy = _projection(forecast).factors[-1]["explanation"]
    assert "Missing fields stay missing" in copy
    assert "fixture" in copy.lower() or "sample" in copy.lower()


def test_bundle_exposes_coverage_and_candidate_alternatives(db):
    from test_model_engine import prices

    from app.models import Forecast, Match
    from app.services.catalog import assemble_bundle

    history(db, n=20)
    match = db.get(Match, "future")
    prices(db, match)
    at = now_utc()
    coverage = {
        "home": {"matches": 12, "fields": {"shots": 4}, "h2h_matches": 2},
        "away": {"matches": 11, "fields": {"shots": 0}, "h2h_matches": 2},
    }
    db.add(
        Forecast(
            match_id=match.id,
            market="1x2",
            generated_at=at,
            data_cutoff=at,
            model_version="test",
            raw={"home": 0.5, "draw": 0.25, "away": 0.25},
            calibrated={"home": 0.5, "draw": 0.25, "away": 0.25},
            lower={"home": 0.45, "draw": 0.2, "away": 0.2},
            is_demo=False,
            evidence={
                "validated": True,
                "sufficient_data": True,
                "feature_coverage": coverage,
                "coverage_mode": "observed",
                "kickoff_utc": at.isoformat(),
            },
        )
    )
    db.add(
        Forecast(
            match_id=match.id,
            market="btts",
            generated_at=at,
            data_cutoff=at,
            model_version="test",
            raw={"yes": 0.8, "no": 0.2},
            calibrated={"yes": 0.8, "no": 0.2},
            lower={"yes": 0.75, "no": 0.15},
            is_demo=False,
            evidence={
                "validated": True,
                "sufficient_data": True,
                "feature_coverage": coverage,
                "coverage_mode": "observed",
                "kickoff_utc": at.isoformat(),
            },
        )
    )
    db.add(
        Forecast(
            match_id=match.id,
            market="corners_ou_9.5",
            generated_at=at,
            data_cutoff=at,
            model_version="test",
            raw={"over": 0.62, "under": 0.38},
            calibrated={"over": 0.62, "under": 0.38},
            lower={"over": 0.57, "under": 0.33},
            is_demo=False,
            evidence={
                "validated": True,
                "sufficient_data": True,
                "family": "corners",
                "expected_home": 5.2,
                "expected_away": 4.1,
                "training_matches": 24,
            },
        )
    )
    db.commit()
    compact = assemble_bundle(db, match, compact=True)
    assert compact.evidenceCoverage is None
    assert compact.candidates == []
    assert compact.sampleProjections == []
    bundle = assemble_bundle(db, match)
    assert bundle.evidenceCoverage.home.matches == 12
    assert bundle.evidenceCoverage.home.fields["shots"] == 4
    assert isinstance(bundle.sampleProjections, list)
    btts = next(item for item in bundle.candidates if item.market == "btts")
    assert btts.status == "unpriced"
    assert btts.isProMarket is False
    corners = next(item for item in bundle.candidates if item.market == "corners_ou_9.5")
    assert corners.isProMarket is True
    assert corners.status == "unpriced"
    assert bundle.headlinePick is not None
    assert bundle.headlinePick.market == "1x2"
    assert bundle.headlinePick.selection == "home"


def test_sample_projections_use_team_averages_not_matchup_baseline(db):
    from datetime import timedelta

    from test_model_engine import fixture

    from app.models import Match, ResultObservation, StatObservation
    from app.services.catalog import _sample_projections

    match = fixture(db, id="future")
    at = now_utc()
    # Home team (a) takes few shots; away team (b) takes many.
    for i, (hid, aid, hs, aws) in enumerate(
        (
            ("a", "c", 8, 10),
            ("a", "d", 9, 11),
            ("c", "a", 12, 7),
            ("b", "c", 22, 5),
            ("b", "d", 24, 6),
            ("c", "b", 4, 20),
        )
    ):
        mid = f"proj-{i}"
        kickoff = at - timedelta(days=i + 1)
        db.add(
            Match(
                id=mid,
                competition_id="league",
                home_team_id=hid,
                away_team_id=aid,
                kickoff_utc=kickoff,
                status="finished",
                updated_at=at,
                provider="football-data",
                home_score=1,
                away_score=0,
            )
        )
        db.flush()
        db.add(
            ResultObservation(
                match_id=mid,
                available_at=kickoff + timedelta(hours=2),
                source="archive",
                status="finished",
                home_score=1,
                away_score=0,
                is_demo=False,
            )
        )
        db.add(
            StatObservation(
                match_id=mid,
                team_id=hid,
                available_at=kickoff + timedelta(hours=2),
                source="archive",
                values={"shots": hs, "corners": 3},
                is_demo=False,
            )
        )
        db.add(
            StatObservation(
                match_id=mid,
                team_id=aid,
                available_at=kickoff + timedelta(hours=2),
                source="archive",
                values={"shots": aws, "corners": 4},
                is_demo=False,
            )
        )
    db.commit()
    projs = {item.id: item for item in _sample_projections(db, match)}
    assert "shots" in projs
    assert projs["shots"].away > projs["shots"].home
    assert projs["shots"].away >= 20
    assert projs["shots"].home <= 12


def test_match_sample_ignores_unrelated_league_history(db):
    from test_model_engine import fixture

    from app.modeling.data import match_sample
    from app.models import Competition, Match, ResultObservation, Team

    match = fixture(db)
    at = now_utc()
    db.add(Competition(id="other", name="Other", provider="football-data"))
    db.add(Team(id="z", name="z"))
    db.flush()
    for i, teams in enumerate((("a", "c"), ("b", "d"), ("z", "c"))):
        row = Match(
            id=f"s{i}",
            competition_id="league" if i < 2 else "other",
            home_team_id=teams[0],
            away_team_id=teams[1],
            kickoff_utc=at - timedelta(days=i + 1),
            status="finished",
            updated_at=at,
            provider="football-data",
            home_score=2,
            away_score=1,
        )
        db.add(row)
        db.flush()
        db.add(
            ResultObservation(
                match_id=row.id,
                available_at=row.kickoff_utc + timedelta(hours=2),
                source="archive",
                status="finished",
                home_score=2,
                away_score=1,
                is_demo=False,
            )
        )
    db.commit()
    sample = match_sample(db, match, at, "goals", per_team=12)
    assert set(sample["match_ids"]) == {"s0", "s1"}
    assert sample["coverage"]["home"]["matches"] == 1
    assert sample["coverage"]["away"]["matches"] == 1
    assert sample["mode"] == "fixture_sample"


def test_headline_pick_is_highest_priced_canonical_market(db):
    from test_model_engine import history, prices

    from app.models import Forecast, Match
    from app.services.catalog import assemble_bundle

    history(db, n=20)
    match = db.get(Match, "future")
    prices(db, match)
    at = now_utc()
    db.add(
        Forecast(
            match_id=match.id,
            market="1x2",
            generated_at=at,
            data_cutoff=at,
            model_version="test",
            raw={"home": 0.5, "draw": 0.25, "away": 0.25},
            calibrated={"home": 0.5, "draw": 0.25, "away": 0.25},
            lower={"home": 0.45, "draw": 0.2, "away": 0.2},
            is_demo=False,
            evidence={"validated": True, "sufficient_data": True},
        )
    )
    db.add(
        Forecast(
            match_id=match.id,
            market="goals_ou_1.5",
            generated_at=at,
            data_cutoff=at,
            model_version="test",
            raw={"over": 0.82, "under": 0.18},
            calibrated={"over": 0.82, "under": 0.18},
            lower={"over": 0.77, "under": 0.13},
            is_demo=False,
            evidence={"validated": True, "sufficient_data": True},
        )
    )
    from app.services.apifootball import _store_book_odds

    _store_book_odds(
        db,
        match.id,
        "Bet365",
        [("goals_ou_1.5", "over", 1.2), ("goals_ou_1.5", "under", 4.5)],
        at,
        match.id,
    )
    db.commit()
    bundle = assemble_bundle(db, match, compact=True)
    assert bundle.headlinePick is not None
    assert bundle.headlinePick.market == "goals_ou_1.5"
    assert bundle.headlinePick.selection == "over"
    assert bundle.headlinePick.probability == pytest.approx(0.82)

