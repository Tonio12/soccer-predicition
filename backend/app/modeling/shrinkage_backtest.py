"""Walk-forward scoring of baseline shrinkage settings against stored results.

Rebuilds the serving fixture sample as of each kickoff, so a variant is judged on
the same evidence the live estimator would have had. Reports log loss and Brier
for the markets the product publishes, plus the bookmaker benchmark.
"""

import math
from collections import defaultdict
from datetime import timedelta

import numpy as np

from app.config import settings
from app.modeling.core import market_probabilities, score_grid, weights
from app.models import Match, OddsSnapshot
from app.services.evidence import utc

LEAGUE_WINDOW_DAYS = 365
MIN_LEAGUE_MATCHES = 60
MARKETS = ("1x2", "btts", "goals_ou_2.5")


def load_history(db) -> list[dict]:
    rows = (
        db.query(
            Match.id,
            Match.competition_id,
            Match.home_team_id,
            Match.away_team_id,
            Match.kickoff_utc,
            Match.home_score,
            Match.away_score,
        )
        .filter(
            Match.provider == "football-data",
            Match.status == "finished",
            Match.home_score.isnot(None),
            Match.away_score.isnot(None),
        )
        .order_by(Match.kickoff_utc)
        .all()
    )
    return [
        {
            "id": r[0],
            "competition": r[1],
            "home": r[2],
            "away": r[3],
            "kickoff": utc(r[4]),
            "home_value": float(r[5]),
            "away_value": float(r[6]),
        }
        for r in rows
    ]


def fixture_sample(by_team, row, limit) -> tuple[list[dict], dict[str, int]]:
    """Mirror match_sample: last `limit` per team, interleaved and de-duplicated."""
    recent = {
        team: [r for r in by_team[team] if r["kickoff"] < row["kickoff"]][-limit:][::-1]
        for team in (row["home"], row["away"])
    }
    ordered, seen = [], set()
    for index in range(limit):
        for team in (row["home"], row["away"]):
            history = recent[team]
            if index < len(history) and history[index]["id"] not in seen:
                seen.add(history[index]["id"])
                ordered.append(history[index])
    return ordered, {team: len(items) for team, items in recent.items()}


def league_means(by_competition, competition, cutoff, half_life):
    rows = [
        r
        for r in by_competition.get(competition, ())
        if cutoff - timedelta(days=LEAGUE_WINDOW_DAYS) <= r["kickoff"] < cutoff
    ]
    if len(rows) < MIN_LEAGUE_MATCHES:
        return None
    w = weights(rows, cutoff, half_life)
    if w.sum() <= 0:
        return None
    return (
        max(0.1, float(np.average([r["home_value"] for r in rows], weights=w))),
        max(0.1, float(np.average([r["away_value"] for r in rows], weights=w))),
    )


def estimate(rows, cutoff, home, away, half_life, prior, league=None):
    """The production baseline, with the shrink target and prior weight exposed."""
    w = weights(rows, cutoff, half_life)
    if not len(rows) or w.sum() <= 0:
        return None
    if league:
        lg_h, lg_a = league
    else:
        lg_h = max(0.1, float(np.average([r["home_value"] for r in rows], weights=w)))
        lg_a = max(0.1, float(np.average([r["away_value"] for r in rows], weights=w)))

    def rate(team, venue, field, mean):
        items = [(r, weight) for r, weight in zip(rows, w) if r[venue] == team]
        return (sum(r[field] * weight for r, weight in items) + prior * mean) / (
            sum(weight for _, weight in items) + prior
        )

    lh = rate(home, "home", "home_value", lg_h) * rate(away, "away", "home_value", lg_h) / lg_h
    la = rate(away, "away", "away_value", lg_a) * rate(home, "home", "away_value", lg_a) / lg_a
    return lh, la


