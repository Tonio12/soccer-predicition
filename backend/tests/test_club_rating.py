from datetime import datetime, timedelta, timezone

from test_favorite_win import _win_strip
from test_model_engine import fixture

from app.services.club_rating import fit_club_ratings
from app.services.count_mismatch import mismatch_signal
from app.services.evidence import now_utc
from app.services.favorite_win import consistent_favorite_side

AT = datetime(2026, 9, 18, tzinfo=timezone.utc)


def _row(match_id, competition, home, away, home_goals, away_goals, days):
    kickoff = AT - timedelta(days=days)
    return {
        "id": match_id,
        "competition": competition,
        "home": home,
        "away": away,
        "home_value": home_goals,
        "away_value": away_goals,
        "kickoff": kickoff,
        "available_at": kickoff,
    }


def _round_robin(competition, teams, days_from, score):
    rows = []
    day = days_from
    index = 0
    for i, home in enumerate(teams):
        for away in teams[i + 1 :]:
            hg, ag = score(home, away)
            rows.append(_row(f"{competition}-{index}", competition, home, away, hg, ag, day))
            index += 1
            day += 1
            hg, ag = score(away, home)
            rows.append(_row(f"{competition}-{index}", competition, away, home, hg, ag, day))
            index += 1
            day += 1
    return rows


def test_psg_outranks_a_premier_league_mid_table_side():
    ligue = ["psg", "l1", "l2", "l3", "l4", "l5"]
    premier = ["city", "arsenal", "brentford", "p4", "p5", "p6"]

    def ligue_score(home, away):
        if home == "psg":
            return 3, 0
        if away == "psg":
            return 0, 3
        return 1, 1

    def pl_score(home, away):
        return 1, 1

    rows = _round_robin("ligue1", ligue, 10, ligue_score) + _round_robin(
        "epl", premier, 40, pl_score
    )
    ratings = fit_club_ratings(rows, AT)
    assert ratings["psg"]["strength"] > ratings["brentford"]["strength"]
    assert ratings["psg"]["residual"] > ratings["l3"]["residual"]


def test_padded_weak_league_champion_does_not_outrank_a_pl_side():
    weak = ["champ", "w1", "w2", "w3", "w4", "w5"]
    premier = ["city", "arsenal", "brentford", "p4", "p5", "p6"]

    def weak_score(home, away):
        if home == "champ":
            return 4, 0
        if away == "champ":
            return 0, 4
        return 1, 1

    rows = _round_robin("moldovan", weak, 10, weak_score) + _round_robin(
        "epl", premier, 40, lambda h, a: (1, 1)
    )
    rows.append(_row("ucl-1", "ucl", "brentford", "champ", 3, 0, 3))
    rows.append(_row("ucl-2", "ucl", "city", "w1", 2, 0, 4))
    ratings = fit_club_ratings(rows, AT)
    assert ratings["brentford"]["strength"] > ratings["champ"]["strength"]


def test_same_league_leader_is_stronger_than_a_weak_peer():
    teams = ["barca", "sev", "s3", "s4", "s5", "s6"]

    def score(home, away):
        if home == "barca":
            return 3, 0
        if away == "barca":
            return 0, 3
        if home == "sev":
            return 0, 1
        if away == "sev":
            return 1, 0
        return 1, 1

    ratings = fit_club_ratings(_round_robin("laliga", teams, 8, score), AT)
    assert ratings["barca"]["strength"] > ratings["sev"]["strength"]


def test_mismatch_signal_uses_the_club_rating_gap():
    signal = mismatch_signal({"ppg_delta": 0.1}, [], "a", "b", club_delta=-0.8)
    assert signal == -0.8


def test_club_rating_vetoes_a_weaker_model_favourite(db, monkeypatch):
    match = fixture(db, id="future")
    at = now_utc()
    _win_strip(db, "a", "c", at)
    monkeypatch.setattr(
        "app.services.favorite_win.club_favorite_side",
        lambda *_args, **_kwargs: ("away", 0.9),
    )
    db.commit()
    assert (
        consistent_favorite_side(
            db, match, {"home": 0.64, "draw": 0.18, "away": 0.18}
        )
        is None
    )


def test_club_rating_can_name_the_favourite_when_the_win_line_is_muddy(db, monkeypatch):
    match = fixture(db, id="future")
    at = now_utc()
    _win_strip(db, "b", "c", at)
    monkeypatch.setattr(
        "app.services.favorite_win.club_favorite_side",
        lambda *_args, **_kwargs: ("away", 0.9),
    )
    db.commit()
    assert (
        consistent_favorite_side(
            db, match, {"home": 0.40, "draw": 0.30, "away": 0.30}
        )
        == "away"
    )
