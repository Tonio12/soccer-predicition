"""Head-to-head meetings from API-Football, used to temper goals-market picks."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.models import HeadToHeadSnapshot, IngestionAttempt, Match, ProviderFixture
from app.services.http_cache import cached_client
from app.services.apifootball import _headers
from app.services.evidence import now_utc, utc
from app.services.market_specs import parse_market

logger = logging.getLogger(__name__)

H2H_LAST = 5


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def api_team_ids(db: Session, match: Match) -> tuple[str, str] | None:
    mapping = (
        db.query(ProviderFixture)
        .filter_by(provider="api-football", match_id=match.id)
        .first()
    )
    if mapping:
        return mapping.home_id, mapping.away_id

    def team_api_id(team_id: str) -> str | None:
        rows = (
            db.query(Match, ProviderFixture)
            .join(ProviderFixture, ProviderFixture.match_id == Match.id)
            .filter(
                ProviderFixture.provider == "api-football",
                or_(Match.home_team_id == team_id, Match.away_team_id == team_id),
            )
            .order_by(Match.kickoff_utc.desc())
            .limit(30)
            .all()
        )
        for row, fixture in rows:
            if row.home_team_id == team_id:
                return fixture.home_id
            if row.away_team_id == team_id:
                return fixture.away_id
        return None

    home = team_api_id(match.home_team_id)
    away = team_api_id(match.away_team_id)
    if home and away and home != away:
        return home, away
    return None


def _parse_meeting(item: dict) -> dict | None:
    info = item.get("fixture") or {}
    teams = item.get("teams") or {}
    goals = item.get("goals") or {}
    league = item.get("league") or {}
    status = ((info.get("status") or {}).get("short") or "").upper()
    if status not in {"FT", "AET", "PEN"}:
        return None
    try:
        kickoff = datetime.fromisoformat(str(info["date"]).replace("Z", "+00:00"))
        home_goals = int(goals["home"])
        away_goals = int(goals["away"])
    except (KeyError, TypeError, ValueError):
        return None
    home = teams.get("home") or {}
    away = teams.get("away") or {}
    return {
        "fixtureId": str(info.get("id") or ""),
        "kickoffUtc": _iso(kickoff),
        "competition": league.get("name") or None,
        "homeName": home.get("name") or "Home",
        "awayName": away.get("name") or "Away",
        "homeApiId": str(home["id"]) if home.get("id") is not None else None,
        "awayApiId": str(away["id"]) if away.get("id") is not None else None,
        "homeGoals": home_goals,
        "awayGoals": away_goals,
        "totalGoals": home_goals + away_goals,
    }


def _local_meetings(
    db: Session, match: Match, limit: int = H2H_LAST, at: datetime | None = None
) -> list[dict]:
    at = utc(at or now_utc())
    rows = (
        db.query(Match)
        .filter(
            Match.status == "finished",
            Match.kickoff_utc < at,
            or_(
                and_(
                    Match.home_team_id == match.home_team_id,
                    Match.away_team_id == match.away_team_id,
                ),
                and_(
                    Match.home_team_id == match.away_team_id,
                    Match.away_team_id == match.home_team_id,
                ),
            ),
            Match.home_score.isnot(None),
            Match.away_score.isnot(None),
        )
        .order_by(Match.kickoff_utc.desc())
        .limit(limit)
        .all()
    )
    out = []
    for row in rows:
        home_goals = int(row.home_score)
        away_goals = int(row.away_score)
        out.append(
            {
                "fixtureId": row.id,
                "kickoffUtc": _iso(row.kickoff_utc),
                "competition": row.competition.name if row.competition else None,
                "homeName": row.home_team.name if row.home_team else row.home_team_id,
                "awayName": row.away_team.name if row.away_team else row.away_team_id,
                "homeTeamId": row.home_team_id,
                "awayTeamId": row.away_team_id,
                "homeGoals": home_goals,
                "awayGoals": away_goals,
                "totalGoals": home_goals + away_goals,
            }
        )
    return out


def _touch_attempt(db: Session, key: str, outcome: str) -> None:
    from sqlalchemy.exc import IntegrityError

    attempt = db.get(IngestionAttempt, key)
    if attempt is None:
        try:
            with db.begin_nested():
                db.add(
                    IngestionAttempt(key=key, attempted_at=now_utc(), outcome=outcome)
                )
        except IntegrityError:
            pass
        attempt = db.get(IngestionAttempt, key)
    if attempt is None:
        return
    attempt.attempted_at = now_utc()
    attempt.outcome = outcome
    db.flush()


def fetch_head_to_head(db: Session, match: Match, *, force: bool = False) -> HeadToHeadSnapshot | None:
    """Pull last meetings from API-Football; fall back to local finished H2H."""
    key = f"h2h:{match.id}"
    existing = db.get(HeadToHeadSnapshot, match.id)
    if (
        not force
        and existing
        and utc(existing.fetched_at)
        > now_utc() - timedelta(hours=settings.h2h_refresh_hours)
    ):
        return existing

    attempt = db.get(IngestionAttempt, key)
    if (
        not force
        and attempt
        and utc(attempt.attempted_at)
        > now_utc() - timedelta(hours=settings.h2h_refresh_hours)
        and attempt.outcome in {"request_failed", "unmapped"}
    ):
        return existing

    meetings: list[dict] = []
    source = "local"
    ids = api_team_ids(db, match)
    if ids and settings.api_football_key:
        try:
            with cached_client(
                db, base_url=settings.api_football_base, headers=_headers(), timeout=15
            ) as client:
                response = client.get(
                    "/fixtures/headtohead",
                    params={"h2h": f"{ids[0]}-{ids[1]}", "last": H2H_LAST},
                )
                response.raise_for_status()
                payload = response.json()
                rows = payload.get("response") if isinstance(payload, dict) else None
                if not isinstance(rows, list):
                    raise TypeError("invalid_h2h_response")
                for item in rows:
                    if not isinstance(item, dict):
                        continue
                    meeting = _parse_meeting(item)
                    if meeting:
                        meetings.append(meeting)
                meetings.sort(key=lambda row: row["kickoffUtc"], reverse=True)
                meetings = meetings[:H2H_LAST]
                source = "api-football"
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            logger.info("H2H fetch failed for %s: %s", match.id, exc)
            _touch_attempt(db, key, "request_failed")
            meetings = _local_meetings(db, match)
            source = "local"
        else:
            _touch_attempt(db, key, "stored" if meetings else "empty")
    else:
        meetings = _local_meetings(db, match)
        _touch_attempt(db, key, "unmapped" if not ids else "stored")

    if not meetings and not existing:
        meetings = _local_meetings(db, match)
        source = "local"

    if not meetings and existing:
        return existing

    row = existing or HeadToHeadSnapshot(match_id=match.id)
    if existing is None:
        db.add(row)
    row.fetched_at = now_utc()
    row.source = source
    row.home_api_id = ids[0] if ids else None
    row.away_api_id = ids[1] if ids else None
    row.meetings = meetings
    db.flush()
    return row


def sync_head_to_head(db: Session, matches: list[Match]) -> dict:
    written = 0
    stats_written = 0
    for match in matches:
        row = fetch_head_to_head(db, match)
        if row and row.meetings:
            written += 1
            stats_written += enrich_h2h_statistics(db, match)
    return {
        "fixtures": len(matches),
        "written": written,
        "statistics_meetings": stats_written,
    }


def enrich_h2h_statistics(db: Session, match: Match) -> int:
    """Budget-capped /fixtures/statistics pull for H2H meetings (corners/shots L3)."""
    from app.services.statistics_feed import parse_statistics

    row = db.get(HeadToHeadSnapshot, match.id)
    if not row or not row.meetings or not settings.api_football_key:
        return 0
    meetings = [dict(item) for item in row.meetings]
    pending = [
        item
        for item in meetings
        if item.get("fixtureId")
        and str(item["fixtureId"]).isdigit()
        and not (item.get("homeStats") and item.get("awayStats"))
    ]
    if not pending:
        return 0

    updated = 0
    limit = settings.h2h_statistics_request_limit
    try:
        with cached_client(
            db, base_url=settings.api_football_base, headers=_headers(), timeout=15
        ) as client:
            for item in pending[:limit]:
                try:
                    response = client.get(
                        "/fixtures/statistics",
                        params={"fixture": item["fixtureId"]},
                    )
                    response.raise_for_status()
                    payload = response.json()
                    teams = payload.get("response") if isinstance(payload, dict) else None
                    if not isinstance(teams, list) or len(teams) < 2:
                        continue
                    by_api = {}
                    for team_block in teams:
                        team = team_block.get("team") or {}
                        team_id = team.get("id")
                        if team_id is None:
                            continue
                        by_api[str(team_id)] = parse_statistics(
                            team_block.get("statistics") or []
                        )
                    home_id = item.get("homeApiId")
                    away_id = item.get("awayApiId")
                    if home_id not in by_api or away_id not in by_api:
                        continue
                    item["homeStats"] = by_api[home_id]
                    item["awayStats"] = by_api[away_id]
                    updated += 1
                except (httpx.HTTPError, ValueError, TypeError) as exc:
                    logger.info(
                        "H2H stats fetch failed for %s/%s: %s",
                        match.id,
                        item.get("fixtureId"),
                        exc,
                    )
                    break
    except httpx.HTTPError as exc:
        logger.info("H2H stats client failed for %s: %s", match.id, exc)
        return updated

    if updated:
        from sqlalchemy.orm.attributes import flag_modified

        row.meetings = meetings
        flag_modified(row, "meetings")
        row.fetched_at = now_utc()
        db.flush()
    return updated


def load_meetings(db: Session, match: Match, at: datetime | None = None) -> list[dict]:
    row = db.get(HeadToHeadSnapshot, match.id)
    if row and row.meetings:
        return list(row.meetings)
    return _local_meetings(db, match, at=at)


def fixture_context(db: Session, match: Match) -> dict:
    row = db.get(HeadToHeadSnapshot, match.id)
    ids = api_team_ids(db, match)
    return {
        "home_team_id": match.home_team_id,
        "away_team_id": match.away_team_id,
        "home_api_id": (row.home_api_id if row else None) or (ids[0] if ids else None),
        "away_api_id": (row.away_api_id if row else None) or (ids[1] if ids else None),
    }


def result_from_fixture_view(meeting: dict, context: dict | None) -> str | None:
    """Map a past meeting to home/draw/away for the upcoming fixture's teams."""
    home_goals = meeting.get("homeGoals")
    away_goals = meeting.get("awayGoals")
    if home_goals is None or away_goals is None:
        return None
    context = context or {}
    meeting_home = meeting.get("homeApiId") or meeting.get("homeTeamId")
    meeting_away = meeting.get("awayApiId") or meeting.get("awayTeamId")
    fixture_home = context.get("home_api_id") or context.get("home_team_id")
    fixture_away = context.get("away_api_id") or context.get("away_team_id")
    if not meeting_home or not meeting_away or not fixture_home or not fixture_away:
        return None

    if meeting_home == fixture_home and meeting_away == fixture_away:
        home_goals_view, away_goals_view = home_goals, away_goals
    elif meeting_home == fixture_away and meeting_away == fixture_home:
        home_goals_view, away_goals_view = away_goals, home_goals
    else:
        return None
    if home_goals_view > away_goals_view:
        return "home"
    if away_goals_view > home_goals_view:
        return "away"
    return "draw"