def outcomes(row) -> dict[str, str]:
    h, a = row["home_value"], row["away_value"]
    return {
        "1x2": "home" if h > a else "away" if a > h else "draw",
        "btts": "yes" if h > 0 and a > 0 else "no",
        "goals_ou_2.5": "over" if h + a > 2.5 else "under",
    }


def book_probabilities(db, match_ids) -> dict[str, dict[str, float]]:
    """Pre-kickoff no-vig 1x2 consensus, pooled across books by median."""
    latest: dict[tuple[str, str, str], tuple] = {}
    for snapshot, kickoff in (
        db.query(OddsSnapshot, Match.kickoff_utc)
        .join(Match, Match.id == OddsSnapshot.match_id)
        .filter(OddsSnapshot.match_id.in_(match_ids), OddsSnapshot.market == "1x2")
        .order_by(OddsSnapshot.captured_at)
        .all()
    ):
        if utc(snapshot.captured_at) >= utc(kickoff):
            continue
        latest[(snapshot.match_id, snapshot.book, snapshot.selection)] = snapshot.odds
    by_book: dict[str, dict[str, dict[str, float]]] = defaultdict(
        lambda: defaultdict(dict)
    )
    for (match_id, book, selection), odds in latest.items():
        by_book[match_id][book][selection] = odds
    out = {}
    for match_id, books in by_book.items():
        pooled = defaultdict(list)
        for prices in books.values():
            if set(prices) != {"home", "draw", "away"}:
                continue
            total = sum(1 / o for o in prices.values())
            for selection, odds in prices.items():
                pooled[selection].append((1 / odds) / total)
        if len(pooled) != 3:
            continue
        medians = {k: float(np.median(v)) for k, v in pooled.items()}
        total = sum(medians.values())
        out[match_id] = {k: v / total for k, v in medians.items()}
    return out


class Score:
    def __init__(self):
        self.n = 0
        self.log_loss = 0.0
        self.brier = 0.0

    def add(self, probabilities: dict[str, float], actual: str):
        p = max(1e-12, probabilities.get(actual, 0.0))
        self.n += 1
        self.log_loss += -math.log(p)
        self.brier += sum(
            (v - (1.0 if k == actual else 0.0)) ** 2 for k, v in probabilities.items()
        )

    def report(self) -> tuple[float, float]:
        if not self.n:
            return float("nan"), float("nan")
        return self.log_loss / self.n, self.brier / self.n


def run(db, min_team_matches=None, half_life=None, limit_per_team=None):
    min_team_matches = min_team_matches or settings.prediction_min_team_matches
    half_life = half_life or settings.prediction_half_life_days
    limit_per_team = limit_per_team or settings.team_history_matches
    history = load_history(db)
    by_team = defaultdict(list)
    by_competition = defaultdict(list)
    for row in history:
        by_team[row["home"]].append(row)
        by_team[row["away"]].append(row)
        by_competition[row["competition"]].append(row)

    variants = [("sample", p) for p in (8, 6, 4, 3, 2, 1.5, 1, 0.5)]
    variants += [("league", p) for p in (8, 4, 3, 2, 1.5, 1, 0.5)]
    scores = {
        (target, prior, market): Score()
        for target, prior in variants
        for market in MARKETS
    }
    grids: dict[tuple[str, float], dict[str, tuple[float, float]]] = defaultdict(dict)
    graded = []
    for row in history:
        rows, counts = fixture_sample(by_team, row, limit_per_team)
        if min(counts.values()) < min_team_matches or len(rows) < 2:
            continue
        league = league_means(by_competition, row["competition"], row["kickoff"], half_life)
        if not league:
            continue
        actual = outcomes(row)
        kept = False
        for target, prior in variants:
            try:
                rates = estimate(
                    rows,
                    row["kickoff"],
                    row["home"],
                    row["away"],
                    half_life,
                    prior,
                    league if target == "league" else None,
                )
                if not rates:
                    continue
                grid = score_grid(*rates)
                for market in MARKETS:
                    probabilities = market_probabilities(grid, market)
                    scores[(target, prior, market)].add(probabilities, actual[market])
                grids[(target, prior)][row["id"]] = rates
                kept = True
            except (ValueError, OverflowError):
                continue
        if kept:
            graded.append(row)
    return {
        "scores": scores,
        "variants": variants,
        "graded": graded,
        "grids": grids,
        "half_life": half_life,
    }


