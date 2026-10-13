from __future__ import annotations

from dataclasses import dataclass, replace
import time
from math import isfinite, log, prod
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session, joinedload

from app.models import (
    Campaign,
    CampaignLeg,
    CampaignLegEvidence,
    CampaignTemplate,
    Forecast,
    LIVE_PROVIDERS,
    Match,
)
from app.schemas import (
    CampaignDayOut,
    CampaignLegOut,
    CampaignOut,
    StakeDoubleLegOut,
    StakeDoubleOut,
)
from app.services.sportybet import booking_out
from app.services.poisson import latest_forecast
from app.services.quotes import latest_batches, screen_selection
from app.services.market_specs import market_label
from app.services.selection_preference import preference_tier
from app.services.settlement import settle_campaigns
from app.services.evidence import now_utc
from app.config import settings

TEMPLATE_ID = "rollover-2-7"
MAX_LIVE_CAMPAIGNS = 10
TARGET_ODDS = 2.0
BAND_MIN = 2.00
BAND_MAX = 2.20
FALLBACK_MIN = 1.70
FALLBACK_MAX = 2.40
PREFERRED_BOOKS = ("Bet365", "1xBet")
MIN_ODDS = 1.05
MAX_ODDS = 4.0
MIN_P = 0.70
MAX_LEGS = 5
ODDS_BUCKET_WIDTH = 0.02
BEAM_PER_BUCKET = 3


@dataclass(frozen=True)
class SlipPick:
    match: Match
    market: str
    selection: str
    book: str
    odds: float
    model_p: float
    lower_p: float | None = None
    forecast_id: int | None = None
    quote_id: int | None = None
    validated: bool = True

    @property
    def ev(self) -> float:
        return self.model_p * self.odds - 1

    @property
    def family(self) -> str:
        if self.market == "1x2":
            return "1x2"
        if self.market == "btts":
            return "btts"
        if self.market.startswith("goals"):
            return "goals"
        if self.market.startswith("corners"):
            return "corners"
        return self.market.split("_", 1)[0]


FAMILIES = ("1x2", "btts", "goals", "corners", "shots")
# Corners and shots have too little stored history to validate; they only enter a slip
# when the user explicitly includes unvalidated markets.
THIN_FAMILIES = ("corners", "shots")
MIN_TARGET = 1.2
MAX_TARGET = 50.0
MAX_DAYS = 30


@dataclass(frozen=True)
class BuildRules:
    """What a user allows a campaign to be built from. Empty tuples mean no restriction."""

    markets: tuple[str, ...] = ()
    competitions: tuple[str, ...] = ()
    pinned_matches: tuple[str, ...] = ()
    include_unvalidated: bool = False

    def to_json(self) -> dict:
        return {
            "markets": list(self.markets),
            "competitions": list(self.competitions),
            "pinned": list(self.pinned_matches),
            "includeUnvalidated": self.include_unvalidated,
        }

    @staticmethod
    def from_json(value) -> "BuildRules":
        value = value or {}
        return BuildRules(
            markets=tuple(value.get("markets") or ()),
            competitions=tuple(value.get("competitions") or ()),
            pinned_matches=tuple(value.get("pinned") or ()),
            include_unvalidated=bool(value.get("includeUnvalidated", False)),
        )

    def allows_family(self, family: str) -> bool:
        if self.markets:
            return family in self.markets
        # No explicit choice: keep the long-standing default of validated markets only.
        return True

    def allows_match(self, match: Match) -> bool:
        if self.pinned_matches and match.id not in self.pinned_matches:
            return False
        return not self.competitions or match.competition_id in self.competitions


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except Exception:
        return ZoneInfo("UTC")


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def local_day_key(value: datetime, time_zone: str) -> str:
    return _aware(value).astimezone(_zone(time_zone)).date().isoformat()


def today_key(time_zone: str) -> str:
    return datetime.now(timezone.utc).astimezone(_zone(time_zone)).date().isoformat()


