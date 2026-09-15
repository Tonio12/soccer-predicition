"""Regulation-time settlement against recorded results, with append-only corrections."""

from app.models import (
    Campaign,
    CampaignLeg,
    CampaignLegEvidence,
    ResultObservation,
    Settlement,
    StatObservation,
)
from app.services.evidence import now_utc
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
    for leg, evidence in db.query(CampaignLeg, CampaignLegEvidence).join(
        CampaignLegEvidence, CampaignLeg.id == CampaignLegEvidence.leg_id
    ):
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
                h = values.get(leg.match.home_team_id)
                a = values.get(leg.match.away_team_id)
                if not h or not a:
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
    db.flush()
    for campaign in db.query(Campaign).filter(
        Campaign.status.in_(["live", "open", "complete"])
    ):
        if any(leg.status == "lost" for leg in campaign.legs):
            campaign.status = "lost"
    db.flush()
    return changed
