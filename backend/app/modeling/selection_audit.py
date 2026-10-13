"""Report every selection the campaign selector weighed for one day.

The picker keeps no record of what it rejected, so this reruns the same
screening over the stored forecasts and quotes and reports each outcome. Read
only: it never writes forecasts, quotes or legs.

    python -m app.modeling.selection_audit --day 2026-09-16 --json
"""

from __future__ import annotations

import argparse
import json
from itertools import combinations
from typing import Any

from app.services.campaigns import (
    MAX_ODDS,
    MIN_ODDS,
    MIN_P,
    _aware,
    _choose_slip,
    _joint_p,
    _match_ranked_picks,
    _scheduled_on_date,
    _lower_joint,
    _product,
    list_active_campaigns,
    local_day_key,
    today_key,
)
from app.services.evidence import now_utc
from app.services.market_specs import market_label
from app.services.poisson import latest_forecast
from app.services.quotes import latest_batches, screen_selection

# screen_selection returns a machine reason; these explain them in review terms.
REASONS = {
    "odds_outside_band": f"priced outside the {MIN_ODDS:.2f}–{MAX_ODDS:.2f} leg band",
    "below_probability_threshold": f"model probability under {MIN_P:.0%}",
    "not_prematch": "kick-off has passed or the match is not scheduled",
    "mismatched_evidence": "forecast and quote do not refer to the same market",
    "demo_data": "forecast is demo data",
    "stale_prediction": "forecast is older than the freshness window",
    "model_not_validated": "model is not marked validated",
    "insufficient_data": "not enough sample data behind the forecast",
    "stale_or_unverified_quote": "quote is not the latest verified price",
    "invalid_probability": "probability failed its finite/bounded check",
    "odds_too_long": "price is longer than the model supports (over 1.25 / raw p)",
    "book_disagreement": "bookmakers disagree by more than 12 points",
    "insufficient_value": "expected value below the minimum",
    "h2h_conflict": "head-to-head record contradicts this selection",
    "cheap_goals_over": "over sits a goal below the form total; a 1-1 already cashes it",
    "tight_goals_over": "season scoring and conceding do not clearly clear this over line",
    "mismatch_under_uncapped": "under is withheld; a strong side vs a weak one is not capped",
    "btts_no_difficult": "BTTS no is withheld; prefer wins, overs, corners and shots",
    "missing_forecast": "no stored forecast for this market",
}


def _rows(db, match) -> list[dict[str, Any]]:
    at = now_utc()
    batches = latest_batches(db, match.id, at)
    out: list[dict[str, Any]] = []
    for (book, market), quotes in batches.items():
        forecast = latest_forecast(db, match.id, market, at)
        for selection, quote in quotes.items():
            probability = forecast.calibrated.get(selection) if forecast else None
            if not forecast:
                reason = "missing_forecast"
            elif not MIN_ODDS <= quote.odds <= MAX_ODDS:
                reason = "odds_outside_band"
            else:
                reason = screen_selection(
                    match, forecast, selection, quote, batches, at, require_value=False
                )
                if not reason and (probability is None or probability < MIN_P):
                    reason = "below_probability_threshold"
            out.append(
                {
                    "market": market,
                    "selection": selection,
                    "label": market_label(market, selection),
                    "book": book,
                    "odds": quote.odds,
                    "probability": probability,
                    "lower": forecast.lower.get(selection) if forecast else None,
                    "considered": reason is None,
                    "reason": reason,
                    "reasonText": REASONS.get(reason, reason) if reason else None,
                }
            )
    return sorted(
        out,
        key=lambda row: (not row["considered"], -(row["probability"] or 0)),
    )


