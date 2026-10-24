"""Only coherent, verified quote batches can enter predictions or slips."""

import math
from datetime import timedelta
from statistics import median

from sqlalchemy import func, select

from app.config import settings
from app.models import OddsSnapshot, QuoteEvidence
from app.services.evidence import now_utc, utc
from app.services.market_specs import parse_market


def latest_batches(db, match_id, as_of=None, max_age_minutes=None, by_capture=False):
    """Newest complete quote batch per book.

    `by_capture` measures age from when we fetched the price. The default also demands
    that the bookmaker itself changed the price recently, which hides stable prices on
    far-off fixtures although we re-read them minutes ago.
    """
    as_of = utc(as_of or now_utc())
    max_age = (
        max_age_minutes
        if max_age_minutes is not None
        else settings.odds_max_age_minutes
    )
    conditions = [
        OddsSnapshot.match_id == match_id,
        OddsSnapshot.captured_at <= as_of,
        QuoteEvidence.is_demo.is_(False),
        QuoteEvidence.period == "regular_time",
    ]
    if max_age > 0:
        conditions.append(
            OddsSnapshot.captured_at >= as_of - timedelta(minutes=max_age)
        )
    # Resolve the newest batch per book first. A busy fixture holds thousands of
    # snapshots and only the latest response from each book can be used.
    ranked = (
        select(
            OddsSnapshot.book,
            QuoteEvidence.batch_id,
            func.row_number()
            .over(
                partition_by=OddsSnapshot.book,
                order_by=(OddsSnapshot.captured_at.desc(), OddsSnapshot.id.desc()),
            )
            .label("rank"),
        )
        .join(QuoteEvidence, QuoteEvidence.quote_id == OddsSnapshot.id)
        .where(*conditions)
        .subquery()
    )
    batches = {
        row.batch_id
        for row in db.execute(select(ranked.c.batch_id).where(ranked.c.rank == 1))
    }
    if not batches:
        return {}
    rows = (
        db.query(OddsSnapshot, QuoteEvidence)
        .join(QuoteEvidence, QuoteEvidence.quote_id == OddsSnapshot.id)
        .filter(*conditions, QuoteEvidence.batch_id.in_(batches))
        .all()
    )
    # Do not revive an omitted outcome from an older batch.
    groups = {}
    invalid = set()
    for quote, provenance in rows:
        key = (quote.book, quote.market)
        if utc(provenance.source_updated_at) > as_of or (
            not by_capture
            and max_age > 0
            and utc(provenance.source_updated_at) < as_of - timedelta(minutes=max_age)
        ):
            invalid.add(key)
        groups.setdefault(key, {})[quote.selection] = quote
    valid = {}
    for key, quotes in groups.items():
        if key in invalid:
            continue
        spec = parse_market(key[1])
        if not spec or set(quotes) != set(spec.outcomes):
            continue
        if not all(math.isfinite(q.odds) and q.odds > 1 for q in quotes.values()):
            continue
        overround = sum(1 / q.odds for q in quotes.values())
        if not 0.98 <= overround <= 1.30:
            continue
        valid[key] = quotes
    return valid


def _shin(raw):
    """Shin (1993) probabilities from booked probabilities `raw` (sum above 1)."""
    total = sum(raw.values())
    if total <= 1:
        return {k: v / total for k, v in raw.items()}

    def shares(z):
        return {
            k: (math.sqrt(z * z + 4 * (1 - z) * v * v / total) - z) / (2 * (1 - z))
            for k, v in raw.items()
        }

    low, high = 0.0, 0.4
    for _ in range(80):
        mid = (low + high) / 2
        if sum(shares(mid).values()) > 1:
            low = mid
        else:
            high = mid
    result = shares((low + high) / 2)
    norm = sum(result.values())
    return {k: v / norm for k, v in result.items()}


