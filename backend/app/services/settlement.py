"""Regulation-time settlement against recorded results, with append-only corrections."""

from app.models import (
    Campaign,
    CampaignLeg,
    CampaignLegEvidence,
    Match,
    ResultObservation,
    Settlement,
    StatObservation,
    StatisticsJob,
)
from app.services.evidence import now_utc, observe_result
from app.services.market_specs import parse_market


def outcome(market, selection, home, away):
    spec = parse_market(market)
    if not spec or selection not in spec.outcomes or home is None or away is None:
        return None
    if market == "1x2" or spec.scope == "most":
        actual = "home" if home > away else "away" if away > home else "draw"
    elif market == "btts":
        actual = "yes" if home > 0 and away > 0 else "no"
    else:
        total = (
            home
            if spec.scope == "home"
            else away
            if spec.scope == "away"
            else home + away
        )
        actual = "over" if total > spec.line else "under"
    return "won" if actual == selection else "lost"


def settle_campaigns(db):
    changed = 0
    pending_stats: set[str] = set()
    for leg, evidence in db.query(CampaignLeg, CampaignLegEvidence).join(
        CampaignLegEvidence, CampaignLeg.id == CampaignLegEvidence.leg_id
    ):
        match = leg.match or db.get(Match, leg.match_id)
        if match and match.status in ("finished", "cancelled"):
            observe_result(db, match)
        result = (
            db.query(ResultObservation)
            .filter_by(match_id=leg.match_id, is_demo=False)
            .order_by(
                ResultObservation.available_at.desc(), ResultObservation.id.desc()
            )
            .first()
        )
        if not result:
            continue
        # Postponements stay pending; cancellation void is the explicit policy v1 rule.
        status = "void" if result.status == "cancelled" else None
        source = {"result_id": result.id, "rule": "regulation-time-v1"}
        if result.status == "finished":
            spec = parse_market(leg.market)
            if not spec:
                continue
            home, away = result.home_score, result.away_score
            if spec.family not in ("1x2", "btts", "goals"):
                values = {}
                for stat in (
                    db.query(StatObservation)
                    .filter_by(
                        match_id=leg.match_id, is_demo=False, period="regular_time"
                    )
                    .order_by(StatObservation.available_at, StatObservation.id)
                ):
                    values[stat.team_id] = stat
                h = values.get(leg.match.home_team_id) if leg.match else None
                a = values.get(leg.match.away_team_id) if leg.match else None
                if not h or not a:
                    pending_stats.add(leg.match_id)
                    continue
                home, away = h.values.get(spec.family), a.values.get(spec.family)
                source["stat_ids"] = [h.id, a.id]
            status = outcome(leg.market, evidence.selection, home, away)
        if status is None:
            continue
        previous = (
            db.query(Settlement)
            .filter_by(leg_id=leg.id)
            .order_by(Settlement.id.desc())
            .first()
        )
        if previous and previous.status == status and previous.evidence == source:
            continue
        multiplier = (
            leg.fair_odds if status == "won" else 1.0 if status == "void" else 0.0
        )
        db.add(
            Settlement(
                leg_id=leg.id,
                settled_at=now_utc(),
                status=status,
                return_multiplier=multiplier,
                evidence=source,
            )
        )
        leg.status = status
        changed += 1
    if pending_stats:
        at = now_utc()
        for match_id in pending_stats:
            job = db.get(StatisticsJob, match_id)
            if job is None:
                db.add(
                    StatisticsJob(
                        match_id=match_id,
                        priority=0,
                        next_attempt=at,
                    )
                )
            elif job.priority > 0:
                job.priority = 0
                job.next_attempt = at
    db.flush()
    for campaign in db.query(Campaign).filter(
        Campaign.status.in_(["live", "open", "complete"])
    ):
        if any(leg.status == "lost" for leg in campaign.legs):
            campaign.status = "lost"
    db.flush()
    return changed
