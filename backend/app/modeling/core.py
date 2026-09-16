"""Time-weighted, regularized attack/defence count models and coherent markets."""

import math

import numpy as np
from scipy.optimize import minimize
from scipy.special import gammaln
from scipy.stats import nbinom, poisson

from app.services.evidence import utc
from app.services.market_specs import parse_market


def weights(rows, cutoff, half_life=180):
    return np.array(
        [
            2
            ** (
                -max(0, (utc(cutoff) - utc(r["kickoff"])).total_seconds() / 86400)
                / half_life
            )
            for r in rows
        ]
    )


def fit_model(
    rows, cutoff, kind="dixon_coles", half_life=180, penalty=5.0, features=()
):
    rows = [
        r
        for r in rows
        if utc(r["available_at"]) <= utc(cutoff) and utc(r["kickoff"]) < utc(cutoff)
    ]
    if len(rows) < 30:
        raise ValueError("At least 30 observed matches are required to fit a model")
    teams = sorted({r[side] for r in rows for side in ("home", "away")})
    index = {team: i for i, team in enumerate(teams)}
    n = len(teams)
    h = np.array([index[r["home"]] for r in rows])
    a = np.array([index[r["away"]] for r in rows])
    y = np.array([[r["home_value"], r["away_value"]] for r in rows], dtype=float)
    if not np.isfinite(y).all() or (y < 0).any() or (y != np.floor(y)).any():
        raise ValueError("Count observations must be finite nonnegative integers")
    w = weights(rows, cutoff, half_life)
    x = np.array(
        [[r.get("features", {}).get(f, 0.0) for f in features] for r in rows]
    ).reshape(len(rows), len(features))
    if not np.isfinite(x).all():
        raise ValueError("Invalid features")
    initial = np.zeros(2 + 2 * n + len(features) + 1)
    initial[0] = math.log(max(0.1, np.average(y[:, 1], weights=w)))
    initial[1] = math.log(max(0.1, np.average(y[:, 0], weights=w))) - initial[0]
    if kind == "negative_binomial":
        initial[-1] = math.log(0.1)

    def unpack(theta):
        attack = theta[2 : 2 + n] - theta[2 : 2 + n].mean()
        defence = theta[2 + n : 2 + 2 * n]
        effects = x @ theta[2 + 2 * n : -1]
        lh = np.exp(theta[0] + theta[1] + attack[h] + defence[a] + effects)
        la = np.exp(theta[0] + attack[a] + defence[h] - effects)
        return lh, la

    def objective(theta):
        lh, la = unpack(theta)
        mu = np.column_stack((lh, la))
        if kind == "negative_binomial":
            alpha = math.exp(theta[-1])
            size = 1 / alpha
            ll = (
                gammaln(y + size)
                - gammaln(size)
                - gammaln(y + 1)
                + size * np.log(size / (size + mu))
                + y * np.log(mu / (size + mu))
            )
        else:
            ll = y * np.log(mu) - mu - gammaln(y + 1)
        joint = ll.sum(axis=1)
        if kind == "dixon_coles":
            rho = theta[-1]
            # All four corrections must be positive for every training fixture.
            cells = np.column_stack(
                (
                    1 - lh * la * rho,
                    1 + lh * rho,
                    1 + la * rho,
                    np.full(len(rows), 1 - rho),
                )
            )
            if cells.min() <= 0:
                return 1e9 + abs(cells.min()) * 1e9
            tau = np.ones(len(rows))
            for home, away, col in ((0, 0, 0), (0, 1, 1), (1, 0, 2), (1, 1, 3)):
                mask = (y[:, 0] == home) & (y[:, 1] == away)
                tau[mask] = cells[mask, col]
            joint += np.log(tau)
        return float(-(w * joint).sum() + penalty * np.square(theta[2:-1]).sum())

    bounds = [(-3, 4), (-1, 1)] + [(-2, 2)] * (2 * n + len(features))
    bounds += [
        (-6, 1)
        if kind == "negative_binomial"
        else (-0.15, 0.15)
        if kind == "dixon_coles"
        else (0, 0)
    ]
    # A pooled fit carries hundreds of team ratings, where the budget that suits a
    # single competition stops the optimiser short of convergence.
    fitted = minimize(
        objective,
        initial,
        method="L-BFGS-B",
        bounds=bounds,
        options={
            "maxiter": max(500, 10 * len(initial)),
            "maxfun": max(15000, 60 * len(initial)),
        },
    )
    if not fitted.success or not math.isfinite(fitted.fun):
        raise ValueError(f"Model fitting failed: {fitted.message}")
    theta = fitted.x
    attack = theta[2 : 2 + n] - theta[2 : 2 + n].mean()
    return dict(
        kind=kind,
        intercept=float(theta[0]),
        home_advantage=float(theta[1]),
        attack=dict(zip(teams, map(float, attack))),
        defence=dict(zip(teams, map(float, theta[2 + n : 2 + 2 * n]))),
        coefficients=dict(zip(features, map(float, theta[2 + 2 * n : -1]))),
        rho=float(theta[-1]) if kind == "dixon_coles" else 0.0,
        alpha=math.exp(float(theta[-1])) if kind == "negative_binomial" else 0.0,
        half_life=half_life,
        penalty=penalty,
        training_matches=len(rows),
    )