def fitted_comparison(history, graded, half_life, window_days=30, min_train=150, kind="dixon_coles"):
    """League-wide attack/defence fit, refit each month, scored on the same fixtures.

    Availability timestamps in the archive are ingest-time, so this replay orders on
    kickoff instead; it answers whether the fitted family has the capacity the
    fixture-sample baseline lacks.
    """
    from app.modeling.core import expected_counts, fit_model

    by_competition = defaultdict(list)
    for row in history:
        by_competition[row["competition"]].append(dict(row, available_at=row["kickoff"] + timedelta(hours=2)))
    wanted = {row["id"] for row in graded}
    rates_by_id: dict[str, tuple[float, float, float, float]] = {}
    failures = 0
    for rows in by_competition.values():
        start = rows[0]["kickoff"] + timedelta(days=180)
        end = rows[-1]["kickoff"]
        while start <= end:
            stop = start + timedelta(days=window_days)
            train = [r for r in rows if r["kickoff"] < start]
            test = [r for r in rows if start <= r["kickoff"] < stop and r["id"] in wanted]
            if len(train) < min_train or not test:
                start = stop
                continue
            try:
                parameters = fit_model(train, start, kind, half_life=half_life)
            except (ValueError, OverflowError):
                failures += 1
                start = stop
                continue
            for row in test:
                try:
                    lh, la = expected_counts(parameters, row["home"], row["away"])
                    score_grid(lh, la, parameters.get("rho", 0.0), parameters.get("alpha", 0.0))
                except (ValueError, OverflowError):
                    continue
                rates_by_id[row["id"]] = (
                    lh,
                    la,
                    parameters.get("rho", 0.0),
                    parameters.get("alpha", 0.0),
                )
            start = stop
    return {"rates": rates_by_id, "fit_failures": failures}


def anchor_report(db, result, target, prior, weights_to_try=(0.0, 0.15, 0.25, 0.35, 0.5, 0.75, 1.0)):
    """Score a blend of the chosen variant toward the pre-kickoff no-vig price."""
    graded = {row["id"]: row for row in result["graded"]}
    book = book_probabilities(db, list(graded))
    rows = []
    for weight in weights_to_try:
        model_only, blended, book_only = Score(), Score(), Score()
        for match_id, rates in result["grids"][(target, prior)].items():
            prices = book.get(match_id)
            if not prices:
                continue
            actual = outcomes(graded[match_id])["1x2"]
            model = market_probabilities(score_grid(*rates), "1x2")
            mixed = {
                k: (1 - weight) * v + weight * prices.get(k, 0.0)
                for k, v in model.items()
            }
            total = sum(mixed.values())
            model_only.add(model, actual)
            book_only.add(prices, actual)
            blended.add({k: v / total for k, v in mixed.items()}, actual)
        rows.append((weight, blended.report(), blended.n))
    return rows, model_only.report(), book_only.report()


def confidence_table(result, target, prior, book=None):
    """Predicted versus observed hit rate for the model's most likely 1x2 pick."""
    graded = {row["id"]: row for row in result["graded"]}
    bands = [(0.0, 0.4), (0.4, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 1.01)]
    buckets = {band: [0, 0.0, 0.0] for band in bands}
    for match_id, rates in result["grids"][(target, prior)].items():
        probabilities = market_probabilities(score_grid(*rates), "1x2")
        pick = max(probabilities, key=probabilities.get)
        p = probabilities[pick]
        hit = 1.0 if outcomes(graded[match_id])["1x2"] == pick else 0.0
        for band in bands:
            if band[0] <= p < band[1]:
                buckets[band][0] += 1
                buckets[band][1] += p
                buckets[band][2] += hit
    return buckets