def h2h_supported_market(market: str) -> bool:
    """Scoreline-derived markets: match result, BTTS, and goal totals."""
    spec = parse_market(market)
    if not spec:
        return False
    if market in {"1x2", "btts"}:
        return True
    return spec.family == "goals" and spec.scope == "total" and spec.line is not None


def h2h_count_market(market: str) -> bool:
    spec = parse_market(market)
    return bool(
        spec
        and spec.family in {"corners", "shots", "shots_on_target", "saves", "offsides"}
        and spec.scope == "total"
        and spec.line is not None
    )


def _meeting_stat_total(meeting: dict, field: str) -> float | None:
    home_stats = meeting.get("homeStats") or {}
    away_stats = meeting.get("awayStats") or {}
    if field not in home_stats or field not in away_stats:
        return None
    try:
        return float(home_stats[field]) + float(away_stats[field])
    except (TypeError, ValueError):
        return None


def meeting_hits_selection(
    meeting: dict, market: str, selection: str, context: dict | None = None
) -> bool | None:
    spec = parse_market(market)
    if not spec:
        return None
    if market == "1x2":
        result = result_from_fixture_view(meeting, context)
        return None if result is None else result == selection
    if market == "btts":
        home = meeting.get("homeGoals")
        away = meeting.get("awayGoals")
        if home is None or away is None:
            return None
        both = home > 0 and away > 0
        return both if selection == "yes" else not both
    if spec.family == "goals" and spec.scope == "total" and spec.line is not None:
        home = meeting.get("homeGoals")
        away = meeting.get("awayGoals")
        if home is None or away is None:
            return None
        over = (home + away) > spec.line
        return over if selection == "over" else not over
    if (
        spec.family in {"corners", "shots", "shots_on_target", "saves", "offsides"}
        and spec.scope == "total"
        and spec.line is not None
    ):
        total = _meeting_stat_total(meeting, spec.family)
        if total is None:
            return None
        over = total > spec.line
        return over if selection == "over" else not over
    return None


