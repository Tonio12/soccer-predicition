"""League table as it stood at a decision cutoff, derived from observed results.

The provider's standings endpoint reports the table as it looks now, which cannot be
used to fit or to score a fixture from an earlier season. Deriving the table from the
result ledger keeps every row point-in-time and costs no provider requests.
"""

from datetime import timedelta

from app.services.evidence import utc

# Competitions pause between seasons. Finding that pause in the fixture calendar avoids
# assuming a July-to-June year: Brasileirão and Libertadores run inside one calendar year.
SEASON_GAP_DAYS = 30
# Under this many matches a points rate describes the fixture list, not the team.
MIN_PLAYED = 3
# Matches of league-average evidence each side is charged before its own record counts.
PRIOR_MATCHES = 4.0


def season_start(rows, kickoff):
    """Start of the season containing `kickoff`, read from gaps in the calendar."""
    at = utc(kickoff)
    dates = sorted({utc(r["kickoff"]) for r in rows if utc(r["kickoff"]) < at})
    if not dates:
        return None
    start = dates[0]
    for previous, current in zip(dates, dates[1:]):
        if current - previous > timedelta(days=SEASON_GAP_DAYS):
            start = current
    return start


def table(rows, kickoff, cutoff):
    """Points, goals and matches played per team, for the season `kickoff` sits in.

    `rows` must be goal rows for a single competition. Only results already available
    at `cutoff` and played before `kickoff` are counted, so a row scored during a
    backtest sees exactly what was knowable then.
    """
    start = season_start(rows, kickoff)
    if start is None:
        return {}
    limit, seen = utc(kickoff), utc(cutoff)
    standing: dict[str, dict[str, float]] = {}
    for row in rows:
        played_at = utc(row["kickoff"])
        if played_at < start or played_at >= limit or utc(row["available_at"]) > seen:
            continue
        home, away = row["home_value"], row["away_value"]
        for team, scored, conceded in (
            (row["home"], home, away),
            (row["away"], away, home),
        ):
            entry = standing.setdefault(
                team, {"played": 0, "points": 0, "for": 0, "against": 0}
            )
            entry["played"] += 1
            entry["for"] += scored
            entry["against"] += conceded
            entry["points"] += 3 if scored > conceded else 1 if scored == conceded else 0
    return standing


def positions(standing):
    """Table order, one-based, by points then goal difference then goals scored."""
    ranked = sorted(
        standing.items(),
        key=lambda item: (
            -item[1]["points"],
            -(item[1]["for"] - item[1]["against"]),
            -item[1]["for"],
        ),
    )
    return {team: index + 1 for index, (team, _) in enumerate(ranked)}


def league_rates(standing):
    """Competition-wide points and goal difference per match played."""
    played = sum(entry["played"] for entry in standing.values())
    if not played:
        return None
    return sum(entry["points"] for entry in standing.values()) / played, 0.0


def standings_features(rows, home, away, kickoff, cutoff):
    """Table strength of the two sides, as differences a pooled fit can share.

    Rates are shrunk toward the competition's own mean, so a side three matches into a
    season is not credited with a full-season record. Returns an empty mapping when
    either side has too little of the current season played; a missing feature stays
    missing rather than being filled with a fabricated average.
    """
    standing = table(rows, kickoff, cutoff)
    rates = league_rates(standing)
    if not rates:
        return {}
    mean_points, mean_difference = rates
    entries = {side: standing.get(side) for side in (home, away)}
    if any(
        entry is None or entry["played"] < MIN_PLAYED for entry in entries.values()
    ):
        return {}

    def shrunk(entry):
        played = entry["played"] + PRIOR_MATCHES
        points = (entry["points"] + mean_points * PRIOR_MATCHES) / played
        difference = (
            entry["for"] - entry["against"] + mean_difference * PRIOR_MATCHES
        ) / played
        return points, difference

    home_points, home_difference = shrunk(entries[home])
    away_points, away_difference = shrunk(entries[away])
    order = positions(standing)
    return {
        # Scaled to roughly [-1, 1] to sit alongside the other optional features.
        "ppg_delta": (home_points - away_points) / 3,
        "gd_delta": max(-1.0, min(1.0, (home_difference - away_difference) / 3)),
        "position_delta": (order[away] - order[home]) / max(1, len(order) - 1),
    }
