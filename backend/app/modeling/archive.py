"""Import externally archived observations with explicit, original availability timestamps."""

import json
import math
from datetime import datetime, timedelta
from uuid import uuid4

from app.models import (
    Match,
    OddsSnapshot,
    ProviderFixture,
    QuoteEvidence,
    ResultObservation,
    StatObservation,
)
from app.services.evidence import now_utc, utc
from app.services.market_specs import parse_market


def import_archive(db, path):
    count = 0
    with open(path) as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            item = json.loads(line)
            match = db.get(Match, item["match_id"])
            at = utc(
                datetime.fromisoformat(item["available_at"].replace("Z", "+00:00"))
            )
            source = item.get("source", "").strip()
            if (
                not match
                or not source
                or at > now_utc()
                or item.get("period") != "regular_time"
            ):
                raise ValueError(
                    f"Invalid archive identity, period or timestamp on line {line_number}"
                )
            kind = item["kind"]
            if kind == "result":
                status = item["status"]
                h, a = item.get("home_score"), item.get("away_score")
                if status not in ("finished", "cancelled"):
                    raise ValueError(
                        "Only final result/cancellation archives are supported"
                    )
                if status == "finished" and (
                    at < utc(match.kickoff_utc) + timedelta(minutes=90)
                    or any(
                        not isinstance(v, int) or isinstance(v, bool) or v < 0
                        for v in (h, a)
                    )
                ):
                    raise ValueError(
                        "Invalid regulation-time score or result availability"
                    )
                db.add(
                    ResultObservation(
                        match_id=match.id,
                        available_at=at,
                        source=source,
                        status=status,
                        home_score=h,
                        away_score=a,
                        is_demo=False,
                    )
                )
            elif kind == "statistics":
                if item["team_id"] not in (
                    match.home_team_id,
                    match.away_team_id,
                ) or at < utc(match.kickoff_utc) + timedelta(minutes=90):
                    raise ValueError("Invalid team or statistics timestamp")
                values = item["values"]
                allowed = {"shots", "shots_on_target", "corners", "goal_kicks", "xg"}
                if (
                    not values
                    or not set(values) <= allowed
                    or any(
                        not isinstance(v, (int, float))
                        or isinstance(v, bool)
                        or not math.isfinite(v)
                        or v < 0
                        or (k != "xg" and int(v) != v)
                        for k, v in values.items()
                    )
                ):
                    raise ValueError("Invalid statistics; omit missing fields")
                db.add(
                    StatObservation(
                        match_id=match.id,
                        team_id=item["team_id"],
                        available_at=at,
                        source=source,
                        period="regular_time",
                        values=values,
                        is_demo=False,
                    )
                )
            elif kind == "odds":
                mapping = (
                    db.query(ProviderFixture)
                    .filter_by(
                        match_id=match.id,
                        provider="api-football",
                        fixture_id=str(item["fixture_id"]),
                    )
                    .first()
                )
                if not mapping:
                    raise ValueError(
                        "Odds archives require a verified provider fixture mapping"
                    )
                source_at = utc(
                    datetime.fromisoformat(
                        item["source_updated_at"].replace("Z", "+00:00")
                    )
                )
                if source_at > at or at >= utc(match.kickoff_utc):
                    raise ValueError("Invalid pre-match quote timestamp")
                batch = uuid4().hex
                for market, quotes in item["markets"].items():
                    spec = parse_market(market)
                    if not spec or set(quotes) != set(spec.outcomes):
                        raise ValueError(
                            "Archive must include complete supported markets"
                        )
                    for selection, odds in quotes.items():
                        if (
                            not isinstance(odds, (int, float))
                            or not math.isfinite(odds)
                            or odds <= 1
                        ):
                            raise ValueError("Invalid decimal quote")
                        quote = OddsSnapshot(
                            match_id=match.id,
                            market=market,
                            book=item["book"],
                            selection=selection,
                            odds=odds,
                            captured_at=at,
                        )
                        db.add(quote)
                        db.flush()
                        db.add(
                            QuoteEvidence(
                                quote_id=quote.id,
                                batch_id=batch,
                                source=source,
                                source_updated_at=source_at,
                                fixture_id=mapping.fixture_id,
                                period="regular_time",
                                is_demo=False,
                            )
                        )
            else:
                raise ValueError("Unknown archive kind")
            db.flush()
            count += 1
    db.commit()
    return count
