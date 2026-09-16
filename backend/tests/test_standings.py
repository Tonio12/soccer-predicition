from datetime import datetime, timedelta, timezone

from app.modeling.standings import (
    MIN_PLAYED,
    positions,
    season_start,
    standings_features,
    table,
)


def row(home, away, home_value, away_value, kickoff):
    return dict(
        id=f"{home}-{away}-{kickoff.date()}",
        home=home,
        away=away,
        home_value=home_value,
        away_value=away_value,
        kickoff=kickoff,
        available_at=kickoff + timedelta(hours=2),
    )


def league(start, rounds=4):
    """Four teams, `rounds` matchdays, with 'a' winning everything and 'd' losing."""
    order = [("a", "b"), ("c", "d"), ("a", "c"), ("b", "d"), ("a", "d"), ("b", "c")]
    rows = []
    for index in range(rounds):
        home, away = order[index % len(order)]
        rows.append(row(home, away, 2, 0, start + timedelta(days=7 * index)))
    return rows


def test_season_start_reads_the_break_from_the_calendar():
    """A July-to-June assumption is wrong for calendar-year competitions."""
    old = league(datetime(2025, 2, 1, tzinfo=timezone.utc), rounds=6)
    new = league(datetime(2026, 3, 1, tzinfo=timezone.utc), rounds=6)
    start = season_start(old + new, datetime(2026, 4, 20, tzinfo=timezone.utc))
    assert start == datetime(2026, 3, 1, tzinfo=timezone.utc)


def test_table_counts_only_matches_played_before_the_fixture():
    start = datetime(2026, 3, 1, tzinfo=timezone.utc)
    rows = league(start, rounds=6)
    kickoff = start + timedelta(days=7 * 3)
    standing = table(rows, kickoff, kickoff)
    assert sum(entry["played"] for entry in standing.values()) == 6
    assert standing["a"] == {"played": 2, "points": 6, "for": 4, "against": 0}
    assert positions(standing)["a"] == 1


def test_a_result_not_yet_available_is_not_in_the_table():
    """Availability is what a backtest could have known, not what the archive holds."""
    start = datetime(2026, 3, 1, tzinfo=timezone.utc)
    rows = league(start, rounds=6)
    kickoff = start + timedelta(days=7 * 3)
    late = table(rows, kickoff, cutoff=start - timedelta(days=1))
    assert late == {}


def test_features_are_absent_when_a_side_has_barely_played():
    """A promoted side three matches in gets no fabricated league-average standing."""
    start = datetime(2026, 3, 1, tzinfo=timezone.utc)
    rows = league(start, rounds=2)
    kickoff = start + timedelta(days=14)
    assert table(rows, kickoff, kickoff)["a"]["played"] < MIN_PLAYED
    assert standings_features(rows, "a", "b", kickoff, kickoff) == {}


def test_the_stronger_side_carries_a_positive_standing_delta():
    start = datetime(2026, 3, 1, tzinfo=timezone.utc)
    rows = league(start, rounds=6) + league(
        start + timedelta(days=42), rounds=6
    )
    kickoff = start + timedelta(days=84)
    features = standings_features(rows, "a", "d", kickoff, kickoff)
    assert features["ppg_delta"] > 0
    assert features["gd_delta"] > 0
    assert features["position_delta"] > 0
    mirrored = standings_features(rows, "d", "a", kickoff, kickoff)
    assert mirrored["ppg_delta"] == -features["ppg_delta"]
