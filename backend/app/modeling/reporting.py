from datetime import datetime, timedelta

from app.modeling.evaluation import probability_metrics, selection_metrics, wilson
from app.modeling.training import actual_outcome
from app.models import (
    Campaign,
    CampaignLeg,
    CampaignLegEvidence,
    Forecast,
    Match,
    ResultObservation,
    Settlement,
    StatObservation,
)
from app.services.evidence import now_utc, utc
from app.services.market_specs import parse_market
from app.services.quotes import latest_batches, market_consensus


def ledger_report(db, lead_minutes=60):
    """One frozen forecast per fixture/market at a fixed decision horizon."""
    groups = {}
    records = {}
    selection_records = []
    forecast_count = 0
    for forecast, match in (
        db.query(Forecast, Match)
        .join(Match, Match.id == Forecast.match_id)
        .filter(Forecast.is_demo.is_(False))
        .order_by(Forecast.generated_at, Forecast.id)
    ):
        kickoff = (
            utc(datetime.fromisoformat(forecast.evidence["kickoff_utc"]))
            if forecast.evidence.get("kickoff_utc")
            else utc(match.kickoff_utc)
        )
        decision = kickoff - timedelta(minutes=lead_minutes)
        if utc(forecast.generated_at) > decision or utc(forecast.data_cutoff) > utc(
            forecast.generated_at
        ):
            continue
        groups[(match.id, forecast.market)] = (forecast, match)
    for forecast, match in groups.values():
        result = (
            db.query(ResultObservation)
            .filter_by(match_id=match.id, is_demo=False)
            .order_by(
                ResultObservation.available_at.desc(), ResultObservation.id.desc()
            )
            .first()
        )
        if (
            not result
            or result.status != "finished"
            or utc(result.available_at) <= utc(forecast.generated_at)
        ):
            continue
        spec = parse_market(forecast.market)
        if not spec:
            continue
        home, away = result.home_score, result.away_score
        if spec.family not in ("goals", "1x2", "btts"):
            latest = {}
            for stat in (
                db.query(StatObservation)
                .filter_by(match_id=match.id, is_demo=False, period="regular_time")
                .order_by(StatObservation.available_at, StatObservation.id)
            ):
                latest[stat.team_id] = stat
            h = latest.get(match.home_team_id)
            a = latest.get(match.away_team_id)
            if not h or not a:
                continue
            home, away = h.values.get(spec.family), a.values.get(spec.family)
        if home is None or away is None:
            continue
        actual = actual_outcome(
            {"home_value": home, "away_value": away}, forecast.market
        )
        key = forecast.model_version + "/" + forecast.market
        records.setdefault(key, []).append(
            {
                "p": forecast.calibrated,
                "raw": forecast.raw,
                "market": forecast.market_probabilities,
                "actual": actual,
                "date": utc(match.kickoff_utc).isoformat(),
            }
        )
        forecast_count += 1
    metrics = {
        key: {
            "calibrated": probability_metrics(rows),
            "raw": probability_metrics([dict(r, p=r["raw"]) for r in rows]),
            "bookmaker": probability_metrics(
                [dict(r, p=r["market"]) for r in rows if r["market"]]
            ),
        }
        for key, rows in records.items()
    }
    for leg, evidence in db.query(CampaignLeg, CampaignLegEvidence).join(
        CampaignLegEvidence, CampaignLegEvidence.leg_id == CampaignLeg.id
    ):
        settlement = (
            db.query(Settlement)
            .filter_by(leg_id=leg.id)
            .order_by(Settlement.id.desc())
            .first()
        )
        if not settlement:
            continue
        closing = market_consensus(
            latest_batches(
                db, leg.match_id, utc(evidence.kickoff_utc) - timedelta(seconds=1)
            ),
            leg.market,
        )
        selection_records.append(
            {
                "date": utc(evidence.published_at).isoformat(),
                "return_multiplier": settlement.return_multiplier,
                "odds": leg.fair_odds,
                "closing_probability": closing.get(evidence.selection)
                if closing
                else None,
            }
        )
    daily = []
    campaigns = []
    for campaign in db.query(Campaign):
        days = {}
        for leg in campaign.legs:
            days.setdefault(leg.day_index, []).append(leg)
        settled_days = []
        for index, legs in days.items():
            if any(db.get(CampaignLegEvidence, l.id) is None for l in legs):
                continue
            settled = [
                db.query(Settlement)
                .filter_by(leg_id=l.id)
                .order_by(Settlement.id.desc())
                .first()
                for l in legs
            ]
            if any(s is None for s in settled):
                continue
            multiplier = 1.0
            for s in settled:
                multiplier *= s.return_multiplier
            date = min(
                utc(db.get(CampaignLegEvidence, l.id).published_at) for l in legs
            ).isoformat()
            daily.append({"date": date, "return_multiplier": multiplier, "odds": 1.0})
            settled_days.append(multiplier)
        if settled_days and (
            campaign.status in ("complete", "lost") or 0 in settled_days
        ):
            combined = 1.0
            for m in settled_days:
                combined *= m
            campaigns.append(
                {
                    "campaign": campaign.id,
                    "settled_days": len(settled_days),
                    "calendar_days": campaign.day_count,
                    "return_multiplier": combined,
                    "all_published_days_survived": combined > 0,
                }
            )
    return {
        "generated_at": now_utc().isoformat(),
        "campaign_record": campaign_record(db),
        "decision_lead_minutes": lead_minutes,
        "forecast_count": forecast_count,
        "models": metrics,
        "published_selections": selection_metrics(
            sorted(selection_records, key=lambda r: r["date"])
        ),
        "daily_slips": selection_metrics(sorted(daily, key=lambda r: r["date"])),
        "campaigns": campaigns,
        "limitations": [
            "Fixed-unit hypothetical returns at published quotes; no customer execution or stake records.",
            "No fabricated closing prices; missing closing quotes yield null CLV.",
            "Shared-model and cross-match dependence can remain; joint slip probabilities assume independence.",
        ],
    }