def recent_meetings(meetings: list[dict], at: datetime | None = None) -> list[dict]:
    """Drop meetings too old to describe the current teams.

    Barcelona v Racing Santander is the motivating case: Racing spent over a
    decade outside the division, so four of its five stored meetings are from
    2010–2012 and say nothing about how these squads score now.
    """
    at = utc(at or now_utc())
    cutoff = at - timedelta(days=settings.h2h_max_age_days)
    fresh = []
    for meeting in meetings:
        raw = meeting.get("kickoffUtc")
        if not raw:
            continue
        try:
            kickoff = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        # A meeting after the decision time is not evidence for it.
        if cutoff <= utc(kickoff) < at:
            fresh.append(meeting)
    return fresh


def smoothed_rates(rates: dict[str, float], usable: int) -> dict[str, float]:
    """Laplace-smooth observed frequencies before they are used as a prior.

    Five unanimous meetings are strong evidence, not proof. Without this a
    5-from-5 record produces a prior of exactly 1.0, and the blend below can
    then report a certainty the sample cannot support.
    """
    outcomes = len(rates)
    if usable <= 0 or outcomes == 0:
        return dict(rates)
    return {
        key: (value * usable + 1.0) / (usable + outcomes) for key, value in rates.items()
    }


def empirical_rates(
    meetings: list[dict],
    market: str,
    context: dict | None = None,
    at: datetime | None = None,
) -> tuple[dict[str, float], int] | None:
    if not h2h_supported_market(market) and not h2h_count_market(market):
        return None
    spec = parse_market(market)
    if not spec:
        return None
    outcomes = list(spec.outcomes)
    counts = {key: 0 for key in outcomes}
    usable = 0
    for meeting in recent_meetings(meetings, at)[:H2H_LAST]:
        counted = False
        for selection in outcomes:
            hit = meeting_hits_selection(meeting, market, selection, context)
            if hit is None:
                continue
            if hit:
                counts[selection] += 1
                counted = True
                break
        if counted:
            usable += 1
    # Two recent meetings are enough to move the probability. A conflicting
    # pick is still withheld only when the larger conflict sample is present.
    if usable < 2:
        return None
    return {key: counts[key] / usable for key in outcomes}, usable


