from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import combinations, product as cartesian
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session, joinedload

from app.models import Campaign, CampaignLeg, CampaignTemplate, Match, OddsSnapshot
from app.schemas import CampaignDayOut, CampaignLegOut, CampaignOut, StakeDoubleLegOut, StakeDoubleOut
from app.services.poisson import market_model_p

TEMPLATE_ID = "rollover-2-7"
USER_TEMPLATE_ID = "user-campaign"
TARGET_ODDS = 2.0
BAND_MIN = 1.80
BAND_MAX = 2.20
FALLBACK_MIN = 1.70
FALLBACK_MAX = 2.40
PREFERRED_BOOKS = ("Bet365", "1xBet")
MIN_ODDS = 1.05
MAX_ODDS = 4.0
MIN_P = 0.42
MAX_LEGS = 5
POOL_SIZE = 16
ALTS_PER_MATCH = 2


@dataclass(frozen=True)
class SlipPick:
    match: Match
    market: str
    selection: str
    book: str
    odds: float
    model_p: float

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
    home = match.home_team.name if match.home_team else "Home"
    away = match.away_team.name if match.away_team else "Away"
    if market == "1x2":
        return {"home": f"{home} to win", "away": f"{away} to win", "draw": "Draw"}.get(selection, selection)
    if market == "btts":
        return "Both teams to score" if selection == "yes" else "BTTS no"
    if market.startswith("goals_ou_"):
        return f"{selection.title()} {market.rsplit('_', 1)[-1]} goals"
    if market.startswith("corners_ou_"):
        return f"{selection.title()} {market.rsplit('_', 1)[-1]} corners"
    return f"{market} {selection}"


def _selection_label(match: Match, market: str, selection: str) -> str:
    home = match.home_team.name if match.home_team else "Home"
    away = match.away_team.name if match.away_team else "Away"
    return f"{home} vs {away} · {_pick_name(match, market, selection)}"


def _book_prices(db: Session, match_id: str) -> dict[tuple[str, str], tuple[str, float]]:
    rows = db.query(OddsSnapshot).filter(OddsSnapshot.match_id == match_id).all()
    by_book: dict[str, dict[tuple[str, str], float]] = {}
    for row in rows:
        if row.book in {"sharp", "retail_a", "retail_b"}:
            continue
        by_book.setdefault(row.book, {})[(row.market, row.selection)] = row.odds
    merged: dict[tuple[str, str], tuple[str, float]] = {}
    for book in PREFERRED_BOOKS:
        for key, odds in by_book.get(book, {}).items():
            if key not in merged:
                merged[key] = (book, odds)
    if merged:
        return merged
    for book, selections in by_book.items():
        return {key: (book, odds) for key, odds in selections.items()}
    return {}


def _match_ranked_picks(db: Session, match: Match, limit: int = ALTS_PER_MATCH) -> list[SlipPick]:
    priced = _book_prices(db, match.id)
    if not priced or not match.home_team or not match.away_team:
        return []
    picks: list[SlipPick] = []
    for (market, selection), (book, odds) in priced.items():
        if odds < MIN_ODDS or odds > MAX_ODDS:
            continue
        model_p = market_model_p(db, match, market, selection)
        if model_p is None or model_p < MIN_P:
            continue
        picks.append(
            SlipPick(
                match=match,
                market=market,
                selection=selection,
                book=book,
                odds=odds,
                model_p=model_p,
            )
        )
    picks.sort(key=lambda item: (item.model_p, item.ev, -item.odds), reverse=True)
    return picks[:limit]


def _product(picks: tuple[SlipPick, ...] | list[SlipPick]) -> float:
    total = 1.0
    for pick in picks:
        total *= pick.odds
    return total


def _joint_p(picks: tuple[SlipPick, ...] | list[SlipPick]) -> float:
    total = 1.0
    for pick in picks:
        total *= pick.model_p
    return total


def _mean_p(picks: tuple[SlipPick, ...] | list[SlipPick]) -> float:
    return _joint_p(picks) ** (1 / max(len(picks), 1))


def _combo_score(picks: tuple[SlipPick, ...], target: float, demotions: int = 0) -> float:
    rel_err = abs(_product(picks) / target - 1.0)
    return _mean_p(picks) - 2.5 * rel_err - 0.04 * demotions - 0.01 * (len(picks) - 1)


def _score_combo(
    combo: tuple[SlipPick, ...],
    target: float,
    band_min: float,
    band_max: float,
    fallback_min: float,
    fallback_max: float,
    demotions: int,
) -> float | None:
    product = _product(combo)
    in_band = band_min <= product <= band_max
    in_fallback = fallback_min <= product <= fallback_max
    if not in_band and not in_fallback:
        return None
    score = _combo_score(combo, target, demotions)
    if not in_band:
        score -= 0.25
    return score