def _alternatives(groups, target: float, limit: int = 12) -> list[dict[str, Any]]:
    """Every valid slip for this target, ranked the way the picker ranks them."""
    pool = [pick for group in groups for pick in group]
    combos: list[dict[str, Any]] = []
    for book in sorted({pick.book for pick in pool}):
        options = [pick for pick in pool if pick.book == book]
        for size in (2, 3, 4):
            for combo in combinations(options, size):
                if len({pick.match.id for pick in combo}) != len(combo):
                    continue
                price = _product(combo)
                if not target - 1e-9 <= price <= target * 1.10 + 1e-9:
                    continue
                combos.append(
                    {
                        "book": book,
                        "combinedOdds": round(price, 4),
                        "jointLowerProbability": round(_lower_joint(combo), 4),
                        "jointProbability": round(_joint_p(combo), 4),
                        "legs": [
                            {
                                "matchId": pick.match.id,
                                "label": market_label(pick.market, pick.selection),
                                "odds": pick.odds,
                            }
                            for pick in combo
                        ],
                    }
                )
    # Review list only. The published slip stacks the most likely options
    # until the combined price reaches the target. A 1.50 slip stops at four
    # matches, a 2.00 slip at three, and a 3.00 slip at four.
    combos.sort(
        key=lambda item: (
            item["jointLowerProbability"],
            -abs(item["combinedOdds"] - target),
            -len(item["legs"]),
        ),
        reverse=True,
    )
    return combos[:limit]


def audit(db, day: str, time_zone: str) -> dict[str, Any]:
    matches = _scheduled_on_date(db, time_zone, day)
    fixtures = []
    groups = []
    for match in sorted(matches, key=lambda m: _aware(m.kickoff_utc)):
        rows = _rows(db, match)
        ranked = _match_ranked_picks(db, match)
        if ranked:
            groups.append(ranked)
        fixtures.append(
            {
                "matchId": match.id,
                "home": match.home_team.name,
                "away": match.away_team.name,
                "competition": match.competition.name,
                "kickoffUtc": _aware(match.kickoff_utc).isoformat(),
                "quotesSeen": len(rows),
                "considered": sum(1 for row in rows if row["considered"]),
                "options": rows,
            }
        )

    campaigns = []
    for campaign in list_active_campaigns(db):
        target = campaign.target_odds
        picked = _choose_slip(groups, target)
        campaigns.append(
            {
                "campaignId": campaign.id,
                "targetOdds": target,
                "combinedOdds": round(_product(picked), 4) if picked else None,
                "jointLowerProbability": round(_lower_joint(picked), 4) if picked else None,
                "legs": [
                    {
                        "matchId": pick.match.id,
                        "label": market_label(pick.market, pick.selection),
                        "book": pick.book,
                        "odds": pick.odds,
                        "probability": round(pick.model_p, 4),
                    }
                    for pick in picked
                ],
                "alternatives": _alternatives(groups, target),
            }
        )

    return {
        "day": day,
        "timeZone": time_zone,
        "fixtures": fixtures,
        "quotesSeen": sum(item["quotesSeen"] for item in fixtures),
        "consideredCount": sum(item["considered"] for item in fixtures),
        "campaigns": campaigns,
        "thresholds": {
            "minProbability": MIN_P,
            "minOdds": MIN_ODDS,
            "maxOdds": MAX_ODDS,
        },
    }


def main() -> None:
    from app.db import SessionLocal

    parser = argparse.ArgumentParser()
    parser.add_argument("--day", default=None, help="local day key, defaults to today")
    parser.add_argument("--time-zone", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        active = list_active_campaigns(db)
        zone = args.time_zone or (active[0].time_zone if active else None) or "UTC"
        day = args.day or today_key(zone)
        report = audit(db, day, zone)
        if args.json:
            print(json.dumps(report, indent=2))
            return
        print(f"{report['day']} ({zone}) · {report['quotesSeen']} priced selections seen "
              f"· {report['consideredCount']} passed screening")
        for fixture in report["fixtures"]:
            print(f"\n{fixture['home']} v {fixture['away']} · {fixture['competition']}")
            for row in fixture["options"]:
                mark = "KEPT " if row["considered"] else "drop "
                probability = f"{row['probability']:.0%}" if row["probability"] else "  — "
                note = "" if row["considered"] else f"  ({row['reasonText']})"
                print(f"  {mark}{row['label']:<34} {row['book']:<8} "
                      f"{row['odds']:>5.2f}  p={probability}{note}")
        for entry in report["campaigns"]:
            print(f"\nTarget {entry['targetOdds']:.2f} -> "
                  f"{entry['combinedOdds']} combined, joint lower p "
                  f"{entry['jointLowerProbability']}")
            for leg in entry["legs"]:
                print(f"  {leg['label']} · {leg['book']} · {leg['odds']:.2f}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
