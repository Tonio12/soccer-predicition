"""Weekend boards of every priced pick at 70% or above.

Campaigns still target a combined-odds band. On a busy Saturday and Sunday we
instead keep every qualifying selection, one per match, from a single book, and
also publish the two days together. Combined odds are the product of those
prices. This board is live from stored forecasts; it is not a published campaign
and does not rewrite kicked-off legs.

Trivial free rolls are skipped — high unders, corner unders, and Over 0.5 goals.
They hit 70% without being a real call.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from math import isfinite, prod

from sqlalchemy import func
from sqlalchemy.orm import Session, aliased

from app.models import Forecast, Match
from app.schemas import StakeDoubleLegOut, WeekendBoardOut, WeekendSlipOut
from app.services.campaigns import (
    MAX_ODDS,
    MIN_ODDS,
    MIN_P,
    PREFERRED_BOOKS,
    SlipPick,
    _aware,
    _iso_kickoff,
    _scheduled_on_date,
    _selection_label,
    _zone,
    pick_name_from_label,
)
from app.services.evidence import now_utc, utc
from app.services.favorite_win import clear_favorite_side
from app.services.market_specs import parse_market
from app.services.quotes import latest_batches, screen_selection
from app.services.selection_preference import preference_sort_key

MIN_LEGS = 2
NOTE = (
    "Every priced selection at 70% model probability or above, one per match, "
    "same book. Combined odds are the product of those prices. Model estimates, "
    "not a guarantee."
)
JOINT_ASSUMPTION = (
    "Independent match outcomes; not a guarantee or confidence interval"
)


def weekend_day_keys(time_zone: str, at=None) -> tuple[str, str]:
    """Saturday and Sunday of this weekend, or the coming weekend Mon–Fri."""
    today = (at or datetime.now(timezone.utc)).astimezone(_zone(time_zone)).date()
    weekday = today.weekday()
    if weekday == 6:
        saturday = today - timedelta(days=1)
        sunday = today
    elif weekday == 5:
        saturday = today
        sunday = today + timedelta(days=1)
    else:
        saturday = today + timedelta(days=5 - weekday)
        sunday = saturday + timedelta(days=1)
    return saturday.isoformat(), sunday.isoformat()


def _day_title(day: str) -> str:
    value = datetime.fromisoformat(day).date()
    return f"{value.strftime('%A')} {value.day} {value.strftime('%B')}"


def _local_day(match: Match, time_zone: str) -> str:
    return _aware(match.kickoff_utc).astimezone(_zone(time_zone)).date().isoformat()


def _trivial_total(forecast, selection: str) -> bool:
    """Skip free-roll totals: high unders, corner unders, and Over 0.5 goals."""
    spec = parse_market(forecast.market)
    if not spec or spec.line is None or spec.scope != "total":
        return False
    if selection == "over" and spec.family == "goals" and spec.line < 1.5:
        return True
    if selection != "under":
        return False
    if spec.family == "corners":
        return True
    evidence = forecast.evidence or {}
    home = float(evidence.get("expected_home") or 0.0)
    away = float(evidence.get("expected_away") or 0.0)
    mean = home + away
    if mean <= 0:
        return False
    return spec.line >= mean + 1.5 or spec.line >= mean * 1.40


def _forecast_map(db: Session, match_ids: list[str], at) -> dict[tuple[str, str], Forecast]:
    if not match_ids:
        return {}
    ranked = (
        db.query(
            Forecast,
            func.row_number()
            .over(
                partition_by=(Forecast.match_id, Forecast.market),
                order_by=(Forecast.generated_at.desc(), Forecast.id.desc()),
            )
            .label("rank"),
        )
        .filter(Forecast.match_id.in_(match_ids), Forecast.generated_at <= at)
        .subquery()
    )
    newest = aliased(Forecast, ranked)
    return {
        (row.match_id, row.market): row
        for row in db.query(newest).filter(ranked.c.rank == 1).all()
    }


def _picks_for_match(
    db: Session,
    match: Match,
    at,
    forecasts: dict[tuple[str, str], Forecast],
) -> list[SlipPick]:
    batches = latest_batches(db, match.id, at)
    if not batches:
        return []
    one_x_two = forecasts.get((match.id, "1x2"))
    favorite = clear_favorite_side(one_x_two.calibrated if one_x_two else None)
    picks: list[SlipPick] = []
    for (book, market), quotes in batches.items():
        forecast = forecasts.get((match.id, market))
        if not forecast:
            continue
        for selection, quote in quotes.items():
            if not MIN_ODDS <= quote.odds <= MAX_ODDS:
                continue
            probability = forecast.calibrated.get(selection)
            if probability is None or not isfinite(probability) or probability < MIN_P:
                continue
            if _trivial_total(forecast, selection):
                continue
            if screen_selection(
                match, forecast, selection, quote, batches, at, require_value=False
            ):
                continue
            picks.append(
                SlipPick(
                    match=match,
                    market=market,
                    selection=selection,
                    book=book,
                    odds=quote.odds,
                    model_p=probability,
                    lower_p=forecast.lower.get(selection),
                    forecast_id=forecast.id,
                    quote_id=quote.id,
                )
            )
    retained: list[SlipPick] = []
    for book in sorted({pick.book for pick in picks}):
        book_picks = [pick for pick in picks if pick.book == book]
        book_picks.sort(
            key=lambda pick: preference_sort_key(
                pick.market, pick.selection, pick.model_p, favorite, pick.odds
            ),
            reverse=True,
        )
        if book_picks:
            retained.append(book_picks[0])
    return retained


def _choose_book(picks: list[SlipPick]) -> list[SlipPick]:
    """Keep every pick from the book that covers the most fixtures."""
    if not picks:
        return []
    per_book: dict[str, list[SlipPick]] = {}
    for pick in picks:
        per_book.setdefault(pick.book, []).append(pick)

    def book_rank(item: tuple[str, list[SlipPick]]) -> tuple:
        book, group = item
        preferred = (
            PREFERRED_BOOKS.index(book) if book in PREFERRED_BOOKS else len(PREFERRED_BOOKS)
        )
        return (len(group), -preferred)

    book, group = max(per_book.items(), key=book_rank)
    if len(group) < MIN_LEGS:
        return []
    if len({pick.match.id for pick in group}) != len(group):
        return []
    if any(pick.book != book for pick in group):
        return []
    return sorted(group, key=lambda pick: _aware(pick.match.kickoff_utc))


def _curate(db: Session, matches: list[Match], at=None) -> list[SlipPick]:
    """One best pick per match, all from the book that covers the most fixtures."""
    at = utc(at or now_utc())
    if not matches:
        return []
    forecasts = _forecast_map(db, [match.id for match in matches], at)
    collected: list[SlipPick] = []
    for match in matches:
        collected.extend(_picks_for_match(db, match, at, forecasts))
    return _choose_book(collected)


def _slip_out(
    slip_id: str, title: str, day_keys: list[str], picks: list[SlipPick]
) -> WeekendSlipOut | None:
    if len(picks) < MIN_LEGS:
        return None
    odds = [pick.odds for pick in picks]
    probs = [pick.model_p for pick in picks]
    combined = prod(odds)
    joint = prod(probs)
    if not isfinite(combined) or combined <= 1 or not 0 < joint <= 1:
        return None
    return WeekendSlipOut(
        id=slip_id,
        title=title,
        dayKeys=day_keys,
        book=picks[0].book,
        combinedOdds=round(combined, 4),
        combinedProbability=joint,
        probabilityAssumption=JOINT_ASSUMPTION,
        minimumProbability=MIN_P,
        status="open",
        note=NOTE,
        legs=[
            StakeDoubleLegOut(
                matchId=pick.match.id,
                label=_selection_label(pick.match, pick.market, pick.selection),
                selection=pick_name_from_label(
                    _selection_label(pick.match, pick.market, pick.selection)
                ),
                market=pick.market,
                book=pick.book,
                odds=pick.odds,
                modelP=pick.model_p,
                kickoffUtc=_iso_kickoff(pick.match.kickoff_utc),
            )
            for pick in picks
        ],
    )


def weekend_board(db: Session, time_zone: str, at=None) -> WeekendBoardOut:
    at = utc(at or now_utc())
    saturday, sunday = weekend_day_keys(time_zone, at)
    sat_matches = _scheduled_on_date(db, time_zone, saturday)
    sun_matches = _scheduled_on_date(db, time_zone, sunday)
    # One scan across both days so Saturday and Sunday share the same book when
    # possible; day slips then filter that book’s legs by kickoff date.
    both_picks = _curate(db, sat_matches + sun_matches, at)
    if both_picks:
        book = both_picks[0].book
        sat_picks = [pick for pick in both_picks if _local_day(pick.match, time_zone) == saturday]
        sun_picks = [pick for pick in both_picks if _local_day(pick.match, time_zone) == sunday]
    else:
        book = None
        sat_picks = []
        sun_picks = []
    # If the shared book leaves a day short, still try that day on its own book.
    if len(sat_picks) < MIN_LEGS:
        sat_picks = _curate(db, sat_matches, at)
    if len(sun_picks) < MIN_LEGS:
        sun_picks = _curate(db, sun_matches, at)
    # Both-days prefers the shared-book scan; fall back to concatenating day slips
    # only when they already share a book.
    if not both_picks and sat_picks and sun_picks and sat_picks[0].book == sun_picks[0].book:
        both_picks = sorted(
            sat_picks + sun_picks, key=lambda pick: _aware(pick.match.kickoff_utc)
        )
    elif both_picks and book and (
        (sat_picks and sat_picks[0].book != book)
        or (sun_picks and sun_picks[0].book != book)
    ):
        # Day fallbacks used a different book; rebuild both from the day slips when
        # they agree, otherwise keep the shared scan.
        if sat_picks and sun_picks and sat_picks[0].book == sun_picks[0].book:
            both_picks = sorted(
                sat_picks + sun_picks, key=lambda pick: _aware(pick.match.kickoff_utc)
            )
    return WeekendBoardOut(
        saturday=_slip_out("saturday", _day_title(saturday), [saturday], sat_picks),
        sunday=_slip_out("sunday", _day_title(sunday), [sunday], sun_picks),
        weekend=_slip_out(
            "weekend",
            f"{_day_title(saturday)} and {_day_title(sunday)}",
            [saturday, sunday],
            both_picks,
        ),
        note=NOTE,
    )
