"""Pre-match team, opponent and H2H summaries, with explicit availability modes."""

from collections import defaultdict
from datetime import timedelta

import numpy as np

from app.models import Match, ResultObservation, StatObservation
from app.services.evidence import now_utc, utc
from app.services.statistics_feed import STAT_NAMES

FIELDS = ("goals", *sorted(set(STAT_NAMES.values())))


def load_history(db, at=None):
    at = utc(at or now_utc())
    results = {}
    for obs, m in (
        db.query(ResultObservation, Match)
        .join(Match, Match.id == ResultObservation.match_id)
        .filter(
            ResultObservation.available_at <= at,
            ResultObservation.is_demo.is_(False),
            Match.kickoff_utc < at,
            Match.kickoff_utc >= at - timedelta(days=1095),
        )
        .order_by(ResultObservation.available_at, ResultObservation.id)
    ):
        results[m.id] = (obs, m)
    stats = {}
    for obs in (
        db.query(StatObservation)
        .filter(
            StatObservation.available_at <= at,
            StatObservation.is_demo.is_(False),
            StatObservation.period == "regular_time",
        )
        .order_by(StatObservation.available_at, StatObservation.id)
    ):
        stats[(obs.match_id, obs.team_id)] = obs
    rows = []
    for obs, m in results.values():
        if obs.status != "finished" or obs.home_score is None or obs.away_score is None:
            continue
        sides = {}
        for label, tid, goals in (
            ("home", m.home_team_id, obs.home_score),
            ("away", m.away_team_id, obs.away_score),
        ):
            stat = stats.get((m.id, tid))
            sides[label] = {"goals": goals, **(stat.values if stat else {})}
        rows.append(
            {
                "id": m.id,
                "competition": m.competition_id,
                "kickoff": utc(m.kickoff_utc),
                "home": m.home_team_id,
                "away": m.away_team_id,
                "values": sides,
                "available_at": utc(obs.available_at),
                "stat_times": {
                    side: utc(stats[(m.id, tid)].available_at)
                    if (m.id, tid) in stats
                    else None
                    for side, tid in (
                        ("home", m.home_team_id),
                        ("away", m.away_team_id),
                    )
                },
                "observation_ids": [obs.id],
                "stat_ids": [
                    stats[(m.id, t)].id
                    for t in (m.home_team_id, m.away_team_id)
                    if (m.id, t) in stats
                ],
            }
        )
    return sorted(rows, key=lambda r: (r["kickoff"], r["id"]))


