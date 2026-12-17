"""Forecast stages shared by serving and the layer backtest.

Serving assembles `ForecastInputs` from the database; `layer_backtest` assembles the
same inputs from an as-of-kickoff replay. Both then run these functions, so a layer is
judged on exactly the code that serves it.

Order: model means -> count adjustments -> score grid -> probability layers ->
calibration (temperature and market weight) last. Every layer is off unless
`layer_config.json` enables it for that market, which the backtest does only when the
layer improved held-out log loss with a paired 95% interval wholly below zero.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from app.config import settings
from app.modeling.core import (
    baseline,
    expected_counts,
    market_probabilities,
    score_grid,
)
from app.services.market_specs import is_stat_family, parse_market

CONFIG_PATH = Path(__file__).with_name("layer_config.json")
COUNT_LAYERS = ("corners_form", "possession", "mismatch")
PROBABILITY_LAYERS = ("support", "form", "h2h")
CALIBRATION_LAYERS = ("temperature", "anchor")
LAYERS = COUNT_LAYERS + PROBABILITY_LAYERS + CALIBRATION_LAYERS


def family_of(market: str) -> str | None:
    spec = parse_market(market)
    if not spec:
        return None
    return "goals" if spec.family in ("1x2", "btts", "goals") else spec.family


def half_life(family: str) -> float:
    return (
        settings.count_half_life_days
        if is_stat_family(family)
        else settings.prediction_half_life_days
    )


def shrinkage_prior(family: str) -> float:
    return settings.count_shrinkage_prior if is_stat_family(family) else 8.0


def is_goals_total(market: str) -> bool:
    spec = parse_market(market)
    return bool(spec and spec.family == "goals" and spec.scope == "total" and spec.line)


@dataclass
class ForecastInputs:
    """Everything a forecast may use, as it stood at `at`."""

    home: str
    away: str
    at: datetime
    family: str
    rows: list[dict]
    goal_rows: list[dict]
    league: tuple[float, float] | None = None
    features: dict = field(default_factory=dict)
    club_delta: float | None = None
    # (home, away, meta) goal means implied by shots or xG; None when too thin.
    support: tuple | None = None
    meetings: list[dict] = field(default_factory=list)
    context: dict = field(default_factory=dict)
    artifact: dict | None = None
    fitted: dict | None = None


@dataclass
class MarketPolicy:
    """Which stages serve a market, with their fitted weights and gate evidence."""

    raw: str = "baseline"
    layers: dict = field(default_factory=dict)
    temperature: float = 1.0
    market_weight: float = 0.0
    model_weight: float = 0.0
    validated: bool = False
    lower_bins: dict = field(default_factory=dict)

    def enabled(self, name: str) -> bool:
        return bool((self.layers.get(name) or {}).get("enabled"))

    def parameter(self, name: str, key: str, default=None):
        return (self.layers.get(name) or {}).get(key, default)


_CONFIG_CACHE: dict[str, tuple[float, dict]] = {}


def load_config(path: Path | str | None = None) -> dict:
    """The committed gate output. A missing or unreadable file means every layer is off."""
    path = Path(path or settings.layer_config_path or CONFIG_PATH)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    cached = _CONFIG_CACHE.get(str(path))
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        config = json.loads(path.read_text())
    except (OSError, ValueError):
        config = {}
    _CONFIG_CACHE[str(path)] = (mtime, config)
    return config


def market_policy(market: str, config: dict | None = None) -> MarketPolicy:
    config = load_config() if config is None else config
    entry = (config.get("markets") or {}).get(market) or {}
    family = family_of(market)
    raw = ((config.get("families") or {}).get(family) or {}).get("raw", "baseline")
    calibration = entry.get("calibration") or {}
    blend = entry.get("blend") or {}
    return MarketPolicy(
        raw=raw,
        layers=entry.get("layers") or {},
        temperature=float(calibration.get("temperature", 1.0)),
        market_weight=float(calibration.get("market_weight", 0.0)),
        model_weight=float(blend.get("model_weight", 0.0)) if blend.get("enabled") else 0.0,
        validated=bool(entry.get("validated")),
        lower_bins=entry.get("lower_bins") or {},
    )


def model_means(inputs: ForecastInputs, source: str):
    """(home mean, away mean, rho, alpha) from the artifact, the fit, or the baseline."""
    if source == "artifact" and inputs.artifact:
        lh, la = expected_counts(
            inputs.artifact, inputs.home, inputs.away, inputs.features
        )
        return lh, la, inputs.artifact.get("rho", 0.0), inputs.artifact.get("alpha", 0.0)
    if source == "fitted" and inputs.fitted:
        lh, la = expected_counts(inputs.fitted, inputs.home, inputs.away, inputs.features)
        return lh, la, inputs.fitted.get("rho", 0.0), inputs.fitted.get("alpha", 0.0)
    rates = baseline(
        inputs.rows,
        inputs.at,
        inputs.home,
        inputs.away,
        half_life(inputs.family),
        prior=shrinkage_prior(inputs.family),
        league=inputs.league,
    )
    if not rates:
        raise ValueError("Empty fixture sample")
    return rates[0], rates[1], 0.0, 0.0


def _scaled(base: float, adjusted: float, scale: float) -> float:
    """Move a mean `scale` of the way, multiplicatively, toward its adjustment."""
    if base <= 0 or adjusted <= 0:
        return adjusted
    return base * (adjusted / base) ** scale


def corners_form_means(inputs: ForecastInputs, lh, la, *, possession: bool, scale=1.0):
    from app.services.corners_form import apply_corner_means

    mixed = apply_corner_means(
        inputs.rows,
        inputs.at,
        inputs.home,
        inputs.away,
        (lh, la),
        club_delta=inputs.club_delta,
        possession=possession,
    )
    if mixed[0] is None or not (mixed[2] or {}).get("applied"):
        return lh, la, mixed[2]
    return _scaled(lh, mixed[0], scale), _scaled(la, mixed[1], scale), mixed[2]


def mismatch_means(inputs: ForecastInputs, lh, la, alpha, scale=1.0):
    from app.services.count_mismatch import (
        MISMATCH_FAMILIES,
        adjust_count_means,
        mismatch_signal,
    )

    if inputs.family not in MISMATCH_FAMILIES:
        return lh, la, alpha, {"applied": False, "skipped": "family_without_blowout_tail"}
    signal = mismatch_signal(
        inputs.features,
        inputs.goal_rows,
        inputs.home,
        inputs.away,
        club_delta=inputs.club_delta,
    )
    new_h, new_a, meta = adjust_count_means(lh, la, signal, inputs.family)
    if not meta.get("applied"):
        return lh, la, alpha, meta
    alpha = max(alpha, float(meta["dispersion"]) * scale)
    return _scaled(lh, new_h, scale), _scaled(la, new_a, scale), alpha, meta


def _mix(base: dict, other: dict, weight: float) -> dict:
    if weight <= 0:
        return dict(base)
    mixed = {k: (1 - weight) * v + weight * other.get(k, 1 / len(base)) for k, v in base.items()}
    total = sum(mixed.values())
    return {k: v / total for k, v in mixed.items()} if total > 0 else dict(base)


def support_probabilities(inputs: ForecastInputs, market: str) -> tuple[dict | None, dict]:
    if market not in ("1x2", "btts") or not inputs.support:
        return None, {"skipped": "insufficient_support_coverage"}
    lh, la, meta = inputs.support
    try:
        probs = market_probabilities(score_grid(lh, la), market)
    except (ValueError, OverflowError):
        return None, {"skipped": "support_grid_failed"}
    return probs, dict(meta, expectedHome=round(lh, 3), expectedAway=round(la, 3))


def support_stage(inputs, market, probs, weight=None):
    """L2 shots/xG mix for 1x2 and BTTS. `weight=None` is the legacy coverage rule."""
    support, meta = support_probabilities(inputs, market)
    if not support:
        return dict(probs), {"applied": False, "weight": 0.0, **meta}
    if weight is None:
        fields = min(meta["homeFields"], meta["awayFields"])
        weight = min(settings.support_blend_max_weight, fields / (fields + 5.0))
    return _mix(probs, support, weight), {"applied": True, "weight": round(weight, 3), **meta}


def form_stage(inputs, market, probs, weights=None):
    """Goals over/under mixer. `weights=None` is the legacy hand-set split."""
    from app.services.goals_ou_form import form_components, mix_weighted

    if not is_goals_total(market):
        return dict(probs), {"applied": False, "skipped": "not_goals_total"}
    components, meta = form_components(
        inputs.goal_rows, inputs.home, inputs.away, market, inputs.support
    )
    if not components:
        return dict(probs), {"applied": False, "skipped": "no_form_components", **meta}
    weights = weights or {
        "baseline": settings.goals_ou_baseline_weight,
        "rates": settings.goals_ou_rates_weight,
        "line": settings.goals_ou_line_weight,
        "xg": settings.goals_ou_xg_weight,
    }
    blocks = {"baseline": {"weight": weights.get("baseline", 0.0), "probs": dict(probs)}}
    for name, values in components.items():
        blocks[name] = {"weight": weights.get(name, 0.0), "probs": values}
    mixed, mix_meta = mix_weighted(blocks)
    if not mixed:
        return dict(probs), {"applied": False, "skipped": "mix_failed", **meta}
    return mixed, {**meta, "applied": True, "weights": mix_meta["weights"]}


def h2h_stage(inputs, market, probs, scale=None):
    """H2H residual blend. `scale=None` is the legacy n/(n+3) rule with its cap."""
    from app.services.h2h import (
        blend_probabilities,
        h2h_count_market,
        h2h_supported_market,
    )

    if not h2h_supported_market(market) and not h2h_count_market(market):
        return dict(probs), {"applied": False, "skipped": "market_without_h2h"}
    if not inputs.meetings:
        return dict(probs), {"applied": False, "skipped": "no_meetings"}
    cap = settings.goals_ou_h2h_blend_max_weight if is_goals_total(market) else None
    blended, evidence = blend_probabilities(
        probs,
        inputs.meetings,
        market,
        inputs.context,
        max_weight=cap,
        at=inputs.at,
        scale=scale,
    )
    if not evidence:
        return dict(probs), {"applied": False, "skipped": "insufficient_h2h_sample"}
    return blended, {"applied": True, **evidence}


def calibrate(probs: dict, implied: dict | None, temperature=1.0, market_weight=0.0):
    """Market blend, then temperature. Runs last, on the final probabilities."""
    from app.services.poisson import calibrated_probabilities

    return calibrated_probabilities(
        probs,
        implied,
        {"market_weight": market_weight if implied else 0.0, "temperature": temperature},
    )


def run_pipeline(
    inputs: ForecastInputs,
    market: str,
    implied: dict | None,
    policy: MarketPolicy,
    source: str,
    artifact_calibration: dict | None = None,
    market_first: bool = False,
):
    """Serve one market in the corrected order. Returns raw, final and stage evidence."""
    lh, la, rho, alpha = model_means(inputs, source)
    layers: dict = {"order": []}
    if inputs.family == "corners" and policy.enabled("corners_form"):
        lh, la, meta = corners_form_means(
            inputs,
            lh,
            la,
            possession=policy.enabled("possession"),
            scale=policy.parameter("corners_form", "scale", 1.0),
        )
        layers["corners_form"] = meta
        layers["order"].append("corners_form")
    if policy.enabled("mismatch"):
        lh, la, alpha, meta = mismatch_means(
            inputs, lh, la, alpha, scale=policy.parameter("mismatch", "scale", 1.0)
        )
        layers["mismatch"] = meta
        layers["order"].append("mismatch")
    raw = market_probabilities(score_grid(lh, la, rho, alpha), market)
    probs = dict(raw)
    if policy.enabled("support"):
        probs, layers["support"] = support_stage(
            inputs, market, probs, policy.parameter("support", "weight", 0.0)
        )
        layers["order"].append("support")
    if policy.enabled("form"):
        probs, layers["form"] = form_stage(
            inputs, market, probs, policy.parameter("form", "weights")
        )
        layers["order"].append("form")
    if policy.enabled("h2h"):
        probs, layers["h2h"] = h2h_stage(
            inputs, market, probs, policy.parameter("h2h", "scale", 0.0)
        )
        layers["order"].append("h2h")
    if source == "artifact" and artifact_calibration:
        # The artifact was validated together with its own calibration.
        temperature = artifact_calibration.get("temperature", 1.0)
        weight = artifact_calibration.get("market_weight", 0.0)
    else:
        temperature = policy.temperature if policy.enabled("temperature") else 1.0
        weight = policy.market_weight if policy.enabled("anchor") else 0.0
    if market_first:
        # The caller blends with the bookmaker consensus; no temperature or old anchor here.
        temperature, weight = 1.0, 0.0
    probs = calibrate(probs, implied, temperature, weight)
    layers["calibration"] = {
        "temperature": temperature,
        "market_weight": weight if implied else 0.0,
        "last": True,
    }
    layers["order"].append("calibration")
    return raw, probs, {"expected_home": lh, "expected_away": la, "layers": layers}


def lower_bounds(probs: dict, bins: dict) -> dict:
    """Held-out calibration-bin Wilson lower bounds, else the configured buffer."""
    lower = {}
    for selection, p in probs.items():
        bound = (bins.get(selection) or {}).get(str(min(9, int(p * 10))))
        lower[selection] = (
            min(p, float(bound))
            if bound is not None
            else max(0.0, p - settings.selection_probability_buffer)
        )
    return lower


def finite_probabilities(probs: dict | None) -> bool:
    return bool(probs) and all(
        isinstance(v, float) and math.isfinite(v) and 0 <= v <= 1 for v in probs.values()
    )