def expected_counts(parameters, home, away, features=None):
    effect = sum(
        value * (features or {}).get(key, 0.0)
        for key, value in parameters.get("coefficients", {}).items()
    )
    attack, defence = parameters["attack"], parameters["defence"]
    # Unknown/promoted teams partially pool to league mean; serving coverage gate still applies.
    lh = math.exp(
        parameters["intercept"]
        + parameters["home_advantage"]
        + attack.get(home, 0)
        + defence.get(away, 0)
        + effect
    )
    la = math.exp(
        parameters["intercept"] + attack.get(away, 0) + defence.get(home, 0) - effect
    )
    if not all(math.isfinite(v) and 0 < v < 100 for v in (lh, la)):
        raise ValueError("Invalid fitted count means")
    return lh, la


def score_grid(lh, la, rho=0.0, alpha=0.0):
    def marginal(mu):
        distribution = (
            nbinom(1 / alpha, (1 / alpha) / (1 / alpha + mu))
            if alpha > 1e-6
            else poisson(mu)
        )
        end = int(distribution.ppf(1 - 1e-10))
        if end > 1000:
            raise ValueError("Count distribution exceeds supported tail range")
        return distribution.pmf(np.arange(max(2, end) + 1))

    grid = np.outer(marginal(lh), marginal(la))
    correction = np.array([[1 - lh * la * rho, 1 + lh * rho], [1 + la * rho, 1 - rho]])
    if (correction <= 0).any():
        raise ValueError("Dixon-Coles parameters invalid for this fixture")
    grid[:2, :2] *= correction
    return grid / grid.sum()


def market_probabilities(grid, market):
    spec = parse_market(market)
    if spec is None:
        return None
    h, a = np.indices(grid.shape)
    if market == "1x2" or spec.scope == "most":
        return {
            "home": float(grid[h > a].sum()),
            "draw": float(grid[h == a].sum()),
            "away": float(grid[h < a].sum()),
        }
    if market == "btts":
        yes = float(grid[(h > 0) & (a > 0)].sum())
        return {"yes": yes, "no": 1 - yes}
    total = h if spec.scope == "home" else a if spec.scope == "away" else h + a
    over = float(grid[total > spec.line].sum())
    return {"over": over, "under": 1 - over}


def baseline(rows, cutoff, home, away, half_life=180, prior=8, league=None):
    """Venue-normalized baseline: league-average teams reproduce league-average means.

    `league` is the competition-wide (home, away) mean to shrink toward. Falling back
    to the sample mean shrinks each side toward the other team it is being compared
    with, which flattens mismatches.
    """
    w = weights(rows, cutoff, half_life)
    if not len(rows) or w.sum() <= 0:
        return None
    if league:
        lg_h, lg_a = (max(0.1, float(value)) for value in league)
    else:
        lg_h = max(0.1, float(np.average([r["home_value"] for r in rows], weights=w)))
        lg_a = max(0.1, float(np.average([r["away_value"] for r in rows], weights=w)))

    def rate(team, venue, field, league):
        items = [(r, weight) for r, weight in zip(rows, w) if r[venue] == team]
        return (sum(r[field] * weight for r, weight in items) + prior * league) / (
            sum(weight for _, weight in items) + prior
        )

    lh = (
        rate(home, "home", "home_value", lg_h)
        * rate(away, "away", "home_value", lg_h)
        / lg_h
    )
    la = (
        rate(away, "away", "away_value", lg_a)
        * rate(home, "home", "away_value", lg_a)
        / lg_a
    )
    return lh, la