def snapshot(history, match, at, reconstructed=False):
    cutoff = min(utc(at), utc(match.kickoff_utc))
    # Research uses an explicit 4h post-kickoff lag, never edits source records.
    eligible = [
        r
        for r in history
        if r["id"] != match.id
        and r["kickoff"] < cutoff
        and (
            r["kickoff"] + timedelta(hours=4) <= cutoff
            if reconstructed
            else r["available_at"] <= cutoff
        )
    ]
    league = defaultdict(list)
    strength = defaultdict(list)
    for r in eligible:
        for side, other in (("home", "away"), ("away", "home")):
            strength[r[side]].append(
                r["values"][side]["goals"] - r["values"][other]["goals"]
            )
            for field, value in r["values"][side].items():
                if (
                    field != "goals"
                    and not reconstructed
                    and (not r["stat_times"][side] or r["stat_times"][side] > cutoff)
                ):
                    continue
                league[(r["competition"], field)].append(value)
    means = {key: float(np.mean(vals)) for key, vals in league.items()}

    def field_value(r, side, field):
        if (
            field != "goals"
            and not reconstructed
            and (not r["stat_times"][side] or r["stat_times"][side] > cutoff)
        ):
            return None
        return r["values"][side].get(field)

    def scaled(r, side, field):
        value = field_value(r, side, field)
        if value is None:
            return None
        base = means.get((r["competition"], field), 0.1)
        return (
            value / max(base, 0.1)
            if field not in {"possession", "pass_accuracy"}
            else value
        )

    features = {}
    coverage = {}
    for prefix, team, opponent, venue in (
        ("home", match.home_team_id, match.away_team_id, "home"),
        ("away", match.away_team_id, match.home_team_id, "away"),
    ):
        recent = [r for r in eligible if team in (r["home"], r["away"])][-20:]
        coverage[prefix] = {"matches": len(recent), "fields": {}}
        features[prefix + "_matches"] = len(recent)
        features[prefix + "_rest_days"] = (
            min(30, (cutoff - recent[-1]["kickoff"]).total_seconds() / 86400)
            if recent
            else None
        )
        features[prefix + "_games_14d"] = sum(
            r["kickoff"] > cutoff - timedelta(days=14) for r in recent
        )
        features[prefix + "_strength"] = sum(strength[team][-20:]) / (
            len(strength[team][-20:]) + 8
        )
        opps = [r["away"] if r["home"] == team else r["home"] for r in recent]
        features[prefix + "_opponent_strength"] = (
            float(
                np.mean(
                    [
                        sum(strength[o][-20:]) / (len(strength[o][-20:]) + 8)
                        for o in opps
                    ]
                )
            )
            if opps
            else None
        )
        for field in FIELDS:
            coverage[prefix]["fields"][field] = sum(
                field_value(r, "home" if r["home"] == team else "away", field)
                is not None
                for r in recent
            )
            for direction in ("for", "against"):

                def values(rows, team=team, direction=direction, field=field):
                    out = []
                    for r in rows:
                        side = "home" if r["home"] == team else "away"
                        if direction == "against":
                            side = "away" if side == "home" else "home"
                        v = scaled(r, side, field)
                        if v is not None:
                            out.append(v)
                    return out

                for window in (5, 10, 20):
                    vals = values(recent[-window:])
                    key = f"{prefix}_{field}_{direction}_{window}"
                    features[key] = float(np.mean(vals)) if vals else None
                vals = values([r for r in recent if r[venue] == team])
                features[f"{prefix}_{field}_{direction}_venue"] = (
                    float(np.mean(vals)) if vals else None
                )
                vals = values(recent)
                features[f"{prefix}_{field}_{direction}_std"] = (
                    float(np.std(vals)) if vals else None
                )
                meetings = [
                    r
                    for r in eligible
                    if {r["home"], r["away"]} == {team, opponent}
                    and r["kickoff"] > cutoff - timedelta(days=730)
                ][-5:]
                weighted = []
                for r in meetings:
                    vs = values([r])
                    if vs:
                        weight = 2 ** (-(cutoff - r["kickoff"]).days / 180)
                        weighted.append((vs[0], weight))
                # Residual to recent team form; sparse meetings shrink toward 0.
                base = features[f"{prefix}_{field}_{direction}_20"]
                features[f"{prefix}_{field}_{direction}_h2h"] = sum(
                    (v - (base if base is not None else 1)) * w for v, w in weighted
                ) / (sum(w for _, w in weighted) + 5)
        meetings = [
            r
            for r in eligible
            if {r["home"], r["away"]} == {team, opponent}
            and r["kickoff"] > cutoff - timedelta(days=730)
        ]
        coverage[prefix]["h2h_matches"] = len(meetings)
        features[prefix + "_h2h_matches"] = len(meetings)
    return {
        "features": features,
        "coverage": coverage,
        "mode": "reconstructed_4h_lag" if reconstructed else "observed",
        "cutoff": cutoff.isoformat(),
    }


def public_snapshot(context):
    if not context:
        return None
    sides = {}
    for prefix in ("home", "away"):
        block = context["coverage"][prefix]
        sides[prefix] = {
            "matches": block["matches"],
            "h2hMatches": block.get("h2h_matches", 0),
            "fields": dict(block.get("fields") or {}),
        }
    return {
        "mode": context.get("mode"),
        "cutoff": context.get("cutoff"),
        "home": sides["home"],
        "away": sides["away"],
    }
