"""Ranked picks and ready-made slips.

Replaces hard pass/fail gates with ranking. Every priced match gets its best available pick,
scored and labelled honestly; slips are the closest achievable combination to a target. A
pick is never dropped for being untested: it is labelled "Early estimate" instead. Nothing
here claims an edge over the bookmaker (the backtest found none).

The rank score is a documented judgement, not a fitted value:
  score = model chance
          - 0.05 when the market is not tested on past results
          - 0.05 when there is too little past data for the teams in that market
          + 0.03 when the calibrated lower bound still clears the price (good value)
          - 0.5 x (1.30 - odds) for prices under 1.30 (very short prices are not useful)
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from itertools import combinations

from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models import LIVE_PROVIDERS, Match
from app.services.apifootball import names_match
from app.services.campaigns import (
    THIN_FAMILIES,
    BuildRules,
    SlipPick,
    _selection_label,
    joint_probability,
    leg_limit,
    market_label,
)
from app.services.evidence import now_utc, utc
from app.services.poisson import latest_forecast
from app.services.quotes import latest_batches

MIN_ODDS = 1.20
MAX_ODDS = 6.0
PER_MATCH_OPTIONS = 4
BEAM = 500
TOLERANCE = 0.08  # |ln(product / target)| treated as "on target" (about 8%)
DEFAULT_TARGETS = (("Safer", 1.5), ("Balanced", 2.0), ("Bigger", 3.0))


@dataclass(frozen=True)
class Candidate:
    """One priced selection with everything the app shows, free of ORM objects."""

    match_id: str
    label: str
    home: str
    away: str
    competition_id: str
    competition: str
    kickoff_utc: str
    market: str
    family: str
    selection: str
    pick: str
    book: str
    odds: float
    probability: float
    lower: float | None
    tested: bool
    enough_data: bool
    good_value: bool
    edge: float
    score: float
    forecast_id: int | None
    quote_id: int | None
    basis: str = "model_only"

    @property
    def confidence(self) -> str:
        return "high" if self.probability >= 0.70 else "medium" if self.probability >= 0.55 else "low"

    def public(self) -> dict:
        data = asdict(self)
        data["confidence"] = self.confidence
        data.pop("forecast_id")
        data.pop("quote_id")
        return data


def has_early_estimates(legs) -> bool:
    """Bookmaker-based legs are not early estimates of our model; model-only untested ones are."""
    return any(not c.tested and c.basis == "model_only" for c in legs)


def _family(market: str) -> str:
    return SlipPick(None, market, "", "", 0.0, 0.0).family  # type: ignore[arg-type]


def rank_score(
    p: float, odds: float, tested: bool, enough: bool, good_value: bool, basis: str = "model_only"
) -> float:
    score = p
    # The untested and thin-data penalties describe our model; a bookmaker-based pick has none.
    if basis == "model_only":
        if not tested:
            score -= 0.05
        if not enough:
            score -= 0.05
    if good_value:
        score += 0.03
    if odds < 1.30:
        score -= 0.5 * (1.30 - odds)
    return score


def candidates_for(db: Session, match: Match, at: datetime | None = None) -> list[Candidate]:
    """Every priced selection with a forecast whose price is inside the usable window."""
    at = at or now_utc()
    batches = latest_batches(
        db, match.id, at, max_age_minutes=settings.campaign_odds_max_age_minutes, by_capture=True
    )
    home = match.home_team.name if match.home_team else "Home"
    away = match.away_team.name if match.away_team else "Away"
    out: list[Candidate] = []
    for (book, market), quotes in batches.items():
        forecast = latest_forecast(db, match.id, market, at)
        if not forecast:
            continue
        tested = bool(forecast.evidence.get("validated", False))
        enough = bool(forecast.evidence.get("sufficient_data", False))
        basis = forecast.evidence.get("basis", "model_only")
        for selection, quote in quotes.items():
            p = forecast.calibrated.get(selection)
            if p is None or not math.isfinite(p) or not MIN_ODDS <= quote.odds <= MAX_ODDS:
                continue
            lower = forecast.lower.get(selection)
            good = lower is not None and lower * quote.odds >= 1 + settings.selection_min_ev
            out.append(
                Candidate(
                    match_id=match.id,
                    label=f"{home} vs {away}",
                    home=home,
                    away=away,
                    competition_id=match.competition_id,
                    competition=match.competition.name if match.competition else match.competition_id,
                    kickoff_utc=utc(match.kickoff_utc).isoformat(),
                    market=market,
                    family=_family(market),
                    selection=selection,
                    pick=market_label(market, selection),
                    book=book,
                    odds=quote.odds,
                    probability=p,
                    lower=lower,
                    tested=tested,
                    enough_data=enough,
                    good_value=good,
                    edge=p * quote.odds - 1,
                    score=rank_score(p, quote.odds, tested, enough, good, basis),
                    forecast_id=forecast.id,
                    quote_id=quote.id,
                    basis=basis,
                )
            )
    return out


# ---- per-match candidate cache (rebuilt by the refresher; never needed inside a request) ----
_lock = threading.Lock()
_cache: dict[str, tuple[float, list[Candidate]]] = {}


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def cached_candidates(db: Session, match: Match) -> list[Candidate]:
    ttl = settings.candidate_cache_seconds
    now = time.monotonic()
    with _lock:
        entry = _cache.get(match.id)
    if ttl > 0 and entry and now - entry[0] <= ttl:
        return entry[1]
    found = candidates_for(db, match)
    with _lock:
        _cache[match.id] = (now, found)
    return found


def allows(rules: BuildRules, c: Candidate) -> bool:
    """User choices. Thin families (corners, shots) need the explicit early-estimate switch."""
    if rules.markets and c.family not in rules.markets:
        return False
    if c.family in THIN_FAMILIES and not rules.include_unvalidated:
        return False
    if rules.competitions and c.competition_id not in rules.competitions:
        return False
    if rules.pinned_matches and c.match_id not in rules.pinned_matches:
        return False
    return True


def _loose_same_team(left: str, right: str) -> bool:
    """Same club under two spellings ("Wolves" / "Wolverhampton Wanderers FC")."""
    if names_match(left, right):
        return True
    from app.services.apifootball import _norm_tokens

    for a in _norm_tokens(left):
        for b in _norm_tokens(right):
            if len(a) >= 4 and len(b) >= 4 and a[:4] == b[:4]:
                return True
    return False


def same_fixture(a: Match, b: Match) -> bool:
    """Two catalog rows for one real fixture: same competition and kickoff, same two clubs."""
    if not (a.home_team and b.home_team and a.away_team and b.away_team):
        return False
    close = abs((utc(a.kickoff_utc) - utc(b.kickoff_utc)).total_seconds()) <= 15 * 60
    if not close or a.competition_id != b.competition_id:
        return False
    home = _loose_same_team(a.home_team.name, b.home_team.name)
    away = _loose_same_team(a.away_team.name, b.away_team.name)
    exact = names_match(a.home_team.name, b.home_team.name) or names_match(
        a.away_team.name, b.away_team.name
    )
    return (home and away) or exact


def dedupe_matches(matches: list[Match], priced_ids: set[str]) -> list[Match]:
    """One entry per real fixture: the catalog can hold a football-data and an API-Football copy."""
    kept: list[Match] = []
    by_competition: dict[str, list[Match]] = {}
    for match in sorted(
        matches, key=lambda m: (m.id not in priced_ids, m.provider != "api-football", m.id)
    ):
        # Twins share a competition, so only those are compared (name matching is not free).
        same = by_competition.setdefault(match.competition_id, [])
        if not any(same_fixture(other, match) for other in same):
            kept.append(match)
            same.append(match)
    return sorted(kept, key=lambda m: utc(m.kickoff_utc))


def upcoming_matches(db: Session, start: datetime, end: datetime) -> list[Match]:
    return (
        db.query(Match)
        .options(
            joinedload(Match.home_team), joinedload(Match.away_team), joinedload(Match.competition)
        )
        .filter(
            Match.provider.in_(LIVE_PROVIDERS),
            Match.status == "scheduled",
            Match.kickoff_utc > start,
            Match.kickoff_utc <= end,
        )
        .all()
    )


def best_per_match(pool: dict[str, list[Candidate]]) -> list[Candidate]:
    best = [max(options, key=lambda c: c.score) for options in pool.values() if options]
    return sorted(best, key=lambda c: -c.score)


# ---- closest achievable combination ----
@dataclass(frozen=True)
class Slip:
    legs: tuple[Candidate, ...]
    product: float
    joint: float
    book: str

    @property
    def closeness(self) -> float:
        return 0.0


def _slip_of(legs: tuple[Candidate, ...]) -> Slip:
    return Slip(
        legs=legs,
        product=math.prod(c.odds for c in legs),
        joint=joint_probability(c.probability for c in legs) or 0.0,
        book=legs[0].book,
    )


def closest_slip(
    pool: dict[str, list[Candidate]], target: float, min_legs: int = 2
) -> tuple[Slip | None, float]:
    """Best combination of distinct matches, one bookmaker, nearest to `target`.

    Returns (slip, highest product reachable). Among combinations within TOLERANCE of the
    target the one with the highest joint chance wins; otherwise the nearest product wins.
    """
    max_legs = max(leg_limit(target), 3)
    best: Slip | None = None
    best_key: tuple | None = None
    reach = 0.0
    books = sorted({c.book for options in pool.values() for c in options})
    for book in books:
        groups = []
        for options in pool.values():
            mine = sorted((c for c in options if c.book == book), key=lambda c: -c.score)
            # Distinct selections only; the best few per match keep the search small.
            seen, keep = set(), []
            for c in mine:
                if (c.market, c.selection) in seen:
                    continue
                seen.add((c.market, c.selection))
                keep.append(c)
                if len(keep) == PER_MATCH_OPTIONS:
                    break
            if keep:
                groups.append(keep)
        if not groups:
            continue
        tops = sorted((max(c.odds for c in g) for g in groups), reverse=True)[:max_legs]
        reach = max(reach, math.prod(tops) if len(tops) >= min_legs else 0.0)
        states: list[tuple[tuple[int, ...], tuple[Candidate, ...], float, float]] = [((), (), 1.0, 0.0)]
        cap = target * 1.30
        for _ in range(max_legs):
            nxt = []
            for used, legs, product, logp in states:
                for gi, group in enumerate(groups):
                    if gi in used:
                        continue
                    for c in group:
                        new = product * c.odds
                        if new > cap:
                            continue
                        nxt.append((used + (gi,), legs + (c,), new, logp + math.log(max(c.probability, 1e-6))))
            if not nxt:
                break
            nxt.sort(key=lambda s: (abs(math.log(s[2] / target)) > TOLERANCE, -s[3]))
            states = nxt[:BEAM]
            for _used, legs, product, _logp in states:
                if len(legs) < min_legs:
                    continue
                slip = _slip_of(legs)
                gap = abs(math.log(slip.product / target))
                on_target = gap <= TOLERANCE
                key = (0 if on_target else 1, -slip.joint if on_target else gap)
                if best_key is None or key < best_key:
                    best, best_key = slip, key
    return best, reach


def slip_public(slip: Slip, target: float) -> dict:
    gap = slip.product / target - 1
    return {
        "targetOdds": target,
        "combinedOdds": round(slip.product, 3),
        "jointProbability": slip.joint,
        "book": slip.book,
        "onTarget": abs(math.log(slip.product / target)) <= TOLERANCE,
        "offTargetPercent": round(gap * 100, 1),
        "includesEarlyEstimates": has_early_estimates(slip.legs),
        "legs": [c.public() for c in slip.legs],
    }


def unreachable_reason(pool: dict[str, list[Candidate]], target: float, reach: float, closest: Slip | None) -> str | None:
    """Exact words for why the target is not met; None when a combination is on target."""
    usable = sum(len(v) for v in pool.values())
    if not usable:
        return "There are no priced selections for these choices right now."
    if closest is None:
        return (
            f"Fewer than two matches have a usable price in your choices, so no combination can "
            f"be formed. Add leagues or markets."
        )
    if abs(math.log(closest.product / target)) <= TOLERANCE:
        return None
    if reach and reach < target:
        return (
            f"The highest combined odds reachable from your choices is about {reach:.2f}, below "
            f"your target of {target:.2f}. The closest combination is {closest.product:.2f}. "
            f"Add markets or leagues, or lower the target."
        )
    return (
        f"No combination lands within 8% of {target:.2f}; the closest is {closest.product:.2f}. "
        f"Try a nearby target."
    )


# ---- today's board ----
def build_board(db: Session, time_zone: str = "UTC", hours: int = 36) -> dict:
    now = now_utc()
    raw = upcoming_matches(db, now, now + timedelta(hours=hours))
    pool_all: dict[str, list[Candidate]] = {m.id: cached_candidates(db, m) for m in raw}
    priced = {mid for mid, options in pool_all.items() if options}
    matches = dedupe_matches(raw, priced)
    pool = {m.id: pool_all[m.id] for m in matches if pool_all[m.id]}
    rules = BuildRules()  # corners and shots stay out unless the user switches them on
    usable = {mid: [c for c in options if allows(rules, c)] for mid, options in pool.items()}
    usable = {mid: opts for mid, opts in usable.items() if opts}
    picks = best_per_match(usable)
    slips = []
    for name, target in DEFAULT_TARGETS:
        slip, reach = closest_slip(usable, target)
        item = {"name": name, "targetOdds": target}
        if slip:
            item.update(slip_public(slip, target))
        item["reason"] = unreachable_reason(usable, target, reach, slip)
        slips.append(item)
    from app.services.odds_refresher import odds_health

    health = odds_health(db, now)
    return {
        "generatedAt": now.isoformat(),
        "windowHours": hours,
        "matches": len(matches),
        "matchesWithPrice": len(pool),
        "duplicatesMerged": len(raw) - len(matches),
        "picks": [c.public() for c in picks],
        "slips": slips,
        "pricesNewestAgeMinutes": health["newestPriceAgeMinutes"],
        "pricesStale": health["status"] == "stale",
        "note": (
            "Ranked by model chance, price and how well the market has been tested on past "
            "results. Early estimates are labelled. Nothing here is a promise or a proven edge "
            "over the bookmaker."
        ),
    }


_board: dict[str, tuple[bytes, str, datetime]] = {}
_building: set[str] = set()


def board_snapshot(db: Session, time_zone: str = "UTC"):
    """Serialised board with an ETag, built on first use then kept by the refresher."""
    import json

    with _lock:
        entry = _board.get(time_zone)
    if entry is None:
        entry = _store_board(time_zone, build_board(db, time_zone))
    elif (datetime.now(timezone.utc) - entry[2]).total_seconds() > settings.catalog_cache_seconds:
        rebuild_board_async(time_zone)
    return entry


def _store_board(time_zone: str, payload: dict):
    import json

    body = json.dumps(payload).encode()
    entry = (body, '"' + hashlib.sha1(body).hexdigest()[:20] + '"', datetime.now(timezone.utc))
    with _lock:
        _board[time_zone] = entry
    return entry


def rebuild_board_async(time_zone: str) -> None:
    from app.db import SessionLocal

    with _lock:
        if time_zone in _building:
            return
        _building.add(time_zone)

    def run() -> None:
        db = SessionLocal()
        try:
            _store_board(time_zone, build_board(db, time_zone))
        except Exception:  # noqa: BLE001
            pass
        finally:
            db.close()
            with _lock:
                _building.discard(time_zone)

    threading.Thread(target=run, name="board-rebuild", daemon=True).start()


def rebuild_boards(db: Session) -> int:
    """Refresh every board we hold (called after each price cycle)."""
    with _lock:
        zones = list(_board) or ["UTC"]
    for zone in zones:
        _store_board(zone, build_board(db, zone))
    return len(zones)


def clear_boards() -> None:
    with _lock:
        _board.clear()
        _building.clear()


def warm(db: Session, hours: int = 72) -> int:
    """Fill the per-match candidate cache for upcoming fixtures so the first request is quick."""
    now = now_utc()
    matches = upcoming_matches(db, now, now + timedelta(hours=hours))
    for match in matches:
        cached_candidates(db, match)
    return len(matches)
