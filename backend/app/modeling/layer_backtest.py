"""Layer backtest: score every forecast stage on fixtures rebuilt as of kickoff.

Each finished fixture is replayed one hour before kickoff with what the serving code
could have used then, and each pipeline stage is scored on its own. The same pure
stage functions serve live forecasts (`app.modeling.pipeline`), so a layer is judged
on the code that ships it.

Availability, stated rather than assumed silently:
- results: first stored observation of the score (results are dated from the fixture);
- match statistics: treated as public four hours after kickoff. The archive's own
  timestamps are ingest times, so a strict replay would see almost none. This is the
  same reconstruction `rich_counts` labels `reconstructed_4h_lag`;
- prices: the stored pre-kickoff batches, read through `latest_batches` unchanged;
- head-to-head: earlier meetings of the two clubs held in this database.

Blocks are chronological by match date: tune (first half), gate (next quarter) and
report (last quarter). Priced fixtures exist only for recent weeks, so the market
weight is fitted on the first half of the priced dates and gated on the second; those
fit dates are removed from the report block for every market.
"""

from __future__ import annotations

import bisect
import itertools
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np

from app.config import settings
from app.modeling.core import fit_model, market_probabilities, score_grid
from app.modeling.evaluation import (
    benchmark_interval,
    paired_loss_interval,
    probability_metrics,
    wilson,
)
from app.modeling.pipeline import (
    ForecastInputs,
    MarketPolicy,
    calibrate,
    corners_form_means,
    form_stage,
    h2h_stage,
    half_life,
    mismatch_means,
    model_means,
    run_pipeline,
    support_stage,
)
from app.modeling.standings import standings_features
from app.modeling.training import actual_outcome
from app.services.club_rating import fit_club_ratings
from app.services.evidence import utc
from app.services.market_specs import is_stat_family, parse_market

LEAD = timedelta(hours=1)
STAT_LAG = timedelta(hours=4)
START = datetime(2023, 10, 1, tzinfo=timezone.utc)
GOAL_MARKETS = ("1x2", "btts", "goals_ou_1.5", "goals_ou_2.5", "goals_ou_3.5")
CORNER_MARKETS = ("corners_ou_8.5", "corners_ou_9.5", "corners_ou_10.5", "corners_ou_11.5")
SHOT_MARKETS = ("shots_ou_24.5", "shots_ou_25.5", "shots_ou_26.5")
FAMILY_MARKETS = {"goals": GOAL_MARKETS, "corners": CORNER_MARKETS, "shots": SHOT_MARKETS}
LEGACY_ANCHOR = 0.25
# Opponent-adjusted fit: one competition, a rolling year, refit every REFIT_DAYS.
FIT_WINDOW_DAYS = 365
FIT_MIN_ROWS = 150
REFIT_DAYS = 28
PENALTIES = (5.0, 20.0, 60.0)
UNKNOWN_ATTACK = (0.0,)
UNKNOWN_DEFENCE = (0.0,)


def _ts(value: datetime) -> float:
    return utc(value).timestamp()