BINS = ((0.70, 0.75), (0.75, 0.80), (0.80, 0.85), (0.85, 0.90), (0.90, 1.01))


def campaign_record(db):
    """Settled published legs: hit rate per probability bin, tickets, and returns.

    Uses the latest settlement per leg and the price recorded at publication. Voids
    are excluded from leg hit rates and count as 1.0 in a ticket's return.
    """
    legs = []
    for leg, evidence in db.query(CampaignLeg, CampaignLegEvidence).join(
        CampaignLegEvidence, CampaignLegEvidence.leg_id == CampaignLeg.id
    ):
        settlement = (
            db.query(Settlement)
            .filter_by(leg_id=leg.id)
            .order_by(Settlement.id.desc())
            .first()
        )
        legs.append((leg, evidence, settlement))
    settled = [
        (leg, evidence, s)
        for leg, evidence, s in legs
        if s is not None and s.status in ("won", "lost")
    ]
    bins = []
    for low, high in BINS:
        rows = [(leg, s) for leg, _, s in settled if low <= leg.probability < high]
        hits = sum(1 for _, s in rows if s.status == "won")
        bins.append(
            {
                "bin": [low, min(high, 1.0)],
                "n": len(rows),
                "predicted": sum(leg.probability for leg, _ in rows) / len(rows)
                if rows
                else None,
                "observed": hits / len(rows) if rows else None,
                "observed_95_interval": wilson(hits, len(rows)),
            }
        )
    tickets = {}
    for leg, evidence, s in legs:
        tickets.setdefault((leg.campaign_id, leg.day_index), []).append((leg, evidence, s))
    resolved = []
    for (campaign_id, day_index), items in tickets.items():
        if any(s is None or s.status not in ("won", "lost", "void") for _, _, s in items):
            continue
        multiplier = 1.0
        predicted = 1.0
        for leg, _, s in items:
            multiplier *= s.return_multiplier
            if s.status != "void":
                predicted *= leg.probability
        resolved.append(
            {
                "campaign": campaign_id,
                "day_index": day_index,
                "legs": len(items),
                "won": multiplier > 0,
                "return_multiplier": multiplier,
                "predicted_independent": predicted,
                "date": min(utc(e.published_at) for _, e, _ in items).isoformat(),
            }
        )
    won = sum(1 for t in resolved if t["won"])
    return {
        "settled_legs": len(settled),
        "unsettled_legs": sum(1 for _, _, s in legs if s is None),
        "leg_hit_rate": sum(1 for _, _, s in settled if s.status == "won") / len(settled)
        if settled
        else None,
        "leg_predicted_mean": sum(leg.probability for leg, _, _ in settled) / len(settled)
        if settled
        else None,
        "leg_bins": bins,
        "tickets": len(resolved),
        "ticket_hit_rate": won / len(resolved) if resolved else None,
        "ticket_hit_rate_95_interval": wilson(won, len(resolved)),
        "ticket_predicted_mean": sum(t["predicted_independent"] for t in resolved)
        / len(resolved)
        if resolved
        else None,
        "ticket_return_per_unit": sum(t["return_multiplier"] for t in resolved)
        / len(resolved)
        - 1
        if resolved
        else None,
        "tickets_detail": sorted(resolved, key=lambda t: t["date"]),
        "note": "Hypothetical unit stakes at the published prices; no executed bets.",
    }