def conflicting_selection(
    meetings: list[dict],
    market: str,
    selection: str,
    context: dict | None = None,
    at: datetime | None = None,
) -> dict | None:
    """Flag picks that fight a clear recent H2H pattern."""
    rates = empirical_rates(meetings, market, context, at)
    if not rates:
        return None
    probs, usable = rates
    opposite = None
    if selection in {"over", "yes"}:
        opposite = "under" if selection == "over" else "no"
    elif selection in {"under", "no"}:
        opposite = "over" if selection == "under" else "yes"
    elif market == "1x2":
        dominant = max(probs, key=probs.get)
        hits = round(probs[dominant] * usable)
        if (
            dominant != selection
            and usable >= settings.h2h_conflict_min_meetings
            and hits >= settings.h2h_conflict_min_hits
            and probs[dominant] + 1e-9 >= settings.h2h_conflict_min_rate
        ):
            return {
                "selection": selection,
                "opposite": dominant,
                "oppositeHits": hits,
                "meetings": usable,
                "oppositeRate": probs[dominant],
            }
        return None
    if opposite is None:
        return None
    hits = round(probs[opposite] * usable)
    rate = probs[opposite]
    if (
        usable >= settings.h2h_conflict_min_meetings
        and hits >= settings.h2h_conflict_min_hits
        and rate + 1e-9 >= settings.h2h_conflict_min_rate
    ):
        return {
            "selection": selection,
            "opposite": opposite,
            "oppositeHits": hits,
            "meetings": usable,
            "oppositeRate": rate,
        }
    return None