def ensure_template(db: Session) -> CampaignTemplate:
    row = db.get(CampaignTemplate, TEMPLATE_ID)
    if row:
        row.name = "Daily selections · 2.00"
        row.odds_min = BAND_MIN
        row.odds_max = BAND_MAX
        row.markets = ["1x2", "btts", "goals_ou_2.5", "corners_ou_9.5"]
        db.commit()
        db.refresh(row)
        return row
    row = CampaignTemplate(
        id=TEMPLATE_ID,
        name="Daily selections · 2.00",
        days=7,
        odds_min=BAND_MIN,
        odds_max=BAND_MAX,
        markets=["1x2", "btts", "goals_ou_2.5", "corners_ou_9.5"],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _pick_name(match: Match, market: str, selection: str) -> str:
    return market_label(market, selection)


def _selection_label(match: Match, market: str, selection: str) -> str:
    home = match.home_team.name if match.home_team else "Home"
    away = match.away_team.name if match.away_team else "Away"
    return f"{home} vs {away} · {_pick_name(match, market, selection)}"


_pool_cache: dict[str, tuple[float, list[SlipPick], dict]] = {}


def clear_candidate_cache() -> None:
    _pool_cache.clear()


def warm_candidate_cache(db: Session, hours: int = 72) -> int:
    """Fill the preview pool for upcoming matches so the first preview is quick."""
    if settings.candidate_cache_seconds <= 0:
        return 0
    now = datetime.now(timezone.utc)
    matches = (
        db.query(Match)
        .options(joinedload(Match.home_team), joinedload(Match.away_team))
        .filter(
            Match.provider.in_(LIVE_PROVIDERS),
            Match.status == "scheduled",
            Match.kickoff_utc > now,
            Match.kickoff_utc <= now + timedelta(hours=hours),
        )
        .all()
    )
    for match in matches:
        _match_ranked_picks(db, match, rules=BuildRules(include_unvalidated=True), cached=True)
    return len(matches)


def _pool_for(db: Session, match: Match) -> tuple[list[SlipPick], dict]:
    """The rule-independent pool and its per-gate counts, from cache when fresh."""
    now = time.monotonic()
    entry = _pool_cache.get(match.id)
    if entry is None or now - entry[0] > settings.candidate_cache_seconds:
        counts: dict = {}
        pool = _match_ranked_picks(
            db, match, rules=BuildRules(include_unvalidated=True), counts=counts
        )
        entry = (now, pool, counts)
        _pool_cache[match.id] = entry
    return entry[1], entry[2]


def _cached_ranked_picks(
    db: Session, match: Match, limit: int | None, rules: BuildRules
) -> list[SlipPick]:
    """Same picks as the live path, from a short-lived per-match pool.

    The pool holds every pick that passes the rule-independent gates (odds range, value,
    70% floor); the user's market, league and validation choices are applied afterwards,
    exactly as the live path applies them inline.
    """
    pool, _ = _pool_for(db, match)
    kept = [
        replace(pick, match=match)
        for pick in pool
        if rules.allows_family(pick.family)
        and (pick.validated or rules.include_unvalidated or not settings.campaign_require_validated)
        and not (pick.family in THIN_FAMILIES and not rules.include_unvalidated)
    ]
    if limit is None:
        return kept
    out: list[SlipPick] = []
    for book in sorted({p.book for p in kept}):
        out.extend([p for p in kept if p.book == book][:limit])
    return out


def _match_ranked_picks(
    db: Session,
    match: Match,
    limit: int | None = None,
    rules: BuildRules | None = None,
    cached: bool = False,
    counts: dict | None = None,
) -> list[SlipPick]:
    rules = rules or BuildRules()
    if cached and settings.candidate_cache_seconds > 0:
        return _cached_ranked_picks(db, match, limit, rules)

    def tally(family: str, key: str, n: int = 1) -> None:
        if counts is not None:
            counts[(family, key)] = counts.get((family, key), 0) + n

    at = now_utc()
    # A campaign leg needs a recent price; displayed odds may stay non-expiring.
    batches = latest_batches(
        db, match.id, at, max_age_minutes=settings.campaign_odds_max_age_minutes,
        by_capture=True
    )
    picks = []
    for (book, market), quotes in batches.items():
        forecast = latest_forecast(db, match.id, market, at)
        probe = SlipPick(match, market, "", book, 0.0, 0.0)
        tally(probe.family, "priced", len(quotes))
        if not forecast:
            tally(probe.family, "no_forecast", len(quotes))
            continue
        if not rules.allows_family(probe.family):
            continue
        validated = bool(forecast.evidence.get("validated", False))
        if (
            settings.campaign_require_validated
            and not validated
            and not rules.include_unvalidated
        ):
            continue
        if probe.family in THIN_FAMILIES and not rules.include_unvalidated:
            continue
        for selection, quote in quotes.items():
            if not MIN_ODDS <= quote.odds <= MAX_ODDS:
                tally(probe.family, "odds_range")
                continue
            # Value as well as likelihood: the calibrated lower bound times the price
            # must clear 1 + selection_min_ev.
            reason = screen_selection(
                match, forecast, selection, quote, batches, at, require_value=True
            )
            if reason:
                tally(probe.family, "screen:" + reason)
                continue
            if forecast.calibrated[selection] < MIN_P:
                tally(probe.family, "min_p")
                continue
            tally(probe.family, "passed")
            picks.append(
                SlipPick(
                    match=match,
                    market=market,
                    selection=selection,
                    book=book,
                    odds=quote.odds,
                    model_p=forecast.calibrated[selection],
                    lower_p=forecast.lower[selection],
                    forecast_id=forecast.id,
                    quote_id=quote.id,
                    validated=validated,
                )
            )
    # Retain alternatives for EACH bookmaker, never construct a mixed-book slip.
    retained = []
    for book in sorted({p.book for p in picks}):
        retained.extend(
            sorted(
                [p for p in picks if p.book == book],
                key=_likelihood_key,
                reverse=True,
            )[:limit]
        )
    return retained


def _product(picks: tuple[SlipPick, ...] | list[SlipPick]) -> float:
    total = 1.0
    for pick in picks:
        total *= pick.odds
    return total


def leg_correlation_discount() -> tuple[float, str]:
    """Factor per extra leg for shared model error across same-day legs.

    Estimated by the layer backtest as the lower 95% bound of observed same-day joint
    hits over the product of predicted probabilities, capped at 1. Without enough
    pairs the configured default applies, and is labelled a judgement.
    """
    from app.modeling.pipeline import load_config

    estimate = (load_config().get("correlation") or {}).get("lower_95")
    if estimate is not None and isfinite(estimate) and estimate > 0:
        return min(1.0, float(estimate)), "estimated"
    return settings.campaign_leg_correlation_discount, "judgement"


def joint_probability(probabilities) -> float | None:
    probabilities = list(probabilities)
    if not probabilities:
        return None
    factor, _ = leg_correlation_discount()
    return prod(probabilities) * factor ** (len(probabilities) - 1)


def _joint_p(picks: tuple[SlipPick, ...] | list[SlipPick]) -> float:
    return joint_probability(pick.model_p for pick in picks) or 1.0


def _lower_joint(picks):
    return (
        joint_probability(
            pick.lower_p if pick.lower_p is not None else pick.model_p for pick in picks
        )
        or 1.0
    )


def _likelihood_key(pick: SlipPick) -> tuple:
    """Most likely first. Market preference and a shorter price only break ties."""
    return (
        float(pick.model_p),
        preference_tier(pick.market, pick.selection),
        -float(pick.odds),
    )


def _eligible_pick(pick):
    return (
        isfinite(pick.model_p)
        and MIN_P <= pick.model_p <= 1
        and isfinite(pick.odds)
        and MIN_ODDS <= pick.odds <= MAX_ODDS
    )


def leg_limit(target: float) -> int:
    """Shorter targets use fewer matches. 1.50 stops at four, 2.00 at three, 3.00 at four."""
    odds = round(float(target), 2)
    if abs(odds - 1.5) < 0.001:
        return 4
    if abs(odds - 2) < 0.001:
        return 3
    if abs(odds - 3) < 0.001:
        return 4
    return MAX_LEGS


def _valid_combo(combo, target):
    return (
        2 <= len(combo) <= leg_limit(target)
        and len({p.match.id for p in combo}) == len(combo)
        and len({p.book for p in combo}) == 1
        and target - 1e-9 <= _product(combo) <= target * 1.10 + 1e-9
        and all(_eligible_pick(p) for p in combo)
    )


def _partial_rank(state) -> tuple:
    combo, _price, min_p, sum_p = state
    mean = sum_p / len(combo) if combo else 0.0
    return (min_p, mean)


def _prune_partials(states: list[tuple]) -> list[tuple]:
    """Keep the likeliest partial slips at each length and price."""
    buckets: dict[tuple[int, int], list[tuple]] = {}
    for state in states:
        combo, price, _min_p, _sum_p = state
        if not combo:
            key = (0, 0)
        else:
            key = (len(combo), int(log(price) / ODDS_BUCKET_WIDTH))
        buckets.setdefault(key, []).append(state)
    kept: list[tuple] = []
    for bucket in buckets.values():
        bucket.sort(key=_partial_rank, reverse=True)
        kept.extend(bucket[:BEAM_PER_BUCKET])
    return kept


def _stack_most_likely(
    match_options: list[list[SlipPick]], target: float, book: str
) -> list[SlipPick] | None:
    """Stack the most likely lines until the target, inside the target's match cap.

    A 1.50 slip stops at four matches, a 2.00 slip at three, and a 3.00 slip at
    four. Other targets stop at five. A longer line is used when the short
    prices cannot reach the band inside that cap.
    """
    cap = target * 1.10
    limit = leg_limit(target)
    ordered = sorted(
        match_options,
        key=lambda options: _likelihood_key(options[0]),
        reverse=True,
    )
    # combo, price, min probability, sum of probabilities
    partials: list[tuple] = [((), 1.0, 1.0, 0.0)]
    chosen: tuple[SlipPick, ...] | None = None
    best_rank: tuple | None = None

    def consider(combo: tuple[SlipPick, ...]) -> None:
        nonlocal chosen, best_rank
        if not _valid_combo(combo, target):
            return
        rank = _stack_rank(list(combo), target, book)
        if best_rank is None or rank > best_rank:
            chosen, best_rank = combo, rank

    for options in ordered:
        extended = list(partials)
        for combo, price, min_p, sum_p in partials:
            if len(combo) >= limit:
                continue
            for pick in options:
                total = price * pick.odds
                if total > cap + 1e-9:
                    continue
                candidate = combo + (pick,)
                if len(candidate) >= 2 and total + 1e-9 >= target:
                    consider(candidate)
                    continue
                room = limit - len(candidate)
                if room <= 0 or total * (MAX_ODDS ** room) + 1e-9 < target:
                    continue
                extended.append(
                    (
                        candidate,
                        total,
                        pick.model_p if not combo else min(min_p, pick.model_p),
                        sum_p + pick.model_p,
                    )
                )
        partials = _prune_partials(extended)
    return list(chosen) if chosen else None


def _stack_rank(combo: list[SlipPick], target: float, book: str) -> tuple:
    probabilities = [pick.model_p for pick in combo]
    preferred = (
        PREFERRED_BOOKS.index(book) if book in PREFERRED_BOOKS else len(PREFERRED_BOOKS)
    )
    return (
        min(probabilities),
        sum(probabilities) / len(probabilities),
        -abs(_product(combo) - target),
        -preferred,
    )


def _best_from_alts(groups, target):
    # Most likely line first, stacked until the target, inside the match cap.
    # A longer line on the same match is only used when five short prices
    # cannot reach the band.
    if not isfinite(target) or target <= 1:
        return None
    by_book_match: dict[str, dict[str, list[SlipPick]]] = {}
    for group in groups:
        for pick in group:
            if not _eligible_pick(pick):
                continue
            by_book_match.setdefault(pick.book, {}).setdefault(pick.match.id, []).append(pick)
    chosen, best = None, None
    for book in sorted(by_book_match):
        options = [
            sorted(picks, key=_likelihood_key, reverse=True)
            for picks in by_book_match[book].values()
        ]
        stacked = _stack_most_likely(options, target, book)
        if not stacked:
            continue
        rank = _stack_rank(stacked, target, book)
        if best is None or rank > best:
            chosen, best = stacked, rank
    return chosen


def _best_from_pool(pool, target):
    groups = {}
    for pick in pool:
        groups.setdefault(pick.match.id, []).append(pick)
    return _best_from_alts(list(groups.values()), target)


def _choose_slip(groups, target):
    chosen = _best_from_alts(groups, target)
    return sorted(chosen, key=lambda p: _aware(p.match.kickoff_utc)) if chosen else []


def _matches_on_date(db: Session, time_zone: str, day: str) -> list[Match]:
    now = datetime.now(timezone.utc)
    rows = (
        db.query(Match)
        .options(
            joinedload(Match.home_team),
            joinedload(Match.away_team),
            joinedload(Match.prediction),
        )
        .filter(Match.provider.in_(LIVE_PROVIDERS))
        .filter(Match.status.in_(["scheduled", "live", "finished", "postponed"]))
        .filter(Match.kickoff_utc >= now - timedelta(days=2))
        .filter(Match.kickoff_utc <= now + timedelta(days=14))
        .all()
    )
    return [
        match for match in rows if local_day_key(match.kickoff_utc, time_zone) == day
    ]


def _today_matches(db: Session, time_zone: str) -> list[Match]:
    return _matches_on_date(db, time_zone, today_key(time_zone))


def _scheduled_on_date(db: Session, time_zone: str, day: str) -> list[Match]:
    now = datetime.now(timezone.utc)
    return [
        match
        for match in _matches_on_date(db, time_zone, day)
        if match.status == "scheduled" and _aware(match.kickoff_utc) >= now
    ]


def _today_scheduled(db: Session, time_zone: str) -> list[Match]:
    return _scheduled_on_date(db, time_zone, today_key(time_zone))


def _shift_day(day: str, days: int) -> str:
    return (datetime.fromisoformat(day).date() + timedelta(days=days)).isoformat()


def _tomorrow_key(time_zone: str) -> str:
    return _shift_day(today_key(time_zone), 1)


def day_status(db: Session, time_zone: str) -> str:
    if _today_scheduled(db, time_zone):
        return "open"
    today = _today_matches(db, time_zone)
    if any(match.status in {"live", "finished"} for match in today):
        return "complete"
    return "pending"


def first_open_day(db: Session, time_zone: str) -> str:
    if _today_scheduled(db, time_zone):
        return today_key(time_zone)
    return _tomorrow_key(time_zone)


def first_fillable_day(
    db: Session,
    time_zone: str,
    target: float,
    rules: BuildRules | None = None,
    cached: bool = False,
) -> str:
    """Anchor day 1 on the first unlocked date that can actually publish a slip."""
    start = first_open_day(db, time_zone)
    for offset in range(0, 3):
        day = _shift_day(start, offset)
        if not _day_unlocked(db, time_zone, day):
            break
        if _pick_legs(db, time_zone, day, target, rules, cached):
            return day
    return start


def _day_unlocked(db: Session, time_zone: str, day: str) -> bool:
    """Today and tomorrow stay open so the next slip can be built from live prices."""
    return day <= _tomorrow_key(time_zone)


def _pick_legs(
    db: Session,
    time_zone: str,
    day: str,
    target: float,
    rules: BuildRules | None = None,
    cached: bool = False,
) -> list[SlipPick]:
    rules = rules or BuildRules()
    groups: list[list[SlipPick]] = []
    for match in _scheduled_on_date(db, time_zone, day):
        if not rules.allows_match(match):
            continue
        ranked = _match_ranked_picks(db, match, rules=rules, cached=cached)
        if ranked:
            groups.append(ranked)
    return _choose_slip(groups, target)


def _write_day_legs(
    db: Session, campaign_id: str, day_index: int, picked: list[SlipPick]
) -> None:
    if (
        db.query(CampaignLeg)
        .filter_by(campaign_id=campaign_id, day_index=day_index)
        .first()
    ):
        return
    at = now_utc()
    for pick in picked:
        if not pick.forecast_id or not pick.quote_id:
            raise ValueError(
                "Published selections require immutable forecast and quote evidence"
            )
        leg = CampaignLeg(
            campaign_id=campaign_id,
            day_index=day_index,
            match_id=pick.match.id,
            label=_selection_label(pick.match, pick.market, pick.selection),
            market=pick.market,
            probability=pick.model_p,
            fair_odds=pick.odds,
            status="pending",
        )
        db.add(leg)
        db.flush()
        db.add(
            CampaignLegEvidence(
                leg_id=leg.id,
                forecast_id=pick.forecast_id,
                quote_id=pick.quote_id,
                selection=pick.selection,
                book=pick.book,
                published_at=at,
                kickoff_utc=pick.match.kickoff_utc,
                policy_version="min70-value-validated-v4",
                probability_lower=pick.lower_p,
            )
        )
    db.flush()


def _clear_campaign(db: Session, campaign: Campaign) -> None:
    # Archive preserves published evidence and settled history.
    campaign.status = "archived"
    db.commit()


def _load_campaign(db: Session, campaign_id: str) -> Campaign:
    return (
        db.query(Campaign)
        .options(
            joinedload(Campaign.template),
            joinedload(Campaign.legs).joinedload(CampaignLeg.match),
        )
        .filter(Campaign.id == campaign_id)
        .one()
    )


def _campaign_length(campaign: Campaign) -> int:
    if campaign.day_count:
        return campaign.day_count
    if campaign.template:
        return campaign.template.days
    return 1


def list_active_campaigns(db: Session) -> list[Campaign]:
    return (
        db.query(Campaign)
        .options(
            joinedload(Campaign.template),
            joinedload(Campaign.legs).joinedload(CampaignLeg.match),
        )
        .filter(Campaign.status.in_(["live", "open"]))
        .order_by(Campaign.created_at.desc())
        .all()
    )


def get_active_campaign(db: Session) -> Campaign | None:
    """Newest live campaign — used for Home’s single combination slot."""
    rows = list_active_campaigns(db)
    return rows[0] if rows else None


def ensure_user_template(db: Session, days: int, target: float) -> CampaignTemplate:
    # One template row per campaign so concurrent runs keep their own length/target.
    name = f"{days}-day campaign · {target:.2f}"
    band_min, band_max = target, target * 1.10
    row = CampaignTemplate(
        id=f"user-campaign-{uuid4().hex[:10]}",
        name=name,
        days=days,
        odds_min=band_min,
        odds_max=band_max,
        markets=["1x2", "btts", "goals_ou_2.5", "corners_ou_9.5"],
    )
    db.add(row)
    db.flush()
    return row


def advance_campaign(db: Session, campaign: Campaign, time_zone: str) -> Campaign:
    # Serialize publication for this campaign across API workers.
    db.query(Campaign).filter_by(id=campaign.id).with_for_update().one()
    settle_campaigns(db)
    db.expire(campaign, ["legs"])
    if any(db.get(CampaignLegEvidence, leg.id) is None for leg in campaign.legs):
        campaign.status = "unverified"
        db.commit()
        return _load_campaign(db, campaign.id)
    if campaign.status not in ("live", "open"):
        db.commit()
        return _load_campaign(db, campaign.id)
    zone = campaign.time_zone or time_zone
    campaign.time_zone = zone
    target = campaign.target_odds or TARGET_ODDS
    rules = BuildRules.from_json(campaign.rules)
    # Fresh campaigns (no published legs yet) start on the first day that can fill.
    if not campaign.legs:
        campaign.start_date = first_fillable_day(db, zone, target, rules)
    start = campaign.start_date or first_open_day(db, zone)
    campaign.start_date = start
    # Heal campaigns that skipped an empty day 1 and published day 2+ first.
    published = {leg.day_index for leg in campaign.legs}
    if published and 1 not in published:
        shift = min(published) - 1
        if shift > 0:
            for leg in campaign.legs:
                leg.day_index -= shift
            start = _shift_day(start, shift)
            campaign.start_date = start
            db.flush()
            db.expire(campaign, ["legs"])
    if any(leg.status == "lost" for leg in campaign.legs):
        campaign.status = "lost"
        db.commit()
        return _load_campaign(db, campaign.id)
    length = _campaign_length(campaign)
    today = today_key(zone)
    for day_index in range(1, length + 1):
        day = _shift_day(start, day_index - 1)
        if not _day_unlocked(db, zone, day):
            break
        existing = [leg for leg in campaign.legs if leg.day_index == day_index]
        if existing:
            continue
        picked = _pick_legs(db, zone, day, target, rules)
        if picked:
            _write_day_legs(db, campaign.id, day_index, picked)
            db.expire(campaign, ["legs"])
        elif day >= today:
            # Do not publish day 2+ while an earlier open day is still empty.
            break
    end = _shift_day(start, length - 1)
    if today_key(zone) >= end and not _scheduled_on_date(db, zone, end):
        legs = db.query(CampaignLeg).filter_by(campaign_id=campaign.id).all()
        if legs and all(l.status in ("won", "void") for l in legs):
            campaign.status = "complete"
        elif not legs:
            campaign.status = "complete"
    db.commit()
    return _load_campaign(db, campaign.id)


def create_campaign(
    db: Session,
    target_odds: float,
    days: int,
    time_zone: str,
    rules: BuildRules | None = None,
) -> Campaign:
    rules = rules or BuildRules()
    target = round(max(MIN_TARGET, min(target_odds, MAX_TARGET)), 2)
    length = max(1, min(int(days), MAX_DAYS))
    if len(list_active_campaigns(db)) >= MAX_LIVE_CAMPAIGNS:
        raise ValueError(f"at most {MAX_LIVE_CAMPAIGNS} live campaigns at once")
    template = ensure_user_template(db, length, target)
    start = first_fillable_day(db, time_zone, target, rules)
    campaign = Campaign(
        id=f"campaign-{uuid4().hex[:12]}",
        template_id=template.id,
        status="live",
        created_at=datetime.now(timezone.utc),
        start_date=start,
        time_zone=time_zone,
        target_odds=target,
        day_count=length,
        rules=rules.to_json(),
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    campaign = advance_campaign(db, campaign, time_zone)
    from app.services.sportybet import book_campaign_slips_isolated

    book_campaign_slips_isolated(campaign.id)
    return _load_campaign(db, campaign.id)


def _leg_preview(pick: SlipPick) -> dict:
    lower = pick.lower_p
    return {
        "matchId": pick.match.id,
        "label": _selection_label(pick.match, pick.market, pick.selection),
        "market": pick.market,
        "family": pick.family,
        "selection": pick.selection,
        "book": pick.book,
        "odds": pick.odds,
        "probability": pick.model_p,
        "probabilityLower": lower,
        "validated": pick.validated,
        # Every published leg already passed the value screen; kept explicit for the UI.
        "valuePasses": lower is None or lower * pick.odds >= 1 + settings.selection_min_ev,
    }


def _unreachable_message(
    db: Session, time_zone: str, day: str, target: float, rules: BuildRules
) -> str:
    """Say why no slip exists for these choices; never relax the rules to find one."""
    matches = [m for m in _scheduled_on_date(db, time_zone, day) if rules.allows_match(m)]
    if not matches:
        if rules.pinned_matches:
            return "None of your pinned matches are scheduled on this day."
        if rules.competitions:
            return "None of your chosen leagues have scheduled matches on this day."
        return "No scheduled matches on this day."
    ranked = [_match_ranked_picks(db, m, rules=rules, cached=True) for m in matches]
    ranked = [r for r in ranked if r]
    if not ranked:
        at = now_utc()
        hours = settings.campaign_odds_max_age_minutes // 60
        priced = [
            m
            for m in matches
            if latest_batches(db, m.id, at, max_age_minutes=settings.campaign_odds_max_age_minutes,
        by_capture=True)
        ]
        if not priced:
            return (
                f"None of the {len(matches)} matches on this day has a bookmaker price newer "
                f"than {hours} hours. Prices refresh when the app updates; try again later."
            )
        if not rules.include_unvalidated:
            early = sum(
                len(_match_ranked_picks(db, m, rules=replace(rules, include_unvalidated=True), cached=True))
                for m in priced
            )
            if early:
                return (
                    f"{early} picks pass the 70% chance and good-value tests, but they are all "
                    "early estimates (not enough past results to trust yet). Turn on "
                    '"Include early estimates" to use them, or wait until more markets have '
                    "been tested on past results."
                )
        thin = [f for f in rules.markets if f in THIN_FAMILIES]
        hint = (
            ' Corners and shots are early estimates; turn on "Include early estimates" to use them.'
            if thin and not rules.include_unvalidated
            else ""
        )
        tested = (
            " Only markets tested on past results are used unless you include early estimates."
            if not rules.include_unvalidated
            else ""
        )
        return (
            f"{len(priced)} matches have fresh prices, but none of your choices clear the bar "
            "(a model chance of at least 70% and good value at the price)." + tested + hint
        )
    best = 0.0
    for book in {p.book for group in ranked for p in group}:
        tops = sorted(
            (
                max(p.odds for p in group if p.book == book)
                for group in ranked
                if any(p.book == book for p in group)
            ),
            reverse=True,
        )[: leg_limit(target)]
        if len(tops) >= 2:
            best = max(best, prod(tops))
    if best and best < target:
        return (
            f"From your choices the highest combined odds reachable is about {best:.2f}, "
            f"below your target of {target:.2f}. Add markets or leagues, or lower the target."
        )
    return (
        f"No combination of distinct matches from your choices lands between {target:.2f} "
        f"and {target * 1.10:.2f}. Try a nearby target or allow more markets."
    )


FUNNEL_LABELS = (
    ("no_forecast", "have no forecast yet"),
    ("odds_range", "have odds outside 1.05 to 4.00"),
    ("screen:insufficient_data", "don't have enough past data for that market"),
    ("screen:insufficient_value", "aren't good value at the price"),
    ("min_p", "have a model chance below 70%"),
)


def _funnel(db: Session, time_zone: str, day: str, rules: BuildRules) -> dict:
    """Plain-words account of which rule removed how many priced picks for one day."""
    matches = [m for m in _scheduled_on_date(db, time_zone, day) if rules.allows_match(m)]
    totals: dict[str, int] = {}
    fresh = 0
    passing: list[SlipPick] = []
    for match in matches:
        pool, counts = _pool_for(db, match)
        seen = False
        for (family, key), n in counts.items():
            if not rules.allows_family(family):
                continue
            if family in THIN_FAMILIES and not rules.include_unvalidated:
                key = "early_family" if key != "priced" else key
            totals[key] = totals.get(key, 0) + n
            seen = seen or key == "priced"
        fresh += 1 if seen else 0
        passing.extend(p for p in pool if rules.allows_family(p.family))
    other = sum(n for k, n in totals.items() if k.startswith("screen:") and k not in dict(FUNNEL_LABELS))
    removed = [
        {"rule": key, "label": label, "count": totals.get(key, 0)}
        for key, label in FUNNEL_LABELS
        if totals.get(key, 0)
    ]
    if other:
        removed.append({"rule": "other_checks", "label": "fail other safety checks", "count": other})
    early_left_out = 0 if rules.include_unvalidated else sum(1 for p in passing if not p.validated)
    if early_left_out:
        removed.append(
            {
                "rule": "early_estimates",
                "label": "pass every number test but are early estimates (left out)",
                "count": early_left_out,
            }
        )
    usable = [p for p in passing if p.validated or rules.include_unvalidated]
    return {
        "day": day,
        "matches": len(matches),
        "matchesWithFreshPrice": fresh,
        "pricesChecked": totals.get("priced", 0),
        "removed": removed,
        "passing": len(usable),
        "passingMatches": len({p.match.id for p in usable}),
        "earlyEstimatesAvailable": early_left_out,
    }


def preview_campaign(
    db: Session,
    target_odds: float,
    days: int,
    time_zone: str,
    rules: BuildRules | None = None,
) -> dict:
    """What a campaign with these choices would publish now. Nothing is stored."""
    rules = rules or BuildRules()
    target = round(max(MIN_TARGET, min(target_odds, MAX_TARGET)), 2)
    length = max(1, min(int(days), MAX_DAYS))
    start = first_fillable_day(db, time_zone, target, rules, cached=True)
    out_days = []
    message = None
    for offset in range(min(length, 7)):
        day = _shift_day(start, offset)
        if not _day_unlocked(db, time_zone, day):
            break
        picked = _pick_legs(db, time_zone, day, target, rules, cached=True)
        if picked:
            out_days.append(
                {
                    "day": day,
                    "legs": [_leg_preview(p) for p in picked],
                    "combinedOdds": round(_product(picked), 3),
                    "jointProbability": _joint_p(picked),
                    "book": picked[0].book,
                }
            )
        elif offset == 0:
            message = _unreachable_message(db, time_zone, day, target, rules)
    from app.services.odds_refresher import odds_health

    health = odds_health(db)
    funnel = _funnel(db, time_zone, start, rules)
    with_early = None
    if not out_days and not rules.include_unvalidated and funnel["earlyEstimatesAvailable"]:
        relaxed = replace(rules, include_unvalidated=True)
        early_day = first_fillable_day(db, time_zone, target, relaxed, cached=True)
        early_picked = _pick_legs(db, time_zone, early_day, target, relaxed, cached=True)
        with_early = {
            "feasible": bool(early_picked),
            "slip": None
            if not early_picked
            else {
                "day": early_day,
                "legs": [_leg_preview(p) for p in early_picked],
                "combinedOdds": round(_product(early_picked), 3),
                "jointProbability": _joint_p(early_picked),
                "book": early_picked[0].book,
            },
        }
    return {
        "funnel": funnel,
        "withEarlyEstimates": with_early,
        "feasible": bool(out_days),
        "slips": out_days,
        "pricesNewestAt": health["newestPriceAt"],
        "pricesNewestAgeMinutes": health["newestPriceAgeMinutes"],
        "pricesStale": health["status"] == "stale",
        "message": message if not out_days else None,
        "targetOdds": target,
        "days": length,
        "daysPreviewed": len(out_days),
        "unvalidatedIncluded": any(not leg["validated"] for d in out_days for leg in d["legs"]),
        "note": (
            "Later days open as their dates approach, from the prices then. "
            "Combined odds are the product of legs from distinct matches; "
            "the joint probability is discounted for shared model error."
        ),
        "rules": rules.to_json(),
        "correlationDiscountBasis": leg_correlation_discount()[1],
    }


def stop_campaign(db: Session, campaign_id: str) -> Campaign | None:
    campaign = db.get(Campaign, campaign_id)
    if not campaign:
        return None
    campaign.status = "stopped"
    db.commit()
    return _load_campaign(db, campaign.id)


def restore_campaign(db: Session, campaign_id: str, time_zone: str) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if not campaign or campaign.status == "archived":
        raise LookupError("campaign not found")
    if campaign.status in ("live", "open"):
        campaign = advance_campaign(db, _load_campaign(db, campaign.id), time_zone)
        from app.services.sportybet import book_campaign_slips_isolated

        book_campaign_slips_isolated(campaign.id)
        return _load_campaign(db, campaign.id)
    if campaign.status != "stopped":
        raise ValueError("only stopped campaigns can be restored")
    if len(list_active_campaigns(db)) >= MAX_LIVE_CAMPAIGNS:
        raise ValueError(f"at most {MAX_LIVE_CAMPAIGNS} live campaigns at once")
    campaign.status = "live"
    if not campaign.time_zone:
        campaign.time_zone = time_zone
    db.commit()
    campaign = advance_campaign(db, _load_campaign(db, campaign.id), time_zone)
    from app.services.sportybet import book_campaign_slips_isolated

    book_campaign_slips_isolated(campaign.id)
    return _load_campaign(db, campaign.id)


def delete_campaign(db: Session, campaign_id: str) -> bool:
    campaign = db.get(Campaign, campaign_id)
    if not campaign:
        return False
    if campaign.status in ("live", "open"):
        raise ValueError("stop the campaign before removing it")
    _clear_campaign(db, campaign)
    return True


def fill_campaign(
    db: Session, time_zone: str = "UTC", replace: bool = False
) -> Campaign | None:
    active = list_active_campaigns(db)
    if not active:
        return None
    advanced = None
    for campaign in active:
        advanced = advance_campaign(db, campaign, time_zone)
    db.commit()
    return advanced


def list_campaigns(
    db: Session, time_zone: str = "UTC", refresh: bool = True
) -> list[Campaign]:
    # Listing must stay a database read. Provider ingest and day-picking run on
    # the warmup worker; doing them here makes /v1/campaigns miss the client timeout.
    from app.services.evidence import observe_existing_results

    if refresh:
        from app.services.ingest import refresh_live_snapshot

        refresh_live_snapshot(db)
        observe_existing_results(db)
        settle_campaigns(db)
        db.commit()
        for campaign in list_active_campaigns(db):
            advance_campaign(db, campaign, time_zone)
    else:
        # The archive is large. A catalog read settles open legs only; the
        # background refresh records observations for newly finished matches.
        settle_campaigns(db)
        db.commit()
    return (
        db.query(Campaign)
        .options(
            joinedload(Campaign.template),
            joinedload(Campaign.legs).joinedload(CampaignLeg.match),
        )
        .filter(Campaign.status != "archived")
        .order_by(Campaign.created_at.desc())
        .all()
    )


def current_day_index(campaign: Campaign, time_zone: str, db: Session) -> int:
    zone = campaign.time_zone or time_zone
    # Keep focus on unresolved/lost published selections, even after calendar rollover.
    pending = [l.day_index for l in campaign.legs if l.status not in ("won", "void")]
    if pending:
        return min(pending)
    start = campaign.start_date or first_open_day(db, zone)
    delta = (
        datetime.fromisoformat(today_key(zone)).date()
        - datetime.fromisoformat(start).date()
    ).days
    return max(1, min(delta + 1, _campaign_length(campaign)))


def legs_for_day(campaign: Campaign, day_index: int) -> list[CampaignLeg]:
    return [leg for leg in campaign.legs if leg.day_index == day_index]


def product_odds(legs: list[CampaignLeg]) -> float | None:
    if not legs:
        return None
    total = 1.0
    for leg in legs:
        total *= leg.fair_odds
    return round(total, 3)


def combined_odds(campaign: Campaign, day_index: int | None = None) -> float:
    legs = (
        legs_for_day(campaign, day_index)
        if day_index is not None
        else list(campaign.legs)
    )
    return product_odds(legs) or 0


def campaign_book(db: Session, campaign: Campaign, day_index: int | None = None) -> str:
    legs = (
        legs_for_day(campaign, day_index)
        if day_index is not None
        else list(campaign.legs)
    )
    evidence = [db.get(CampaignLegEvidence, leg.id) for leg in legs]
    if not evidence or any(item is None for item in evidence):
        return "Unavailable"
    books = {item.book for item in evidence}
    return next(iter(books)) if len(books) == 1 else "Unavailable"


def _iso_kickoff(value: datetime | None) -> str | None:
    if value is None:
        return None
    return _aware(value).isoformat().replace("+00:00", "Z")


def _leg_out(leg: CampaignLeg, db: Session) -> CampaignLegOut:
    evidence = db.get(CampaignLegEvidence, leg.id)
    forecast = db.get(Forecast, evidence.forecast_id) if evidence else None
    return CampaignLegOut(
        validated=bool(forecast and forecast.evidence.get("validated", False)),
        selection=evidence.selection if evidence else None,
        book=evidence.book if evidence else None,
        forecastId=evidence.forecast_id if evidence else None,
        quoteId=evidence.quote_id if evidence else None,
        publishedAt=_iso_kickoff(evidence.published_at) if evidence else None,
        probabilityLower=evidence.probability_lower if evidence else None,
        quotedOdds=leg.fair_odds,
        dayIndex=leg.day_index,
        matchId=leg.match_id,
        label=leg.label,
        market=leg.market,
        probability=leg.probability,
        fairOdds=leg.fair_odds,
        status=leg.status,
        kickoffUtc=_iso_kickoff(leg.match.kickoff_utc) if leg.match else None,
    )


def _day_state(db: Session, time_zone: str, day: str, legs: list[CampaignLeg]) -> str:
    if any(l.status == "lost" for l in legs):
        return "lost"
    if legs and all(l.status in ("won", "void") for l in legs):
        return "void" if all(l.status == "void" for l in legs) else "won"
    if legs:
        return "live"
    if day > _tomorrow_key(time_zone):
        return "upcoming"
    if day > today_key(time_zone):
        return "open"
    return "skipped"


def _probability_assumption() -> str:
    factor, source = leg_correlation_discount()
    basis = (
        "estimated from the backtest"
        if source == "estimated"
        else "a conservative judgement, not yet estimable from settled data"
    )
    return (
        f"Product of leg probabilities discounted {factor:.2f}x per extra leg for "
        f"shared model error ({basis}); not a guarantee or confidence interval"
    )


def serialize_campaign(db: Session, campaign: Campaign, time_zone: str) -> CampaignOut:
    time_zone = campaign.time_zone or time_zone
    start = campaign.start_date or first_open_day(db, time_zone)
    length = _campaign_length(campaign)
    target = campaign.target_odds or TARGET_ODDS
    current = current_day_index(campaign, time_zone, db)
    track: list[CampaignDayOut] = []
    all_legs: list[CampaignLegOut] = []
    for day_index in range(1, length + 1):
        day = _shift_day(start, day_index - 1)
        legs = sorted(legs_for_day(campaign, day_index), key=lambda item: item.id)
        outs = [_leg_out(leg, db) for leg in legs]
        all_legs.extend(outs)
        track.append(
            CampaignDayOut(
                dayIndex=day_index,
                date=day,
                status=_day_state(db, time_zone, day, legs),
                combinedOdds=product_odds(legs),
                combinedProbability=joint_probability(l.probability for l in legs)
                if legs and all(db.get(CampaignLegEvidence, l.id) for l in legs)
                else None,
                probabilityAssumption=_probability_assumption(),
                book=campaign_book(db, campaign, day_index) if legs else None,
                sportybet=booking_out(db, campaign, day_index, legs),
                legs=outs,
            )
        )
    current_legs = legs_for_day(campaign, current)
    return CampaignOut(
        id=campaign.id,
        name=f"{length}-day campaign · {target:.2f}",
        status=campaign.status,
        days=length,
        oddsMin=target,
        oddsMax=target * 1.1,
        targetOdds=target,
        startDate=start,
        currentDayIndex=current,
        combinedOdds=product_odds(current_legs),
        book=campaign_book(db, campaign, current) if current_legs else None,
        legs=all_legs,
        track=track,
    )


def current_stake(
    db: Session, campaign: Campaign | None, time_zone: str
) -> StakeDoubleOut | None:
    if not campaign or any(
        db.get(CampaignLegEvidence, leg.id) is None for leg in campaign.legs
    ):
        return None
    idx = current_day_index(campaign, time_zone, db)
    start = campaign.start_date or first_open_day(db, time_zone)
    day = _shift_day(start, idx - 1)
    legs = sorted(legs_for_day(campaign, idx), key=lambda item: item.id)
    state = _day_state(db, time_zone, day, legs)
    status = (
        "open"
        if state == "live"
        else "complete"
        if state in ("won", "lost", "void")
        else "pending"
    )
    target = campaign.target_odds or TARGET_ODDS
    length = _campaign_length(campaign)
    return StakeDoubleOut(
        book=campaign_book(db, campaign, idx) if legs else PREFERRED_BOOKS[0],
        sportybet=booking_out(db, campaign, idx, legs),
        targetOdds=target,
        combinedOdds=product_odds(legs) or 0,
        status=status,
        dayKey=day,
        campaignDayIndex=idx,
        campaignDays=length,
        legs=[
            StakeDoubleLegOut(
                matchId=leg.match_id,
                label=leg.label,
                selection=pick_name_from_label(leg.label),
                market=leg.market,
                book=(
                    db.get(CampaignLegEvidence, leg.id).book
                    if db.get(CampaignLegEvidence, leg.id)
                    else "Unavailable"
                ),
                odds=leg.fair_odds,
                modelP=leg.probability,
                kickoffUtc=_iso_kickoff(leg.match.kickoff_utc) if leg.match else None,
            )
            for leg in legs
        ],
    )


def pick_name_from_label(label: str) -> str:
    if " · " in label:
        return label.split(" · ", 1)[1]
    return label
