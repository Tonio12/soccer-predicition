import time
from datetime import timedelta

from app.config import settings
from app.models import LIVE_PROVIDERS, Match, ResultObservation, StatObservation
from app.services.evidence import results_as_of, stats_as_of, utc
from app.services.market_specs import is_stat_family
from app.services.statistics_feed import STAT_NAMES

SAMPLE_FIELDS = ("goals", *sorted(set(STAT_NAMES.values())))


def training_rows(db, cutoff, competition, family="goals", demo=False):
    results = results_as_of(db, cutoff, competition, demo)
    result_map = {m.id: o for o, m in results}
    rows = []
    if family == "goals":
        for observation, match in results:
            rows.append(
                dict(
                    id=match.id,
                    home=match.home_team_id,
                    away=match.away_team_id,
                    kickoff=utc(match.kickoff_utc),
                    available_at=utc(observation.available_at),
                    home_value=observation.home_score,
                    away_value=observation.away_score,
                    observation_ids=[observation.id],
                )
            )
    elif not demo:
        pairs = {}
        for stat, match in stats_as_of(db, cutoff, competition):
            pairs.setdefault(match.id, {})[stat.team_id] = (stat, match)
        for mid, pair in pairs.items():
            match = next(iter(pair.values()))[1]
            home = pair.get(match.home_team_id)
            away = pair.get(match.away_team_id)
            if not home or not away:
                continue
            h, a = home[0], away[0]
            if h.values.get(family) is None or a.values.get(family) is None:
                continue
            rows.append(
                dict(
                    id=mid,
                    home=match.home_team_id,
                    away=match.away_team_id,
                    kickoff=utc(match.kickoff_utc),
                    available_at=max(
                        utc(h.available_at),
                        utc(a.available_at),
                        utc(result_map[mid].available_at),
                    ),
                    home_value=h.values[family],
                    away_value=a.values[family],
                    observation_ids=[h.id, a.id],
                )
            )
    lower = utc(cutoff) - timedelta(days=settings.prediction_history_days)
    return sorted(
        [r for r in rows if r["kickoff"] >= lower], key=lambda r: r["kickoff"]
    )


_STANDINGS_CACHE: dict[bool, tuple[float, dict[str | None, list[dict]]]] = {}


def standings_rows(db, competition=None, demo=False):
    """Finished results dated from when each score first became knowable.

    `results_as_of` answers with the newest observation for a match, whose availability
    for a backfilled season is the ingest run rather than the evening of the fixture.
    A table built from that looks empty for every historical fixture, so standings read
    first availability instead.

    Held for the whole process, not per session: every request opens its own session and
    a training sweep asks thousands of times. Callers filter by their own cutoff, so a
    result that lands during the cache window cannot leak into an earlier decision.
    """
    from sqlalchemy import func

    cached = _STANDINGS_CACHE.get(demo)
    if cached and time.monotonic() - cached[0] < settings.standings_cache_seconds:
        return cached[1].get(competition, [])
    first = (
        db.query(
            ResultObservation.match_id.label("match_id"),
            func.min(ResultObservation.available_at).label("available_at"),
        )
        .filter(
            ResultObservation.is_demo.is_(demo),
            ResultObservation.status == "finished",
            ResultObservation.home_score.isnot(None),
            ResultObservation.away_score.isnot(None),
        )
        .group_by(ResultObservation.match_id)
        .subquery()
    )
    # One sweep for every competition: eleven separate queries per request cost seconds.
    grouped: dict[str | None, list[dict]] = {}
    for match, available_at in (
        db.query(Match, first.c.available_at)
        .join(first, first.c.match_id == Match.id)
        .filter(
            Match.status == "finished",
            Match.home_score.isnot(None),
            Match.away_score.isnot(None),
        )
    ):
        row = dict(
            id=match.id,
            competition=match.competition_id,
            home=match.home_team_id,
            away=match.away_team_id,
            kickoff=utc(match.kickoff_utc),
            available_at=utc(available_at),
            home_value=match.home_score,
            away_value=match.away_score,
        )
        grouped.setdefault(match.competition_id, []).append(row)
        grouped.setdefault(None, []).append(row)
    _STANDINGS_CACHE[demo] = (time.monotonic(), grouped)
    return grouped.get(competition, [])


def feature_values(rows, home, away, kickoff, cutoff):
    """Rest is based only on previously observed fixtures; no future schedule/result leakage."""
    eligible = [
        r
        for r in rows
        if r["available_at"] <= utc(cutoff) and r["kickoff"] < utc(kickoff)
    ]

    def rest(team):
        dates = [r["kickoff"] for r in eligible if team in (r["home"], r["away"])]
        return (
            min(14.0, (utc(kickoff) - max(dates)).total_seconds() / 86400)
            if dates
            else 7.0
        )

    return {"rest_delta": (rest(home) - rest(away)) / 14.0}


def add_features(rows):
    return [
        dict(
            row,
            features=feature_values(
                rows, row["home"], row["away"], row["kickoff"], row["kickoff"]
            ),
        )
        for row in rows
    ]


def team_recent_matches(db, team_id, cutoff, limit=None, demo=False):
    """Last finished matches for one team before the decision cutoff."""
    limit = limit or settings.team_history_matches
    query = db.query(Match).filter(
        Match.status == "finished",
        Match.kickoff_utc < utc(cutoff),
        (Match.home_team_id == team_id) | (Match.away_team_id == team_id),
    )
    if demo:
        query = query.filter(Match.provider == "bootstrap")
    else:
        query = query.filter(Match.provider.in_(LIVE_PROVIDERS))
    return query.order_by(Match.kickoff_utc.desc()).limit(limit).all()