class Replay:
    """In-memory copy of the evidence, answering `as of` questions without leakage."""

    def __init__(self, db):
        from sqlalchemy import func

        from app.models import (
            LIVE_PROVIDERS,
            Match,
            ModelArtifact,
            OddsSnapshot,
            ResultObservation,
            StatObservation,
        )

        self.db = db
        first = dict(
            db.query(ResultObservation.match_id, func.min(ResultObservation.available_at))
            .filter(
                ResultObservation.is_demo.is_(False),
                ResultObservation.status == "finished",
                ResultObservation.home_score.isnot(None),
            )
            .group_by(ResultObservation.match_id)
        )
        self.rows = []
        for m in (
            db.query(Match)
            .filter(
                Match.status == "finished",
                Match.provider.in_(LIVE_PROVIDERS),
                Match.home_score.isnot(None),
                Match.away_score.isnot(None),
            )
            .order_by(Match.kickoff_utc, Match.id)
        ):
            kickoff = utc(m.kickoff_utc)
            available = first.get(m.id)
            self.rows.append(
                {
                    "id": m.id,
                    "competition": m.competition_id,
                    "home": m.home_team_id,
                    "away": m.away_team_id,
                    "kickoff": kickoff,
                    "home_value": float(m.home_score),
                    "away_value": float(m.away_score),
                    "available_at": utc(available)
                    if available
                    else kickoff + timedelta(minutes=settings.result_settle_minutes),
                }
            )
        self.by_id = {r["id"]: r for r in self.rows}
        self.by_team = defaultdict(list)
        self.by_comp = defaultdict(list)
        self.by_pair = defaultdict(list)
        for r in self.rows:
            self.by_team[r["home"]].append(r)
            self.by_team[r["away"]].append(r)
            self.by_comp[r["competition"]].append(r)
            self.by_pair[frozenset((r["home"], r["away"]))].append(r)
        self.team_kicks = {t: [_ts(r["kickoff"]) for r in v] for t, v in self.by_team.items()}
        self.comp_kicks = {c: [_ts(r["kickoff"]) for r in v] for c, v in self.by_comp.items()}
        self.stats = {}
        for stat in (
            db.query(StatObservation)
            .filter(StatObservation.is_demo.is_(False), StatObservation.period == "regular_time")
            .order_by(StatObservation.available_at, StatObservation.id)
        ):
            self.stats[(stat.match_id, stat.team_id)] = stat.values or {}
        self.priced = {
            mid
            for (mid,) in db.query(OddsSnapshot.match_id)
            .join(Match, Match.id == OddsSnapshot.match_id)
            .filter(OddsSnapshot.captured_at < Match.kickoff_utc)
            .distinct()
        }
        self.artifacts = defaultdict(list)
        for artifact in (
            db.query(ModelArtifact)
            .filter(ModelArtifact.promoted.is_(True))
            .order_by(ModelArtifact.trained_at.desc())
        ):
            self.artifacts[(artifact.competition_id, artifact.family)].append(artifact)
        self._club = {}
        self._fits = {}
        self._league = {}

    # -- samples ---------------------------------------------------------------

    def recent(self, team, at, limit):
        index = bisect.bisect_left(self.team_kicks.get(team, []), _ts(at))
        return self.by_team.get(team, [])[max(0, index - limit) : index][::-1]

    def stat_values(self, match_id, team, at):
        row = self.by_id.get(match_id)
        if not row or row["kickoff"] + STAT_LAG > at:
            return None
        return self.stats.get((match_id, team))

    def sample(self, home, away, at, family):
        """Mirror of `match_sample` over the replay."""
        stat = is_stat_family(family)
        search = settings.count_search_matches if stat else settings.team_history_matches
        keep = settings.count_history_matches if stat else settings.team_history_matches
        by_team = {team: self.recent(team, at, search) for team in (home, away)}
        ordered, seen = [], set()
        for index in range(search):
            for team in (home, away):
                history = by_team[team]
                if index < len(history) and history[index]["id"] not in seen:
                    seen.add(history[index]["id"])
                    ordered.append(history[index])
        known = [item for item in ordered if item["available_at"] <= at]
        rows = []
        if not stat:
            rows = known
        else:
            for item in known:
                h = self.stat_values(item["id"], item["home"], at)
                a = self.stat_values(item["id"], item["away"], at)
                if not h or not a or h.get(family) is None or a.get(family) is None:
                    continue
                rows.append(
                    {
                        "id": item["id"],
                        "home": item["home"],
                        "away": item["away"],
                        "kickoff": item["kickoff"],
                        "available_at": item["kickoff"] + STAT_LAG,
                        "home_value": float(h[family]),
                        "away_value": float(a[family]),
                        "home_possession": h.get("possession"),
                        "away_possession": a.get("possession"),
                    }
                )
            used = {home: 0, away: 0}
            capped = []
            for row in rows:
                sides = [t for t in (row["home"], row["away"]) if t in used]
                if sides and all(used[t] >= keep for t in sides):
                    continue
                capped.append(row)
                for t in sides:
                    used[t] += 1
            rows = capped
        known_ids = {item["id"] for item in known}
        coverage = {}
        for prefix, team in (("home", home), ("away", away)):
            recent = by_team[team]
            fields = {"goals": sum(1 for item in recent if item["id"] in known_ids)}
            for field in ("shots", "xg", "corners"):
                fields[field] = sum(
                    1
                    for item in recent
                    if (values := self.stat_values(item["id"], team, at)) is not None
                    and values.get(field) is not None
                )
            if stat:
                fields[family] = sum(1 for row in rows if team in (row["home"], row["away"]))
            coverage[prefix] = {"matches": len(recent), "fields": fields}
        return {"rows": rows, "coverage": coverage}

    def league_means(self, competition, family, at):
        key = (competition, family, int(_ts(at) // 3600))
        if key in self._league:
            return self._league[key]
        lower = at - timedelta(days=settings.prediction_history_days)
        rows = self.by_comp.get(competition, [])
        end = bisect.bisect_left(self.comp_kicks.get(competition, []), _ts(at))
        start = bisect.bisect_left(self.comp_kicks.get(competition, []), _ts(lower))
        picked = []
        for r in rows[start:end]:
            if r["available_at"] > at:
                continue
            if family == "goals":
                picked.append((r["kickoff"], r["home_value"], r["away_value"]))
                continue
            h = self.stat_values(r["id"], r["home"], at)
            a = self.stat_values(r["id"], r["away"], at)
            if h and a and h.get(family) is not None and a.get(family) is not None:
                picked.append((r["kickoff"], float(h[family]), float(a[family])))
        floor = settings.count_league_min_matches if is_stat_family(family) else settings.baseline_league_min_matches
        value = None
        if len(picked) >= floor:
            days = np.array([max(0.0, (at - k).total_seconds() / 86400) for k, _, _ in picked])
            w = 2 ** (-days / half_life(family))
            if w.sum() > 0:
                value = (
                    float(np.average([p[1] for p in picked], weights=w)),
                    float(np.average([p[2] for p in picked], weights=w)),
                )
        self._league[key] = value
        return value

    def features(self, fixture, at):
        rows = self.by_comp.get(fixture["competition"], [])
        values = {}

        def rest(team):
            last = None
            for r in self.recent(team, fixture["kickoff"], 6):
                if r["competition"] == fixture["competition"] and r["available_at"] <= at:
                    last = r["kickoff"]
                    break
            return min(14.0, (fixture["kickoff"] - last).total_seconds() / 86400) if last else 7.0

        values["rest_delta"] = (rest(fixture["home"]) - rest(fixture["away"])) / 14.0
        values.update(
            standings_features(rows, fixture["home"], fixture["away"], fixture["kickoff"], at)
        )
        return values

    def club_delta(self, home, away, at):
        day = datetime(at.year, at.month, at.day, tzinfo=timezone.utc)
        if day not in self._club:
            self._club[day] = fit_club_ratings(
                [r for r in self.rows if r["available_at"] <= day and r["kickoff"] < day], day
            )
        ratings = self._club[day]
        if home not in ratings or away not in ratings:
            return None
        return float(ratings[home]["strength"] - ratings[away]["strength"])

    def meetings(self, home, away, at, family):
        past = [
            r for r in self.by_pair.get(frozenset((home, away)), []) if r["kickoff"] < at
        ][-5:][::-1]
        out = []
        for r in past:
            meeting = {
                "fixtureId": r["id"],
                "kickoffUtc": r["kickoff"].isoformat(),
                "homeTeamId": r["home"],
                "awayTeamId": r["away"],
                "homeGoals": int(r["home_value"]),
                "awayGoals": int(r["away_value"]),
                "totalGoals": int(r["home_value"] + r["away_value"]),
            }
            if is_stat_family(family):
                h = self.stat_values(r["id"], r["home"], at)
                a = self.stat_values(r["id"], r["away"], at)
                if h and a:
                    meeting["homeStats"], meeting["awayStats"] = h, a
            out.append(meeting)
        return out

    def artifact(self, competition, family, at, market):
        """Mirror of `_promoted_artifact`: trained before the decision, market-entitled."""
        for artifact in self.artifacts.get((competition, family), []):
            if utc(artifact.trained_at) > at or utc(artifact.data_cutoff) >= at:
                continue
            validated = (artifact.metrics or {}).get("validated_markets") or []
            if not validated or market in validated:
                return artifact
        return None

    def implied(self, match_id, at, markets):
        from app.services.quotes import latest_batches, market_consensus

        if match_id not in self.priced:
            return {}
        batches = latest_batches(self.db, match_id, at)
        return {m: market_consensus(batches, m) for m in markets}

    # -- fitted models ----------------------------------------------------------

    def period_start(self, at, days=REFIT_DAYS):
        origin = datetime(2020, 1, 6, tzinfo=timezone.utc)
        periods = math.floor((at - origin).total_seconds() / (days * 86400))
        return origin + timedelta(days=periods * days)

    def goal_fit(self, competition, at, penalty):
        """Diagnostic opponent-adjusted fit: one competition, the year before cutoff."""
        cutoff = self.period_start(at)
        key = ("goals", competition, cutoff, penalty)
        if key not in self._fits:
            lower = cutoff - timedelta(days=FIT_WINDOW_DAYS)
            rows = [
                r
                for r in self.by_comp.get(competition, [])
                if lower <= r["kickoff"] < cutoff and r["available_at"] <= cutoff
            ]
            params = None
            if len(rows) >= FIT_MIN_ROWS:
                try:
                    params = fit_model(
                        rows, cutoff, "dixon_coles", settings.prediction_half_life_days, penalty
                    )
                except (ValueError, OverflowError):
                    params = None
            self._fits[key] = params
        return self._fits[key]

    # -- fixtures ----------------------------------------------------------------

    def fixtures(self, family, start=START, fits=True):
        """Every finished fixture from `start`, with as-of inputs for `family`."""
        markets = FAMILY_MARKETS[family]
        for fixture in self.rows:
            if fixture["kickoff"] < start:
                continue
            outcomes = self.outcomes(fixture, markets, family)
            if not outcomes:
                continue
            at = fixture["kickoff"] - LEAD
            home, away = fixture["home"], fixture["away"]
            sample = self.sample(home, away, at, family)
            if not sample["rows"]:
                continue
            if family == "goals":
                counts = [sample["coverage"][s]["matches"] for s in ("home", "away")]
                needed = settings.prediction_min_team_matches
            else:
                counts = [sample["coverage"][s]["fields"].get(family, 0) for s in ("home", "away")]
                needed = settings.count_min_team_matches
            if min(counts) < needed:
                continue
            goal_rows = sample["rows"] if family == "goals" else self.sample(home, away, at, "goals")["rows"]
            features = self.features(fixture, at)
            support = None
            if family == "goals":
                from app.services.evidence_layers import support_goal_rates

                support = support_goal_rates(
                    self.sample(home, away, at, "xg"),
                    self.sample(home, away, at, "shots"),
                    goal_rows,
                    home,
                    away,
                    at,
                    league_xg=lambda: self.league_means(fixture["competition"], "xg", at),
                    league_shots=lambda: self.league_means(fixture["competition"], "shots", at),
                )
            inputs = ForecastInputs(
                home=home,
                away=away,
                at=at,
                family=family,
                rows=sample["rows"],
                goal_rows=goal_rows,
                league=self.league_means(fixture["competition"], family, at),
                features=features,
                club_delta=self.club_delta(home, away, at),
                support=support,
                meetings=self.meetings(home, away, at, family),
                context={"home_team_id": home, "away_team_id": away},
            )
            if not fits:
                fitted = {}
            elif family == "goals":
                fitted = {p: self.goal_fit(fixture["competition"], at, p) for p in PENALTIES}
            else:
                fitted = {}
            artifacts = {}
            if family == "goals":
                for market in markets:
                    artifact = self.artifact(fixture["competition"], family, at, market)
                    if artifact and all(
                        k in features for k in artifact.parameters.get("coefficients", {})
                    ) and artifact.parameters.get("kind") != "multi_stat_count_v1":
                        artifacts[market] = artifact
            yield {
                "id": fixture["id"],
                "competition": fixture["competition"],
                "date": fixture["kickoff"].isoformat(),
                "day": fixture["kickoff"].date(),
                "priced": fixture["id"] in self.priced,
                "implied": self.implied(fixture["id"], at, markets),
                "outcomes": outcomes,
                "inputs": inputs,
                "fits": fitted,
                "artifacts": artifacts,
            }

    def outcomes(self, fixture, markets, family):
        if family == "goals":
            values = {"home_value": fixture["home_value"], "away_value": fixture["away_value"]}
        else:
            h = self.stats.get((fixture["id"], fixture["home"]))
            a = self.stats.get((fixture["id"], fixture["away"]))
            if not h or not a or h.get(family) is None or a.get(family) is None:
                return None
            values = {"home_value": float(h[family]), "away_value": float(a[family])}
        return {m: actual_outcome(values, m) for m in markets}


# -- scoring -------------------------------------------------------------------


def _probs(lh, la, rho, alpha, market):
    return market_probabilities(score_grid(lh, la, rho, alpha), market)


def _loss(p, actual):
    return -math.log(max(1e-12, p[actual]))


def score(records, key="p", previous=None):
    """Log loss, Brier and n; with `previous`, the paired day-block 95% interval."""
    rows = [dict(r, p=r[key]) for r in records if r.get(key)]
    metrics = probability_metrics(rows)
    out = {"n": metrics["n"], "log_loss": metrics["log_loss"], "brier": metrics["brier"]}
    if previous:
        paired = [dict(r, p=r[key], baseline=r[previous]) for r in records if r.get(key) and r.get(previous)]
        out["vs_previous_95"] = paired_loss_interval(paired)
        out["vs_previous_mean"] = (
            float(np.mean([_loss(r["p"], r["actual"]) - _loss(r["baseline"], r["actual"]) for r in paired]))
            if paired
            else None
        )
    return out


def legacy_stages(item, market):
    """The pipeline as served before this rework, one cumulative stage at a time."""
    inputs = item["inputs"]
    family = inputs.family
    artifact = item["artifacts"].get(market)
    inputs.artifact = artifact.parameters if artifact else None
    source = "artifact" if artifact else "baseline"
    stages = []
    lh, la, rho, alpha = model_means(inputs, source)
    stages.append(("raw", _probs(lh, la, rho, alpha, market)))
    if family == "corners":
        clh, cla, _ = corners_form_means(inputs, lh, la, possession=False)
        stages.append(("corners_form", _probs(clh, cla, rho, alpha, market)))
        lh, la, _ = corners_form_means(inputs, lh, la, possession=True)
        stages.append(("possession", _probs(lh, la, rho, alpha, market)))
    if family in ("goals", "shots"):
        lh, la, alpha, _ = mismatch_means(inputs, lh, la, alpha)
        stages.append(("mismatch", _probs(lh, la, rho, alpha, market)))
    raw = stages[-1][1]
    implied = item["implied"].get(market)
    calibration = (
        artifact.parameters.get("calibrations", {}).get(market) if artifact else None
    )
    from app.services.poisson import calibrated_probabilities

    probs = calibrated_probabilities(raw, implied, calibration, LEGACY_ANCHOR if implied else 0.0)
    stages.append(("anchor", probs))
    if family == "goals":
        if parse_market(market).family == "goals":
            probs, _ = form_stage(inputs, market, probs)
            stages.append(("form", probs))
        else:
            probs, _ = support_stage(inputs, market, probs)
            stages.append(("support", probs))
    probs, _ = h2h_stage(inputs, market, probs)
    stages.append(("h2h", probs))
    inputs.artifact = None
    return stages


def block_of(day, bounds, anchor_fit):
    if anchor_fit and anchor_fit[0] <= day < anchor_fit[1]:
        return "anchor_fit"
    if day < bounds[0]:
        return "tune"
    if day < bounds[1]:
        return "gate"
    return "report"


def blocks(items):
    days = sorted({i["day"] for i in items if i["inputs"].family == "goals"})
    if not days:
        days = sorted({i["day"] for i in items})
    bounds = (days[int(len(days) * 0.5)], days[int(len(days) * 0.75)])
    priced = sorted({i["day"] for i in items if i["priced"]})
    anchor_fit = (priced[0], priced[len(priced) // 2]) if len(priced) >= 20 else None
    return bounds, anchor_fit


def legacy_report(items, markets, bounds, anchor_fit):
    out = {}
    for market in markets:
        records = []
        for item in items:
            try:
                stages = legacy_stages(item, market)
            except (ValueError, OverflowError):
                continue
            record = {
                "id": item["id"],
                "date": item["date"],
                "actual": item["outcomes"][market],
                "block": block_of(item["day"], bounds, anchor_fit),
                "priced": item["priced"],
                **{name: probs for name, probs in stages},
            }
            record["final"] = stages[-1][1]
            records.append(record)
        names = [name for name, _ in legacy_stages(items[0], market)] if items else []
        out[market] = {
            "stages": names,
            "report": _stage_table([r for r in records if r["block"] == "report"], names),
            "all": _stage_table(records, names),
            "priced_report": _stage_table(
                [r for r in records if r["block"] == "report" and r["priced"]], names
            ),
        }
        out[market]["_records"] = records
    return out


def _stage_table(records, names):
    table = {}
    previous = None
    for name in names:
        table[name] = score(records, name, previous)
        previous = name
    return table


# -- fitting and gating ----------------------------------------------------------


def _mean_loss(records, key):
    rows = [r for r in records if r.get(key)]
    return float(np.mean([_loss(r[key], r["actual"]) for r in rows])) if rows else math.inf


def gate(records, candidate, previous, require_n=0):
    """Pass only if the paired day-block interval for (candidate - previous) is below 0."""
    paired = [dict(r, p=r[candidate], baseline=r[previous]) for r in records if r.get(candidate) and r.get(previous)]
    interval = paired_loss_interval(paired)
    mean = (
        float(np.mean([_loss(r["p"], r["actual"]) - _loss(r["baseline"], r["actual"]) for r in paired]))
        if paired
        else None
    )
    passed = bool(interval and interval[1] < 0 and len(paired) >= require_n)
    return {"passed": passed, "n": len(paired), "interval_95": interval, "mean_difference": mean}


def _choose(records, keys):
    tune = [r for r in records if r["block"] == "tune"]
    scored = sorted((_mean_loss(tune, k), k) for k in keys)
    return scored[0][1] if scored and math.isfinite(scored[0][0]) else None


def _mix(market, model, model_weight):
    """The served blend: (1 - w) x market + w x model, renormalised."""
    mixed = {
        k: (1 - model_weight) * market[k] + model_weight * model[k] for k in market
    }
    total = sum(mixed.values())
    return {k: v / total for k, v in mixed.items()}


def fit_model_weight(records, market, max_weight, min_n):
    """Model share of the headline probability, gated against the pure market price.

    Records carry `block` ("anchor_fit" or "report"), `actual`, `date`, `model` and
    `implied` (consensus, or None when the fixture had no price). The weight is chosen on
    the fit block and served only if the paired day-block interval on the report block
    (blend minus market) lies wholly below zero with at least `min_n` fixtures.
    """
    out = {
        "enabled": False,
        "model_weight": 0.0,
        "fit_n": 0,
        "report_n": 0,
        "loss_market": None,
        "loss_blend": None,
        "interval": None,
        "reason": None,
        "market": market,
    }
    priced = [
        r for r in records if r.get("implied") and set(r["implied"]) == set(r["model"])
    ]
    fit_rows = [r for r in priced if r["block"] == "anchor_fit"]
    report_rows = [r for r in priced if r["block"] == "report"]
    out["fit_n"], out["report_n"] = len(fit_rows), len(report_rows)
    if len(fit_rows) < 30:
        out["reason"] = f"{len(fit_rows)} priced fit fixtures; need 30"
        return out
    grid = [round(float(w), 2) for w in np.arange(0.0, max_weight + 1e-9, 0.05)]

    def loss(rows, w):
        return float(
            np.mean([_loss(_mix(r["implied"], r["model"], w), r["actual"]) for r in rows])
        )

    best = grid[0]
    best_loss = loss(fit_rows, best)
    for w in grid[1:]:
        candidate = loss(fit_rows, w)
        if candidate < best_loss:
            best, best_loss = w, candidate
    if best == 0.0:
        out["reason"] = "the pure market price fits best"
        return out
    if len(report_rows) < min_n:
        out["reason"] = f"{len(report_rows)} priced report fixtures; need {min_n}"
        return out
    paired = [
        {
            "date": r["date"],
            "actual": r["actual"],
            "p": _mix(r["implied"], r["model"], best),
            "market": r["implied"],
        }
        for r in report_rows
    ]
    interval = paired_loss_interval(paired, benchmark="market")
    out["loss_market"] = loss(report_rows, 0.0)
    out["loss_blend"] = loss(report_rows, best)
    out["interval"] = interval
    if interval and interval[1] < 0:
        out["enabled"] = True
        out["model_weight"] = best
    else:
        out["reason"] = "the blend did not clearly beat the market price on the report block"
    return out


def fit_policies(items, markets, bounds, anchor_fit, log=print):
    """Choose the raw model and each layer per market, in serving order."""
    family = items[0]["inputs"].family if items else None
    decisions = {"families": {}, "markets": {}}
    for item in items:
        item["block"] = block_of(item["day"], bounds, anchor_fit)

    # Raw model: the opponent-adjusted fit against the baseline.
    fit_choice = None
    if family == "goals":
        best = None
        for penalty in PENALTIES:
            for ua, ud in itertools.product(UNKNOWN_ATTACK, UNKNOWN_DEFENCE):
                loss = []
                for item in items:
                    if item["block"] != "tune":
                        continue
                    params = item["fits"].get(penalty)
                    if not params:
                        continue
                    item["inputs"].fitted = params
                    try:
                        p = _probs(*model_means(item["inputs"], "fitted"), "1x2")
                    except (ValueError, OverflowError):
                        continue
                    loss.append(_loss(p, item["outcomes"]["1x2"]))
                if loss and (best is None or np.mean(loss) < best[0]):
                    best = (float(np.mean(loss)), penalty, ua, ud, len(loss))
        if best:
            fit_choice = {
                "kind": "dixon_coles",
                "penalty": best[1],
                "diagnostic_only": True,
                "half_life": settings.prediction_half_life_days,
                "window_days": FIT_WINDOW_DAYS,
                "min_rows": FIT_MIN_ROWS,
                "refit_days": REFIT_DAYS,
                "tune_log_loss_1x2": best[0],
                "tune_n": best[4],
            }

    def fitted_params(item):
        if not fit_choice:
            return None
        params = item["fits"].get(fit_choice["penalty"])
        if not params:
            return None
        return params

    for market in markets:
        records = []
        for item in items:
            inputs = item["inputs"]
            inputs.fitted = fitted_params(item)
            try:
                base = model_means(inputs, "baseline")
                fitted = model_means(inputs, "fitted") if inputs.fitted else None
            except (ValueError, OverflowError):
                continue
            records.append(
                {
                    "item": item,
                    "date": item["date"],
                    "actual": item["outcomes"][market],
                    "block": item["block"],
                    "means_baseline": base,
                    "means_fitted": fitted or base,
                    "baseline": _probs(*base, market),
                    "fitted": _probs(*(fitted or base), market),
                }
            )
        decision = {"layers": {}}
        gate_rows = [r for r in records if r["block"] == "gate"]
        raw_gate = gate(gate_rows, "fitted", "baseline", settings.min_validation_matches) if fit_choice else None
        # The fit is a diagnostic: it is reported, not served. Layers are gated on top
        # of the model that actually serves (the baseline, or a promoted artifact).
        source = "baseline"
        decision["raw"] = source
        decision["raw_gate"] = raw_gate
        decision["validated"] = False
        key = "means_" + source
        for r in records:
            r["current"] = r[source]
            r["means"] = r[key]

        # Count-mean layers, each gated against the pipeline so far.
        if family == "corners":
            for r in records:
                r["means_pre"] = r["means"]
            keys = []
            for scale in (0.25, 0.5, 1.0, 1.5):
                name = f"corners_form@{scale}"
                keys.append(name)
                for r in records:
                    lh, la, rho, alpha = r["means_pre"]
                    clh, cla, _ = corners_form_means(r["item"]["inputs"], lh, la, possession=False, scale=scale)
                    r[name] = _probs(clh, cla, rho, alpha, market)
                    r[name + "_means"] = (clh, cla, rho, alpha)
            decision["layers"]["corners_form"] = _decide(records, keys, "scale")
            if decision["layers"]["corners_form"]["enabled"]:
                scale = decision["layers"]["corners_form"]["scale"]
                name = "possession@1.0"
                for r in records:
                    lh, la, rho, alpha = r["means_pre"]
                    clh, cla, _ = corners_form_means(r["item"]["inputs"], lh, la, possession=True, scale=scale)
                    r[name] = _probs(clh, cla, rho, alpha, market)
                    r[name + "_means"] = (clh, cla, rho, alpha)
                decision["layers"]["possession"] = _decide(records, [name], "scale")
            else:
                decision["layers"]["possession"] = {"enabled": False, "reason": "requires corners_form"}
        if family in ("goals", "shots"):
            scale_keys = []
            for scale in (0.25, 0.5, 1.0, 1.5):
                name = f"mismatch@{scale}"
                scale_keys.append(name)
                for r in records:
                    lh, la, rho, alpha = r["means"]
                    mlh, mla, malpha, _ = mismatch_means(r["item"]["inputs"], lh, la, alpha, scale=scale)
                    r[name] = _probs(mlh, mla, rho, malpha, market)
                    r[name + "_means"] = (mlh, mla, rho, malpha)
            decision["layers"]["mismatch"] = _decide(records, scale_keys, "scale")

        # Probability layers.
        if market in ("1x2", "btts"):
            keys = []
            for weight in (0.05, 0.1, 0.15, 0.25, 0.35, 0.5):
                name = f"support@{weight}"
                keys.append(name)
                for r in records:
                    r[name], _ = support_stage(r["item"]["inputs"], market, r["current"], weight)
            decision["layers"]["support"] = _decide(records, keys, "weight")
        if parse_market(market).family == "goals" and parse_market(market).scope == "total":
            keys, options = [], {}
            steps = [i / 10 for i in range(11)]
            for b, ra, li in itertools.product(steps, steps, steps):
                xg = round(1 - b - ra - li, 10)
                if b < 0.1 or xg < -1e-9:
                    continue
                weights = {"baseline": b, "rates": ra, "line": li, "xg": max(0.0, xg)}
                name = "form@" + ",".join(f"{v:g}" for v in weights.values())
                keys.append(name)
                options[name] = weights
            components = {}
            for r in records:
                from app.services.goals_ou_form import form_components

                inputs = r["item"]["inputs"]
                components[id(r)] = form_components(inputs.goal_rows, inputs.home, inputs.away, market, inputs.support)[0]
            for name in keys:
                weights = options[name]
                for r in records:
                    parts = components[id(r)]
                    total = weights["baseline"] + sum(weights[k] for k in parts)
                    if not parts or total <= 0:
                        r[name] = r["current"]
                        continue
                    mixed = {
                        k: (weights["baseline"] * r["current"][k] + sum(weights[c] * parts[c][k] for c in parts)) / total
                        for k in r["current"]
                    }
                    s = sum(mixed.values())
                    r[name] = {k: v / s for k, v in mixed.items()}
            decision["layers"]["form"] = _decide(records, keys, "weights", options)
        keys = []
        for scale in (0.1, 0.2, 0.35, 0.5, 0.75, 1.0):
            name = f"h2h@{scale}"
            keys.append(name)
            for r in records:
                r[name], _ = h2h_stage(r["item"]["inputs"], market, r["current"], scale)
        decision["layers"]["h2h"] = _decide(records, keys, "scale")

        # Calibration last: temperature on tune, market weight on the priced fit half.
        for r in records:
            r["pre_calibration"] = r["current"]
        keys = []
        for t in np.arange(0.7, 1.55, 0.05):
            name = f"temperature@{t:.2f}"
            keys.append(name)
            for r in records:
                r[name] = calibrate(r["current"], None, float(t), 0.0)
        decision["layers"]["temperature"] = _decide(records, keys, "temperature")
        temperature = decision["layers"]["temperature"].get("temperature", 1.0) if decision["layers"]["temperature"]["enabled"] else 1.0
        blend_records = [
            {
                "block": r["block"],
                "actual": r["actual"],
                "date": r["date"],
                "model": r["pre_calibration"],
                "implied": r["item"]["implied"].get(market),
            }
            for r in records
        ]
        log(f"  {market}: layers fitted")
        decision["blend"] = fit_model_weight(
            blend_records,
            market,
            settings.blend_max_model_weight,
            settings.min_validation_matches,
        )
        # The guessed market anchor is replaced by the fitted, gated blend.
        decision["layers"]["anchor"] = {"enabled": False, "reason": "replaced by blend"}
        decision["calibration"] = {"temperature": temperature, "market_weight": 0.0}
        decisions["markets"][market] = decision
        for r in records:
            r.pop("item", None)
    if family:
        decisions["families"][family] = {
            "raw": "baseline",
            "fitted": fit_choice,
        }
    return decisions


def _decide(records, keys, parameter, options=None):
    """Fit the layer on tune, gate it on the gate block, and advance `current` if kept."""
    best = _choose(records, keys)
    if best is None:
        return {"enabled": False, "reason": "no tune fixtures"}
    for r in records:
        r["_previous"] = r["current"]
    verdict = gate(
        [r for r in records if r["block"] == "gate"],
        best,
        "_previous",
        settings.min_validation_matches,
    )
    value = options[best] if options else float(best.split("@")[1])
    result = {"enabled": verdict["passed"], parameter: value, "gate": verdict}
    if verdict["passed"]:
        for r in records:
            r["current"] = r[best]
            if best + "_means" in r:
                r["means"] = r[best + "_means"]
    return result


# -- final pipeline -------------------------------------------------------------


def policy_from_decision(decision, family_entry):
    layers = {}
    for name, entry in decision["layers"].items():
        layers[name] = {k: v for k, v in entry.items() if k not in ("gate",)}
    calibration = decision["calibration"]
    return MarketPolicy(
        raw=decision["raw"],
        layers=layers,
        temperature=calibration["temperature"],
        market_weight=calibration["market_weight"],
        model_weight=float(decision["blend"]["model_weight"])
        if (decision.get("blend") or {}).get("enabled")
        else 0.0,
        validated=decision["validated"],
    )


def after_records(items, market, policy, fit_choice, bounds, anchor_fit):
    """Score the final pipeline exactly as `make_forecast` will serve it."""
    records = []
    for item in items:
        inputs = item["inputs"]
        artifact = item["artifacts"].get(market)
        inputs.fitted = None
        if artifact:
            inputs.artifact = artifact.parameters
            source = "artifact"
        else:
            source = "baseline"
        try:
            raw, probs, meta = run_pipeline(
                inputs,
                market,
                item["implied"].get(market),
                policy if source != "artifact" else MarketPolicy(),
                source,
                artifact.parameters.get("calibrations", {}).get(market) if artifact else None,
            )
        except (ValueError, OverflowError):
            inputs.artifact = None
            continue
        inputs.artifact = None
        records.append(
            {
                "id": item["id"],
                "date": item["date"],
                "actual": item["outcomes"][market],
                "block": block_of(item["day"], bounds, anchor_fit),
                "priced": item["priced"],
                "implied": item["implied"].get(market),
                "p": probs,
                "raw": raw,
                "source": source,
                "validated": source == "artifact" or (source == "fitted" and policy.validated),
            }
        )
    return records


def bookmaker_comparison(records, legacy_by_id, model_weight):
    """Every served series scored on priced fixtures, with the bookmaker as the benchmark.

    Series: `bookmaker` (the margin-free consensus), `served_before` (the old stack with
    the guessed market anchor), `model_only`, `served_after` (consensus blended with the
    model at the fitted weight) and `raw_model`. The interval is the paired day-block 95%
    interval of log loss versus the bookmaker; wholly below zero means better than the price.
    """
    rows = [
        r for r in records if r.get("implied") and set(r["implied"]) == set(r["p"])
    ]
    series = {
        "bookmaker": lambda r: r["implied"],
        "served_before": lambda r: (legacy_by_id.get(r["id"]) or {}).get("final"),
        "model_only": lambda r: r["p"],
        "served_after": lambda r: _mix(r["implied"], r["p"], model_weight),
        "raw_model": lambda r: r["raw"],
    }
    out = {"n": len(rows), "model_weight": model_weight}
    for name, probabilities in series.items():
        scored = [
            {
                "p": probabilities(r),
                "actual": r["actual"],
                "date": r["date"],
                "bookmaker": r["implied"],
            }
            for r in rows
            if probabilities(r)
        ]
        metrics = probability_metrics(scored)
        out[name] = {
            "n": metrics["n"],
            "log_loss": metrics["log_loss"],
            "brier": metrics["brier"],
            "rps": metrics["rps"],
            "vs_bookmaker_95": None if name == "bookmaker" else benchmark_interval(scored),
        }
    return out


def lower_bins(records):
    """Wilson lower bounds per selection and decile bin, where 30+ forecasts exist."""
    bins = defaultdict(list)
    for r in records:
        for selection, p in r["p"].items():
            bins[(selection, min(9, int(p * 10)))].append(int(r["actual"] == selection))
    out = {}
    for (selection, b), hits in bins.items():
        if len(hits) >= 30:
            out.setdefault(selection, {})[str(b)] = wilson(sum(hits), len(hits))[0]
    return out


def correlation_discount(records_by_market):
    """Observed same-day joint hit rate over the product of predicted probabilities.

    Pairs are 70%+ selections from distinct fixtures on one calendar day, the shape a
    campaign ticket takes. Returns the day-block bootstrap lower bound, capped at 1,
    or None when fewer than 200 pairs exist.
    """
    picks = defaultdict(list)
    for market, records in records_by_market.items():
        for r in records:
            if r["block"] != "report":
                continue
            selection = max(r["p"], key=r["p"].get)
            if r["p"][selection] >= 0.70:
                picks[r["date"][:10]].append((r["id"], market, r["p"][selection], r["actual"] == selection))
    days = []
    for day, rows in picks.items():
        pairs = []
        for a, b in itertools.combinations(rows, 2):
            if a[0] == b[0]:
                continue
            pairs.append((a[2] * b[2], float(a[3] and b[3])))
        if pairs:
            days.append(pairs)
    total = sum(len(d) for d in days)
    if total < 200 or len(days) < 10:
        return {"pairs": total, "days": len(days), "ratio": None, "lower_95": None}
    rng = np.random.default_rng(20261013)

    def ratio(selected):
        expected = sum(p for d in selected for p, _ in d)
        hits = sum(h for d in selected for _, h in d)
        return hits / expected if expected else None

    draws = [ratio([days[i] for i in rng.integers(0, len(days), len(days))]) for _ in range(1000)]
    return {
        "pairs": total,
        "days": len(days),
        "ratio": ratio(days),
        "lower_95": float(np.quantile(draws, 0.025)),
    }


def run(db, families=("goals", "corners", "shots"), before_only=False, log=print):
    replay = Replay(db)
    log(f"loaded {len(replay.rows)} finished fixtures, {len(replay.priced)} priced")
    result = {"before": {}, "after": {}, "config": {"families": {}, "markets": {}}, "meta": {}}
    goal_bounds = None
    for family in families:
        items = []
        for item in replay.fixtures(family, fits=not before_only):
            items.append(item)
            if len(items) % 1000 == 0:
                log(f"  {family}: {len(items)} fixtures rebuilt")
        log(f"{family}: {len(items)} fixtures with sufficient as-of samples")
        if not items:
            result["meta"][family] = {"fixtures": 0}
            continue
        bounds, anchor_fit = blocks(items) if family == "goals" or goal_bounds is None else goal_bounds
        if family == "goals":
            goal_bounds = (bounds, anchor_fit)
        markets = FAMILY_MARKETS[family]
        legacy = legacy_report(items, markets, bounds, anchor_fit)
        result["meta"][family] = {
            "fixtures": len(items),
            "blocks": {
                "tune_before": str(bounds[0]),
                "report_from": str(bounds[1]),
                "anchor_fit": [str(d) for d in anchor_fit] if anchor_fit else None,
                "counts": {
                    b: sum(1 for i in items if block_of(i["day"], bounds, anchor_fit) == b)
                    for b in ("tune", "gate", "report", "anchor_fit")
                },
            },
        }
        legacy_records = {}
        for market in markets:
            legacy_records[market] = legacy[market].pop("_records")
            result["before"][market] = legacy[market]
        if before_only:
            continue
        decisions = fit_policies(items, markets, bounds, anchor_fit, log)
        family_entry = decisions["families"].get(family, {})
        result["config"]["families"][family] = family_entry
        after_by_market = {}
        for market in markets:
            decision = decisions["markets"][market]
            policy = policy_from_decision(decision, family_entry)
            records = after_records(items, market, policy, family_entry.get("fitted"), bounds, anchor_fit)
            after_by_market[market] = records
            report = [r for r in records if r["block"] == "report"]
            legacy_by_id = {r["id"]: r for r in legacy_records[market]}
            paired = [
                dict(r, before=legacy_by_id[r["id"]]["final"])
                for r in report
                if r["id"] in legacy_by_id
            ]
            served = score(report)
            served["vs_before_95"] = paired_loss_interval(
                [dict(r, baseline=r["before"]) for r in paired]
            )
            served["paired_n"] = len(paired)
            served["sources"] = {s: sum(1 for r in report if r["source"] == s) for s in ("artifact", "fitted", "baseline")}
            served["validated_share"] = (
                sum(r["validated"] for r in report) / len(report) if report else None
            )
            served["priced"] = score([r for r in report if r["priced"]])
            blend = decision.get("blend") or {}
            served["vs_bookmaker"] = bookmaker_comparison(
                report,
                legacy_by_id,
                float(blend.get("model_weight", 0.0)) if blend.get("enabled") else 0.0,
            )
            served["raw_model"] = score(report, "raw")
            result["after"][market] = {"report": served, "decision": decision}
            config_entry = {
                "raw": decision["raw"],
                "validated": decision["validated"],
                "layers": policy.layers,
                "calibration": decision["calibration"],
                "blend": decision["blend"],
                "lower_bins": lower_bins(report),
                "gates": {
                    "raw": decision["raw_gate"],
                    **{k: v.get("gate") for k, v in decision["layers"].items()},
                },
            }
            result["config"]["markets"][market] = config_entry
        if family == "goals":
            result["meta"]["correlation"] = correlation_discount(after_by_market)
    return result


def _clean(value):
    """JSON-safe copy: dates to strings, NaN and infinities to None."""
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (np.floating,)):
        return _clean(float(value))
    if isinstance(value, (np.integer,)):
        return int(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def write_reports(db, output_dir, families=("goals", "corners", "shots"), before_only=False, config_out=None):
    import json
    from pathlib import Path

    from app.services.evidence import now_utc

    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    result = run(db, families, before_only=before_only)
    from app.services.availability import history_coverage

    # Injuries and lineups exist only from the day collection began, so the ablation
    # reports its history size instead of a loss until the threshold is met.
    coverage = history_coverage(db)
    result["meta"]["availability_ablation"] = dict(
        coverage,
        status="evaluable" if coverage["validated"] else "insufficient_history",
        served=False,
    )
    stamp = now_utc().isoformat()
    assumptions = {
        "decision_lead": "1 hour before kickoff",
        "statistics_availability": "reconstructed: public 4 hours after kickoff",
        "h2h_source": "earlier meetings stored in this database",
        "refit_days": REFIT_DAYS,
        "blocks": "tune 50% / gate 25% / report 25% of match dates; anchor fitted on first half of priced dates, which are removed from report",
    }
    before = {"generated_at": stamp, "assumptions": assumptions, "meta": result["meta"], "markets": result["before"]}
    (directory / "before.json").write_text(json.dumps(_clean(before), indent=2) + "\n")
    written = {"before": str((directory / "before.json").resolve())}
    if not before_only:
        after = {"generated_at": stamp, "assumptions": assumptions, "meta": result["meta"], "markets": result["after"]}
        (directory / "after.json").write_text(json.dumps(_clean(after), indent=2) + "\n")
        written["after"] = str((directory / "after.json").resolve())
        if config_out:
            config = dict(result["config"], generated_at=stamp, correlation=result["meta"].get("correlation"))
            Path(config_out).write_text(json.dumps(_clean(config), indent=2) + "\n")
            written["config"] = str(Path(config_out).resolve())
    return written