def _best_from_pool(pool: list[SlipPick], target: float) -> tuple[SlipPick, ...] | None:
    band_min, band_max = target * 0.90, target * 1.10
    fallback_min, fallback_max = target * 0.82, target * 1.22
    chosen: tuple[SlipPick, ...] | None = None
    chosen_score = float("-inf")
    max_legs = min(MAX_LEGS, len(pool))
    for size in range(1, max_legs + 1):
        for combo in combinations(pool, size):
            score = _score_combo(combo, target, band_min, band_max, fallback_min, fallback_max, 0)
            if score is not None and score > chosen_score:
                chosen = combo
                chosen_score = score
    return chosen


def _best_from_alts(groups: list[list[SlipPick]], target: float) -> tuple[SlipPick, ...] | None:
    band_min, band_max = target * 0.90, target * 1.10
    fallback_min, fallback_max = target * 0.82, target * 1.22
    ranked = sorted(groups, key=lambda group: group[0].model_p, reverse=True)[:POOL_SIZE]
    chosen: tuple[SlipPick, ...] | None = None
    chosen_score = float("-inf")
    max_legs = min(MAX_LEGS, len(ranked))
    for size in range(1, max_legs + 1):
        for idxs in combinations(range(len(ranked)), size):
            slots = [ranked[index] for index in idxs]
            primaries = {slot[0] for slot in slots}
            for combo in cartesian(*slots):
                score = _score_combo(
                    combo,
                    target,
                    band_min,
                    band_max,
                    fallback_min,
                    fallback_max,
                    sum(1 for pick in combo if pick not in primaries),
                )
                if score is not None and score > chosen_score:
                    chosen = combo
                    chosen_score = score
    return chosen


def _greedy_cover(picks: list[SlipPick], target: float) -> list[SlipPick]:
    band_min = target * 0.90
    fallback_max = target * 1.22
    ordered = sorted(picks, key=lambda item: (item.odds, -item.model_p))
    picked: list[SlipPick] = []
    combined = 1.0
    for pick in ordered:
        nxt = combined * pick.odds
        if nxt > fallback_max and picked:
            continue
        picked.append(pick)
        combined = nxt
        if combined >= band_min or len(picked) >= MAX_LEGS:
            break
    return picked


def _choose_slip(groups: list[list[SlipPick]], target: float) -> list[SlipPick]:
    if not groups:
        return []
    primaries = [group[0] for group in groups]
    chosen = _best_from_pool(sorted(primaries, key=lambda item: (item.model_p, item.ev), reverse=True)[:POOL_SIZE], target)
    if not chosen:
        chosen = _best_from_alts(groups, target)
    picked = list(chosen) if chosen else _greedy_cover(primaries, target)
    return sorted(picked, key=lambda item: _aware(item.match.kickoff_utc))


def _matches_on_date(db: Session, time_zone: str, day: str) -> list[Match]:
    now = datetime.now(timezone.utc)
    rows = (
        db.query(Match)
        .options(joinedload(Match.home_team), joinedload(Match.away_team), joinedload(Match.prediction))
        .filter(Match.provider == "football-data")
        .filter(Match.status.in_(["scheduled", "live", "finished", "postponed"]))
        .filter(Match.kickoff_utc >= now - timedelta(days=2))
        .filter(Match.kickoff_utc <= now + timedelta(days=14))
        .all()
    )
    return [match for match in rows if local_day_key(match.kickoff_utc, time_zone) == day]


def _today_matches(db: Session, time_zone: str) -> list[Match]:
    return _matches_on_date(db, time_zone, today_key(time_zone))


def _scheduled_on_date(db: Session, time_zone: str, day: str) -> list[Match]:
    now = datetime.now(timezone.utc) - timedelta(minutes=10)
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


def _day_unlocked(db: Session, time_zone: str, day: str) -> bool:
    today = today_key(time_zone)
    if day <= today:
        return True
    return day == _tomorrow_key(time_zone) and not _today_scheduled(db, time_zone)


def _pick_legs(db: Session, time_zone: str, day: str, target: float) -> list[SlipPick]:
    groups: list[list[SlipPick]] = []
    for match in _scheduled_on_date(db, time_zone, day):
        ranked = _match_ranked_picks(db, match)
        if ranked:
            groups.append(ranked)
    return _choose_slip(groups, target)


def _clear_day_legs(db: Session, campaign_id: str, day_index: int) -> None:
    db.query(CampaignLeg).filter(
        CampaignLeg.campaign_id == campaign_id,
        CampaignLeg.day_index == day_index,
    ).delete(synchronize_session=False)