def main():
    from app.db import SessionLocal

    db = SessionLocal()
    try:
        result = run(db)
        scores = result["scores"]
        print(f"graded fixtures: {len(result['graded'])} (half-life {result['half_life']}d)\n")
        header = f"{'shrink target':<14}{'prior':>6}" + "".join(
            f"{m + ' logloss':>18}{'brier':>9}" for m in MARKETS
        )
        print(header)
        for target, prior in result["variants"]:
            line = f"{target:<14}{prior:>6}"
            for market in MARKETS:
                ll, brier = scores[(target, prior, market)].report()
                line += f"{ll:>18.4f}{brier:>9.4f}"
            print(line)

        best = min(
            result["variants"],
            key=lambda v: scores[(v[0], v[1], "1x2")].report()[0],
        )
        print(f"\nbest 1x2 log loss: shrink target {best[0]}, prior {best[1]}")

        print("\nmarket anchoring on the best variant (1x2, fixtures with pre-kickoff prices):")
        rows, model_only, book_only = anchor_report(db, result, *best)
        print(f"  model alone   logloss {model_only[0]:.4f}  brier {model_only[1]:.4f}")
        print(f"  book alone    logloss {book_only[0]:.4f}  brier {book_only[1]:.4f}")
        for weight, (ll, brier), n in rows:
            print(f"  anchor {weight:<5} logloss {ll:.4f}  brier {brier:.4f}  (n={n})")

        print("\nleague-wide fitted model versus the served baseline (same fixtures):")
        comparison = fitted_comparison(
            load_history(db), result["graded"], result["half_life"]
        )
        shared = set(comparison["rates"]) & set(result["grids"][best])
        graded_rows = {row["id"]: row for row in result["graded"]}
        for label, source in (("fitted dixon-coles", "fitted"), (f"baseline {best}", "baseline")):
            line = f"  {label:<22}"
            for market in MARKETS:
                score = Score()
                for match_id in shared:
                    rates = (
                        comparison["rates"][match_id]
                        if source == "fitted"
                        else result["grids"][best][match_id]
                    )
                    grid = score_grid(*rates)
                    score.add(
                        market_probabilities(grid, market),
                        outcomes(graded_rows[match_id])[market],
                    )
                ll, brier = score.report()
                line += f"{market} logloss {ll:.4f} brier {brier:.4f}   "
            print(line)
        print(f"  fixtures compared: {len(shared)}  fit failures: {comparison['fit_failures']}")
        top = sorted(
            (
                max(market_probabilities(score_grid(*comparison["rates"][m]), "1x2").values())
                for m in shared
            ),
            reverse=True,
        )
        base_top = sorted(
            (
                max(market_probabilities(score_grid(*result["grids"][best][m]), "1x2").values())
                for m in shared
            ),
            reverse=True,
        )
        print(
            f"  strongest favourite the fitted model expresses: {top[0] * 100:.1f}%"
            f" | baseline: {base_top[0] * 100:.1f}%"
        )
        print(
            f"  fixtures above 75%: fitted {sum(1 for p in top if p > 0.75)}"
            f" | baseline {sum(1 for p in base_top if p > 0.75)}"
        )

        for label, variant in (("current (prior 8, sample mean)", ("sample", 8)), (f"best {best}", best)):
            print(f"\nfavourite calibration — {label}:")
            print(f"  {'band':<12}{'n':>5}{'predicted':>11}{'observed':>10}")
            for band, (n, predicted, hits) in confidence_table(result, *variant).items():
                if not n:
                    continue
                print(
                    f"  {band[0]:.1f}-{min(band[1], 1.0):.1f}{'':<4}{n:>5}"
                    f"{predicted / n * 100:>10.1f}%{hits / n * 100:>9.1f}%"
                )
    finally:
        db.close()


if __name__ == "__main__":
    main()