def devig(quotes, method=None):
    """Margin-free probabilities. Shin applies to three-way markets; two-way use proportional."""
    method = method or settings.devig_method
    if method not in ("proportional", "shin"):
        raise ValueError(f"Unknown de-vig method: {method}")
    raw = {selection: 1 / q.odds for selection, q in quotes.items()}
    if method == "shin" and len(raw) == 3:
        return _shin(raw)
    total = sum(raw.values())
    return {selection: value / total for selection, value in raw.items()}


def no_vig(quotes):
    return devig(quotes)


def consensus_meta(batches, market):
    """How many books price this market and how far apart they are."""
    probabilities = [
        no_vig(quotes) for (_, name), quotes in batches.items() if name == market
    ]
    if not probabilities:
        return {"books": 0, "spread": 0.0}
    spread = max(
        max(p[key] for p in probabilities) - min(p[key] for p in probabilities)
        for key in probabilities[0]
    )
    return {"books": len(probabilities), "spread": float(spread)}


def market_consensus(batches, market):
    probabilities = [
        no_vig(quotes) for (_, name), quotes in batches.items() if name == market
    ]
    if not probabilities:
        return None
    pooled = {key: median(p[key] for p in probabilities) for key in probabilities[0]}
    total = sum(pooled.values())
    return {key: value / total for key, value in pooled.items()}


def screen_selection(
    match, forecast, selection, quote, batches, as_of=None, *, require_value=True
):
    at = utc(as_of or now_utc())
    if match.status != "scheduled" or utc(match.kickoff_utc) <= at:
        return "not_prematch"
    if (
        forecast.match_id != match.id
        or forecast.market != quote.market
        or quote.match_id != match.id
    ):
        return "mismatched_evidence"
    if forecast.is_demo:
        return "demo_data"
    if (
        utc(forecast.generated_at) > at
        or utc(forecast.data_cutoff) > at
        or utc(forecast.generated_at)
        < at - timedelta(minutes=settings.prediction_max_age_minutes)
    ):
        return "stale_prediction"
    basis = forecast.evidence.get("basis", "model_only")
    # A bookmaker-based pick does not rest on our model's history, so the model-side
    # checks below (data, validation, value, model withholds) do not apply to it.
    market_based = basis == "market"
    if (
        settings.selection_require_validated_model
        and basis == "model_only"
        and not forecast.evidence.get("validated", False)
    ):
        return "model_not_validated"
    if not market_based and not forecast.evidence.get("sufficient_data", False):
        return "insufficient_data"
    eligible = batches.get((quote.book, quote.market), {})
    if selection not in eligible or eligible[selection].id != quote.id:
        return "stale_or_unverified_quote"
    p = forecast.calibrated.get(selection)
    raw = forecast.raw.get(selection)
    lower = forecast.lower.get(selection)
    if any(
        value is None or not math.isfinite(value) or not 0 < value < 1
        for value in (p, raw, lower)
    ):
        return "invalid_probability"
    if lower > p:
        return "invalid_probability"
    reference = (forecast.market_probabilities or {}).get(selection) if market_based else raw
    if not reference or quote.odds > 1.25 / reference:
        return "odds_too_long"
    peers = [
        no_vig(q)[selection]
        for (_, market), q in batches.items()
        if market == quote.market
    ]
    if len(peers) >= 2 and max(peers) - min(peers) > 0.12:
        return "book_disagreement"
    # The value rule cannot pass for a bookmaker-based pick (price x margin-free
    # probability is about 1 minus the margin); the withhold screens still apply.
    if require_value and not market_based and lower * quote.odds - 1 < settings.selection_min_ev:
        return "insufficient_value"
    if forecast.evidence.get("h2h_conflict_selection") == selection:
        return "h2h_conflict"
    from app.services.count_mismatch import mismatch_under_reason
    from app.services.goals_ou_form import goals_over_reason
    from app.services.selection_preference import selection_withhold_reason

    preference_reason = selection_withhold_reason(quote.market, selection)
    if preference_reason:
        return preference_reason
    mismatch_reason = mismatch_under_reason(forecast, selection)
    if mismatch_reason:
        return mismatch_reason
    over_reason = goals_over_reason(forecast, selection)
    if over_reason:
        return over_reason
    return None