def _write_day_legs(db: Session, campaign_id: str, day_index: int, picked: list[SlipPick]) -> None:
    _clear_day_legs(db, campaign_id, day_index)
    for pick in picked:
        db.add(
            CampaignLeg(
                campaign_id=campaign_id,
                day_index=day_index,
                match_id=pick.match.id,
                label=_selection_label(pick.match, pick.market, pick.selection),
                market=pick.market,
                probability=pick.model_p,
                fair_odds=pick.odds,
                status="pending",
            )
        )


def _clear_campaign(db: Session, campaign: Campaign) -> None:
    db.query(CampaignLeg).filter(CampaignLeg.campaign_id == campaign.id).delete(synchronize_session=False)
    db.delete(campaign)
    db.commit()


def _load_campaign(db: Session, campaign_id: str) -> Campaign:
    return (
        db.query(Campaign)
        .options(joinedload(Campaign.template), joinedload(Campaign.legs).joinedload(CampaignLeg.match))
        .filter(Campaign.id == campaign_id)
        .one()
    )


def _campaign_length(campaign: Campaign) -> int:
    if campaign.day_count:
        return campaign.day_count
    if campaign.template:
        return campaign.template.days
    return 1


def get_active_campaign(db: Session) -> Campaign | None:
    return (
        db.query(Campaign)
        .options(joinedload(Campaign.template), joinedload(Campaign.legs).joinedload(CampaignLeg.match))
        .filter(Campaign.status.in_(["live", "open"]))
        .order_by(Campaign.created_at.desc())
        .first()
    )