def _latest_results(db, match_ids, cutoff, demo=False):
    if not match_ids:
        return {}
    latest = {}
    for observation in (
        db.query(ResultObservation)
        .filter(
            ResultObservation.match_id.in_(match_ids),
            ResultObservation.available_at <= utc(cutoff),
            ResultObservation.is_demo.is_(demo),
        )
        .order_by(ResultObservation.available_at, ResultObservation.id)
    ):
        latest[observation.match_id] = observation
    return {
        mid: obs
        for mid, obs in latest.items()
        if obs.status == "finished"
        and obs.home_score is not None
        and obs.away_score is not None
    }


def _latest_stats(db, match_ids, cutoff):
    if not match_ids:
        return {}
    latest = {}
    for stat in (
        db.query(StatObservation)
        .filter(
            StatObservation.match_id.in_(match_ids),
            StatObservation.available_at <= utc(cutoff),
            StatObservation.is_demo.is_(False),
            StatObservation.period == "regular_time",
        )
        .order_by(StatObservation.available_at, StatObservation.id)
    ):
        latest[(stat.match_id, stat.team_id)] = stat
    return latest


def match_sample(db, match, cutoff, family="goals", per_team=None, demo=False):
    """Fixture-scoped rows: only the home/away teams' recent finished matches.

    Live serving uses this sample instead of a multi-year competition archive.
    Missing statistics stay absent; they are never filled with zeros.
    Count families keep only each side's most recent matches that actually
    recorded the field, so last season's shot rate cannot dominate.
    """
    at = utc(cutoff)
    search = per_team or (
        settings.count_search_matches
        if is_stat_family(family)
        else settings.team_history_matches
    )
    keep = per_team or (
        settings.count_history_matches
        if is_stat_family(family)
        else settings.team_history_matches
    )
    by_team = {
        team: team_recent_matches(db, team, at, search, demo)
        for team in (match.home_team_id, match.away_team_id)
    }
    ordered = []
    seen = set()
    for index in range(search):
        for team in (match.home_team_id, match.away_team_id):
            history = by_team[team]
            if index >= len(history):
                continue
            item = history[index]
            if item.id in seen:
                continue
            seen.add(item.id)
            ordered.append(item)
    match_ids = [item.id for item in ordered]
    results = _latest_results(db, match_ids, at, demo)
    stats = {} if demo else _latest_stats(db, match_ids, at)
    rows = []
    for item in ordered:
        observation = results.get(item.id)
        if not observation:
            continue
        if family == "goals":
            rows.append(
                dict(
                    id=item.id,
                    home=item.home_team_id,
                    away=item.away_team_id,
                    kickoff=utc(item.kickoff_utc),
                    available_at=utc(observation.available_at),
                    home_value=observation.home_score,
                    away_value=observation.away_score,
                    observation_ids=[observation.id],
                )
            )
            continue
        home = stats.get((item.id, item.home_team_id))
        away = stats.get((item.id, item.away_team_id))
        if (
            not home
            or not away
            or home.values.get(family) is None
            or away.values.get(family) is None
        ):
            continue
        rows.append(
            dict(
                id=item.id,
                home=item.home_team_id,
                away=item.away_team_id,
                kickoff=utc(item.kickoff_utc),
                available_at=max(
                    utc(home.available_at),
                    utc(away.available_at),
                    utc(observation.available_at),
                ),
                home_value=home.values[family],
                away_value=away.values[family],
                home_possession=home.values.get("possession"),
                away_possession=away.values.get("possession"),
                observation_ids=[home.id, away.id],
            )
        )
    if is_stat_family(family):
        used = {match.home_team_id: 0, match.away_team_id: 0}
        capped = []
        for row in rows:
            sides = [team for team in (row["home"], row["away"]) if team in used]
            if sides and all(used[team] >= keep for team in sides):
                continue
            capped.append(row)
            for team in sides:
                used[team] += 1
        rows = capped
        match_ids = [row["id"] for row in rows]
    meetings = [
        item
        for item in ordered
        if {item.home_team_id, item.away_team_id}
        == {match.home_team_id, match.away_team_id}
    ]
    coverage = {}
    for prefix, team in (
        ("home", match.home_team_id),
        ("away", match.away_team_id),
    ):
        recent = by_team[team]
        fields = {
            "goals": sum(1 for item in recent if item.id in results),
        }
        for field in SAMPLE_FIELDS:
            if field == "goals":
                continue
            fields[field] = sum(
                1
                for item in recent
                if (stat := stats.get((item.id, team))) is not None
                and (stat.values or {}).get(field) is not None
            )
        if is_stat_family(family):
            fields[family] = sum(
                1 for row in rows if team in (row["home"], row["away"])
            )
        coverage[prefix] = {
            "matches": len(recent),
            "fields": fields,
            "h2h_matches": len(meetings),
        }
    return {
        "rows": rows,
        "coverage": coverage,
        "match_ids": match_ids,
        "mode": "fixture_sample",
        "per_team": keep,
        "team_matches": {
            match.home_team_id: len(by_team[match.home_team_id]),
            match.away_team_id: len(by_team[match.away_team_id]),
        },
    }