def blend_probabilities(
    model_probs: dict[str, float],
    meetings: list[dict],
    market: str,
    context: dict | None = None,
    max_weight: float | None = None,
    at: datetime | None = None,
    scale: float | None = None,
) -> tuple[dict[str, float], dict | None]:
    """Shrink model probabilities toward recent H2H frequencies.

    The meetings are a residual on top of the team sample, so they move a
    probability by a bounded weight and never replace it. A selection that
    fights the record is reported through `conflict`, which the selection gate
    uses to withhold it — the probability itself stays honest rather than being
    pinned to the H2H frequency.
    """
    rates = empirical_rates(meetings, market, context, at)
    if not rates:
        return dict(model_probs), None
    h2h_probs, usable = rates
    # `scale` is a weight fitted on held-out fixtures; without one the hand-set cap applies.
    if scale is not None:
        weight = max(0.0, min(1.0, scale * usable / (usable + 3.0)))
    else:
        cap = settings.h2h_blend_max_weight if max_weight is None else max_weight
        weight = min(cap, usable / (usable + 3.0))
    tip = max(model_probs, key=model_probs.get)
    conflict = conflicting_selection(meetings, market, tip, context, at)
    prior_probs = smoothed_rates(h2h_probs, usable)

    blended = {}
    for key, value in model_probs.items():
        prior = prior_probs.get(key, 1.0 / len(model_probs))
        blended[key] = (1.0 - weight) * value + weight * prior

    total = sum(blended.values())
    if total <= 0:
        return dict(model_probs), conflict
    normalized = {key: value / total for key, value in blended.items()}
    evidence = {
        "meetings": usable,
        "weight": round(weight, 3),
        "rates": {key: round(value, 3) for key, value in h2h_probs.items()},
        "blendRates": {key: round(value, 3) for key, value in prior_probs.items()},
        "windowDays": settings.h2h_max_age_days,
        "conflict": conflict,
    }
    return normalized, evidence