def ensure_user_template(db: Session, days: int, target: float) -> CampaignTemplate:
    row = db.get(CampaignTemplate, USER_TEMPLATE_ID)
    name = f"{days}-day campaign · {target:.2f}"
    band_min, band_max = target * 0.90, target * 1.10
    if row:
        row.name = name
        row.days = days
        row.odds_min = band_min
        row.odds_max = band_max
        row.markets = ["1x2", "btts", "goals_ou_2.5", "corners_ou_9.5"]
        db.commit()
        db.refresh(row)
        return row
    row = CampaignTemplate(
        id=USER_TEMPLATE_ID,
        name=name,
        days=days,
        odds_min=band_min,
        odds_max=band_max,
        markets=["1x2", "btts", "goals_ou_2.5", "corners_ou_9.5"],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def advance_campaign(db: Session, campaign: Campaign, time_zone: str) -> Campaign:
    start = campaign.start_date or first_open_day(db, time_zone)
    campaign.start_date = start
    campaign.time_zone = time_zone
    target = campaign.target_odds or TARGET_ODDS
    days = _campaign_length(campaign)
    for day_index in range(1, days + 1):
        day = _shift_day(start, day_index - 1)
        if not _day_unlocked(db, time_zone, day):
            continue
        remaining = _scheduled_on_date(db, time_zone, day)
        existing = [leg for leg in campaign.legs if leg.day_index == day_index]
        if existing and not remaining:
            continue
        picked = _pick_legs(db, time_zone, day, target)
        if picked:
            _write_day_legs(db, campaign.id, day_index, picked)
    db.commit()
    return _load_campaign(db, campaign.id)


def create_campaign(db: Session, target_odds: float, days: int, time_zone: str) -> Campaign:
    target = round(max(1.2, min(target_odds, 10.0)), 2)
    length = max(1, min(int(days), 14))
    for row in (
        db.query(Campaign)
        .filter(Campaign.status.in_(["live", "open"]))
        .all()
    ):
        row.status = "stopped"
    template = ensure_user_template(db, length, target)
    start = first_open_day(db, time_zone)
    campaign = Campaign(
        id=f"campaign-{uuid4().hex[:12]}",
        template_id=template.id,
        status="live",
        created_at=datetime.now(timezone.utc),
        start_date=start,
        time_zone=time_zone,
        target_odds=target,
        day_count=length,
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return advance_campaign(db, campaign, time_zone)


def stop_campaign(db: Session, campaign_id: str) -> Campaign | None:
    campaign = db.get(Campaign, campaign_id)
    if not campaign:
        return None
    campaign.status = "stopped"
    db.commit()
    return _load_campaign(db, campaign.id)


def delete_campaign(db: Session, campaign_id: str) -> bool:
    campaign = db.get(Campaign, campaign_id)
    if not campaign:
        return False
    if campaign.status in ("live", "open"):
        raise ValueError("stop the campaign before removing it")
    _clear_campaign(db, campaign)
    return True


def fill_campaign(db: Session, time_zone: str = "UTC", replace: bool = False) -> Campaign | None:
    campaign = get_active_campaign(db)
    if not campaign:
        return None
    return advance_campaign(db, campaign, time_zone)


def list_campaigns(db: Session, time_zone: str = "UTC") -> list[Campaign]:
    campaign = get_active_campaign(db)
    if campaign:
        advance_campaign(db, campaign, time_zone)
    return (
        db.query(Campaign)
        .options(joinedload(Campaign.template), joinedload(Campaign.legs).joinedload(CampaignLeg.match))
        .order_by(Campaign.created_at.desc())
        .all()
    )


def current_day_index(campaign: Campaign, time_zone: str, db: Session) -> int:
    start = campaign.start_date or first_open_day(db, time_zone)
    if _today_scheduled(db, time_zone):
        focus = today_key(time_zone)
    elif _day_unlocked(db, time_zone, _tomorrow_key(time_zone)):
        focus = _tomorrow_key(time_zone)
    else:
        focus = today_key(time_zone)
    delta = (datetime.fromisoformat(focus).date() - datetime.fromisoformat(start).date()).days
    length = _campaign_length(campaign)
    return max(1, min(delta + 1, length))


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
    legs = legs_for_day(campaign, day_index) if day_index is not None else list(campaign.legs)
    return product_odds(legs) or 0


def snapshot_book(db: Session, match_id: str, market: str, odds: float) -> str:
    prices = _book_prices(db, match_id)
    for (item_market, _selection), (book, price) in prices.items():
        if item_market == market and abs(price - odds) < 0.011:
            return book
    return PREFERRED_BOOKS[0]


def campaign_book(db: Session, campaign: Campaign, day_index: int | None = None) -> str:
    legs = legs_for_day(campaign, day_index) if day_index is not None else list(campaign.legs)
    books = [snapshot_book(db, leg.match_id, leg.market, leg.fair_odds) for leg in legs]
    if not books:
        return PREFERRED_BOOKS[0]
    return max(set(books), key=books.count)


def _iso_kickoff(value: datetime | None) -> str | None:
    if value is None:
        return None
    return _aware(value).isoformat().replace("+00:00", "Z")


def _leg_out(leg: CampaignLeg) -> CampaignLegOut:
    return CampaignLegOut(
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
    if not _day_unlocked(db, time_zone, day):
        return "upcoming"
    if _scheduled_on_date(db, time_zone, day):
        return "live"
    if legs:
        return "complete"
    return "skipped"


def serialize_campaign(db: Session, campaign: Campaign, time_zone: str) -> CampaignOut:
    start = campaign.start_date or first_open_day(db, time_zone)
    length = _campaign_length(campaign)
    target = campaign.target_odds or TARGET_ODDS
    current = current_day_index(campaign, time_zone, db)
    track: list[CampaignDayOut] = []
    all_legs: list[CampaignLegOut] = []
    for day_index in range(1, length + 1):
        day = _shift_day(start, day_index - 1)
        legs = sorted(legs_for_day(campaign, day_index), key=lambda item: item.id)
        outs = [_leg_out(leg) for leg in legs]
        all_legs.extend(outs)
        track.append(
            CampaignDayOut(
                dayIndex=day_index,
                date=day,
                status=_day_state(db, time_zone, day, legs),
                combinedOdds=product_odds(legs),
                book=campaign_book(db, campaign, day_index) if legs else None,
                legs=outs,
            )
        )
    current_legs = legs_for_day(campaign, current)
    template = campaign.template
    return CampaignOut(
        id=campaign.id,
        name=f"{length}-day campaign · {target:.2f}",
        status=campaign.status,
        days=length,
        oddsMin=template.odds_min if template else target * 0.9,
        oddsMax=template.odds_max if template else target * 1.1,
        targetOdds=target,
        startDate=start,
        currentDayIndex=current,
        combinedOdds=product_odds(current_legs),
        book=campaign_book(db, campaign, current) if current_legs else None,
        legs=all_legs,
        track=track,
    )


def current_stake(db: Session, campaign: Campaign | None, time_zone: str) -> StakeDoubleOut | None:
    if not campaign:
        return None
    idx = current_day_index(campaign, time_zone, db)
    start = campaign.start_date or first_open_day(db, time_zone)
    day = _shift_day(start, idx - 1)
    legs = sorted(legs_for_day(campaign, idx), key=lambda item: item.id)
    remaining = _scheduled_on_date(db, time_zone, day)
    if remaining:
        status = "open"
    elif legs:
        status = "complete"
    else:
        status = "pending"
    target = campaign.target_odds or TARGET_ODDS
    length = _campaign_length(campaign)
    return StakeDoubleOut(
        book=campaign_book(db, campaign, idx) if legs else PREFERRED_BOOKS[0],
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
                book=snapshot_book(db, leg.match_id, leg.market, leg.fair_odds),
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
