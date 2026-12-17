import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, aliased, joinedload, selectinload

from app.config import settings
from app.modeling.team_context import public_snapshot
from app.modeling.training import DEFAULT_MARKETS
from app.models import (
    LIVE_PROVIDERS,
    BoycottLog,
    Forecast,
    MarketSelection,
    Match,
    MatchStat,
    StatObservation,
)
from app.schemas import (
    BookmakerOddsOut,
    CandidateOut,
    CompetitionRef,
    EvidenceCoverageOut,
    EvidenceLayersOut,
    EvidenceSideOut,
    FormItemOut,
    HeadlinePickOut,
    HeadToHeadMeetingOut,
    HeadToHeadOut,
    MarketOut,
    MatchBundleOut,
    MatchOut,
    PredictionOut,
    Probabilities,
    SameGameBuilderOut,
    SameGameLegOut,
    SampleProjectionOut,
    Score,
    StatRowOut,
    TeamRef,
)
from app.services.evidence import now_utc
from app.services.favorite_win import consistent_favorite_side
from app.services.market_specs import (
    is_pro_market,
    is_team_corners_win,
    market_label,
    parse_market,
)
from app.services.poisson import latest_forecast
from app.services.quotes import latest_batches, screen_selection
from app.services.selection_preference import preference_sort_key

PROJECTION_FAMILIES = (
    ("goals", "Goals"),
    ("corners", "Corners"),
    ("shots", "Shots"),
    ("shots_on_target", "Shots on target"),
    ("saves", "Saves"),
    ("offsides", "Offsides"),
)

FINISHED = "finished"


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _bookmaker_odds(match: Match, batches: dict) -> BookmakerOddsOut | None:
    if match.status != "scheduled":
        return None
    for (book, market), quotes in batches.items():
        if market == "1x2":
            return BookmakerOddsOut(
                book=book,
                home=quotes["home"].odds,
                draw=quotes["draw"].odds,
                away=quotes["away"].odds,
            )
    return None


def _form(db: Session, team_id: str, before: datetime) -> list[FormItemOut]:
    rows = (
        db.query(Match)
        .filter(Match.status == FINISHED, Match.kickoff_utc < before)
        .filter((Match.home_team_id == team_id) | (Match.away_team_id == team_id))
        .order_by(Match.kickoff_utc.desc())
        .limit(5)
        .all()
    )
    items: list[FormItemOut] = []
    for match in reversed(rows):
        home = match.home_team
        away = match.away_team
        if match.home_team_id == team_id:
            opponent = away.name if away else match.away_team_id
            gf, ga = match.home_score, match.away_score
        else:
            opponent = home.name if home else match.home_team_id
            gf, ga = match.away_score, match.home_score
        if gf is None or ga is None:
            continue
        result = "W" if gf > ga else "D" if gf == ga else "L"
        items.append(
            FormItemOut(
                id=f"{match.id}-{team_id}",
                opponent=opponent,
                dateUtc=_iso(match.kickoff_utc),
                result=result,
                score={"for": gf, "against": ga},
            )
        )
    return items


def _avg_stat(db: Session, team_id: str, before: datetime, field: str) -> float | None:
    rows = (
        db.query(MatchStat)
        .join(Match, Match.id == MatchStat.match_id)
        .filter(
            MatchStat.team_id == team_id,
            Match.kickoff_utc < before,
            Match.status == FINISHED,
        )
        .order_by(Match.kickoff_utc.desc())
        .limit(5)
        .all()
    )
    values = [getattr(row, field) for row in rows if getattr(row, field) is not None]
    if not values:
        return None
    return round(sum(values) / len(values), 1)


def _goal_avg(
    db: Session, team_id: str, before: datetime, scored: bool
) -> float | None:
    rows = (
        db.query(Match)
        .filter(Match.status == FINISHED, Match.kickoff_utc < before)
        .filter((Match.home_team_id == team_id) | (Match.away_team_id == team_id))
        .order_by(Match.kickoff_utc.desc())
        .limit(5)
        .all()
    )
    totals = []
    for match in rows:
        if match.home_score is None or match.away_score is None:
            continue
        if match.home_team_id == team_id:
            totals.append(match.home_score if scored else match.away_score)
        else:
            totals.append(match.away_score if scored else match.home_score)
    if not totals:
        return None
    return round(sum(totals) / len(totals), 2)


PREFERRED_BOOKS = ("Bet365", "1xBet")


def selection_title(match: Match, market: str, selection: str) -> str:
    if market == "1x2" and selection == "home" and match.home_team:
        return f"{match.home_team.name} win"
    if market == "1x2" and selection == "away" and match.away_team:
        return f"{match.away_team.name} win"
    if market == "corners_most" and selection == "home" and match.home_team:
        return f"{match.home_team.name} to win corners"
    if market == "corners_most" and selection == "away" and match.away_team:
        return f"{match.away_team.name} to win corners"
    return market_label(market, selection)


CANDIDATE_REASONS = {
    "odds_too_long": "Withheld because market odds were unusually long versus the model.",
    "book_disagreement": "Withheld because bookmakers disagreed too widely.",
    "insufficient_data": "Withheld because recent team samples are too thin.",
    "model_not_validated": "Withheld: not enough past results to trust this market yet.",
    "stale_prediction": "Withheld because the forecast is stale.",
    "insufficient_value": "Withheld because the conservative expected value is not positive.",
    "demo_data": "Withheld because this is labeled demo data.",
    "invalid_probability": "Withheld because the probability is not usable.",
    "stale_or_unverified_quote": "Withheld because the quote could not be verified.",
    "not_prematch": "Withheld because the match is no longer pre-match.",
    "mismatched_evidence": "Withheld because forecast and quote evidence do not match.",
    "h2h_conflict": "Withheld because recent head-to-head results conflict with this selection.",
    "cheap_goals_over": "Withheld because this over line is a goal below the form total. 1-1 already cashes Over 1.5.",
    "tight_goals_over": "Withheld because season scoring and conceding do not clearly clear this over line.",
    "mismatch_under_uncapped": "Withheld because a strong side against a much weaker one is not capped; back the favorite rather than the under.",
    "btts_no_difficult": "Withheld because BTTS no is a hard call; weak attacks still score and we prefer wins, overs, corners and shots.",
}
STAT_FIELDS = (
    ("shots", "Shots", None),
    ("shots_on_target", "Shots on target", None),
    ("corners", "Corners", None),
    ("saves", "Saves", None),
    ("offsides", "Offsides", None),
    ("possession", "Possession", "%"),
    ("xg", "Expected goals", None),
    ("yellow_cards", "Yellow cards", None),
)
CANONICAL_MARKETS = {
    market
    for markets in DEFAULT_MARKETS.values()
    for market in markets
    if market != "1x2"
}
HEADLINE_MARKETS = {"1x2", *CANONICAL_MARKETS}


def model_percent(probability: float) -> int:
    if probability <= 0:
        return 0
    if probability >= 1:
        return 100
    return min(99, max(1, round(probability * 100)))


def _obs_avg(db: Session, team_id: str, before: datetime, field: str) -> float | None:
    rows = (
        db.query(StatObservation)
        .join(Match, Match.id == StatObservation.match_id)
        .filter(
            StatObservation.team_id == team_id,
            StatObservation.is_demo.is_(False),
            StatObservation.period == "regular_time",
            Match.kickoff_utc < before,
            Match.status == FINISHED,
        )
        .order_by(Match.kickoff_utc.desc(), StatObservation.id.desc())
        .limit(40)
        .all()
    )
    latest = {}
    for row in rows:
        latest.setdefault(row.match_id, row)
    values = []
    for row in latest.values():
        value = (row.values or {}).get(field)
        if value is None:
            continue
        values.append(value)
        if len(values) >= 5:
            break
    if not values:
        return None
    mean = sum(values) / len(values)
    if field in {"possession", "pass_accuracy"}:
        return round(mean * 100, 1)
    return round(mean, 2 if field == "xg" else 1)


def _coverage_out(db: Session, match: Match) -> EvidenceCoverageOut | None:
    forecast = latest_forecast(db, match.id, "1x2")
    snapshot = (forecast.evidence or {}).get("feature_coverage") if forecast else None
    payload = None
    if snapshot:
        payload = public_snapshot(
            {
                "coverage": snapshot,
                "mode": (forecast.evidence or {}).get("coverage_mode")
                or "fixture_sample",
                "cutoff": (forecast.evidence or {}).get("kickoff_utc"),
            }
        )
    elif match.status == "scheduled":
        from app.modeling.data import match_sample

        sample = match_sample(
            db, match, now_utc(), "goals", demo=match.provider == "bootstrap"
        )
        payload = public_snapshot(
            {
                "coverage": sample["coverage"],
                "mode": sample["mode"],
                "cutoff": now_utc().isoformat(),
            }
        )
    if not payload:
        return None
    return EvidenceCoverageOut(
        mode=payload["mode"],
        cutoff=payload["cutoff"],
        home=EvidenceSideOut(**payload["home"]),
        away=EvidenceSideOut(**payload["away"]),
    )


def _team_sample_rate(rows, weights, team_id: str) -> tuple[float, int] | None:
    """Simple average of what this team produced in the fixture sample (all venues)."""
    items = []
    for row, weight in zip(rows, weights):
        if weight <= 0:
            continue
        if row["home"] == team_id:
            items.append((float(row["home_value"]), float(weight)))
        elif row["away"] == team_id:
            items.append((float(row["away_value"]), float(weight)))
    if not items:
        return None
    total_w = sum(weight for _, weight in items)
    if total_w <= 0:
        return None
    mean = sum(value * weight for value, weight in items) / total_w
    return mean, len(items)


def _sample_projections(db: Session, match: Match) -> list[SampleProjectionOut]:
    """Readable per-team rates from this fixture sample (not matchup-adjusted).

    Market forecasts still use the venue/opponent baseline. Key Evidence shows what
    each team has actually averaged in the sample, so a high-shot side stays high.
    """
    from app.modeling.core import weights
    from app.modeling.data import match_sample

    at = now_utc()
    demo = match.provider == "bootstrap"
    out: list[SampleProjectionOut] = []
    for family, label in PROJECTION_FAMILIES:
        sample = match_sample(db, match, at, family, demo=demo)
        rows = sample.get("rows") or []
        if not rows:
            continue
        w = weights(rows, at, settings.prediction_half_life_days)
        home = _team_sample_rate(rows, w, match.home_team_id)
        away = _team_sample_rate(rows, w, match.away_team_id)
        if home is None or away is None:
            continue
        out.append(
            SampleProjectionOut(
                id=family,
                label=label,
                home=round(home[0], 2),
                away=round(away[0], 2),
                sampleMatches=home[1] + away[1],
            )
        )
    return out


def _head_to_head_out(db: Session, match: Match) -> HeadToHeadOut | None:
    from app.models import HeadToHeadSnapshot
    from app.services.h2h import H2H_LAST, load_meetings, meeting_hits_selection

    row = db.get(HeadToHeadSnapshot, match.id)
    meetings = load_meetings(db, match)
    if not meetings and not row:
        return None
    under_hits = 0
    used = 0
    for meeting in meetings[:H2H_LAST]:
        hit = meeting_hits_selection(meeting, "goals_ou_1.5", "under")
        if hit is None:
            continue
        used += 1
        if hit:
            under_hits += 1
    return HeadToHeadOut(
        source=row.source if row else "local",
        meetings=[
            HeadToHeadMeetingOut(
                fixtureId=item.get("fixtureId"),
                kickoffUtc=item["kickoffUtc"],
                competition=item.get("competition"),
                homeName=item["homeName"],
                awayName=item["awayName"],
                homeGoals=int(item["homeGoals"]),
                awayGoals=int(item["awayGoals"]),
                totalGoals=int(item["totalGoals"]),
            )
            for item in meetings[:H2H_LAST]
        ],
        under15Hits=under_hits if used else None,
        meetingsUsed=used or None,
    )


def _evidence_layers_out(db: Session, match: Match) -> EvidenceLayersOut | None:
    for market in ("1x2", "goals_ou_2.5", "goals_ou_1.5", "btts"):
        forecast = latest_forecast(db, match.id, market)
        if not forecast:
            continue
        layers = (forecast.evidence or {}).get("layers")
        if not isinstance(layers, dict):
            continue
        support = layers.get("support") or {}
        h2h = layers.get("h2h") or {}
        form = layers.get("form") or {}
        gates = layers.get("gates") or {}
        baseline = layers.get("baseline") or {}
        parts = []
        sw = support.get("weight") if support.get("applied") else None
        hw = h2h.get("weight") if h2h.get("applied") else None
        if form.get("applied"):
            weights = form.get("weights") or {}
            parts.append(
                "form "
                + ", ".join(f"{name} {value:g}" for name, value in weights.items())
            )
        elif sw:
            parts.append(f"support weight {sw:g}")
        elif support.get("skipped"):
            parts.append(f"support skipped ({support['skipped']})")
        if hw:
            parts.append(f"H2H weight {hw:g}")
        elif h2h.get("skipped"):
            parts.append(f"H2H skipped ({h2h['skipped']})")
        conflict = gates.get("h2hConflictSelection")
        if conflict:
            parts.append(f"withheld tip {conflict}")
        return EvidenceLayersOut(
            summary=" · ".join(parts) if parts else "Baseline only",
            supportWeight=float(sw) if sw is not None else None,
            h2hWeight=float(hw) if hw is not None else None,
            supportSkipped=support.get("skipped"),
            h2hSkipped=h2h.get("skipped"),
            h2hConflict=conflict,
            baselineTip=baseline.get("tip"),
        )
    return None


def _latest_forecasts(db: Session, match_id: str):
    # The ledger keeps every forecast ever written, so rank in the database rather
    # than loading a fixture's whole history to pick one row per market.
    ranked = (
        db.query(
            Forecast,
            func.row_number()
            .over(
                partition_by=Forecast.market,
                order_by=(Forecast.generated_at.desc(), Forecast.id.desc()),
            )
            .label("rank"),
        )
        .filter(Forecast.match_id == match_id, Forecast.generated_at <= now_utc())
        .subquery()
    )
    newest = aliased(Forecast, ranked)
    return {
        row.market: row
        for row in db.query(newest).filter(ranked.c.rank == 1).all()
    }


def _selection_candidates(
    db: Session, match: Match, markets: set[str], at, batches: dict
) -> list[CandidateOut]:
    published = {
        (row.market, row.side)
        for row in db.query(MarketSelection).filter(
            MarketSelection.match_id == match.id,
            MarketSelection.published.is_(True),
        )
    }
    forecasts = _latest_forecasts(db, match.id)
    favorite = consistent_favorite_side(
        db,
        match,
        (forecasts.get("1x2").calibrated if forecasts.get("1x2") else None),
        at,
    )
    out = []
    for market, forecast in forecasts.items():
        spec = parse_market(market)
        if not spec or market not in markets or not forecast.calibrated:
            continue
        selection = max(forecast.calibrated, key=forecast.calibrated.get)
        if market == "1x2" and favorite in {"home", "away"}:
            selection = favorite
        probability = forecast.calibrated[selection]
        if probability is None or not math.isfinite(probability):
            continue
        quotes_by_book = {
            book: quotes
            for (book, name), quotes in batches.items()
            if name == market
        }
        book = next(
            (name for name in PREFERRED_BOOKS if name in quotes_by_book),
            next(iter(quotes_by_book), None),
        )
        quotes = quotes_by_book.get(book) if book else None
        quote = quotes.get(selection) if quotes else None
        status = "unpriced"
        reason = None
        odds = quote.odds if quote is not None else None
        if forecast.evidence.get("h2h_conflict_selection") == selection:
            status = "withheld"
            reason = CANDIDATE_REASONS["h2h_conflict"]
        elif quote is not None:
            withheld = screen_selection(
                match, forecast, selection, quote, batches, at, require_value=False
            )
            if withheld:
                status = "withheld"
                reason = CANDIDATE_REASONS.get(withheld, withheld.replace("_", " "))
            else:
                status = "priced"
        if (market, selection) in published:
            status = "published"
            reason = None
        basis = forecast.evidence.get("basis", "model_only")
        chance = (
            "implied by the bookmaker price"
            if basis == "market"
            else "implied by the bookmaker price, adjusted by our model"
            if basis == "market+model"
            else "model probability"
        )
        out.append(
            CandidateOut(
                market=market,
                family=spec.family,
                selection=selection,
                label=f"{selection_title(match, market, selection)} · {model_percent(probability)}% {chance}",
                probability=probability,
                quotedOdds=odds,
                book=book,
                status=status,
                reason=reason,
                isProMarket=is_pro_market(market),
                validated=bool(forecast.evidence.get("validated", False)),
                basis=basis,
            )
        )
    out.sort(
        key=lambda item: (
            item.status in {"priced", "published"},
            *preference_sort_key(
                item.market,
                item.selection,
                item.probability,
                favorite,
                item.quotedOdds,
            ),
        ),
        reverse=True,
    )
    return out


def _candidates(db: Session, match: Match, at, batches: dict) -> list[CandidateOut]:
    return _selection_candidates(db, match, CANONICAL_MARKETS, at, batches)[:12]


def _headline_pick(db: Session, match: Match, at, batches: dict) -> HeadlinePickOut | None:
    """Priced favourite win when that side is clear and winning; otherwise highest %."""
    priced = [
        item
        for item in _selection_candidates(db, match, HEADLINE_MARKETS, at, batches)
        if item.status in {"priced", "published"}
    ]
    if not priced:
        return None
    best = priced[0]
    return HeadlinePickOut(
        market=best.market,
        family=best.family,
        selection=best.selection,
        label=best.label,
        probability=best.probability,
        quotedOdds=best.quotedOdds,
        book=best.book,
        isProMarket=best.isProMarket,
        validated=best.validated,
        basis=best.basis,
    )


SAME_GAME_NOTE = (
    "Same-match builder from one book. These legs are not independent. "
    "Model estimates, not a guarantee, and not a daily campaign combination."
)


def same_game_builder(match: Match, candidates: list[CandidateOut]) -> SameGameBuilderOut | None:
    """Win + team to win corners from the same book. Never mix books or invent a price."""
    priced = [
        item
        for item in candidates
        if item.status in {"priced", "published"}
        and item.book
        and item.quotedOdds is not None
        and item.quotedOdds > 1
        and math.isfinite(item.quotedOdds)
        and math.isfinite(item.probability)
    ]
    wins = [
        item
        for item in priced
        if item.market == "1x2" and item.selection in {"home", "away"}
    ]
    corners = [item for item in priced if is_team_corners_win(item.market, item.selection)]
    if not wins or not corners:
        return None
    win = wins[0]
    corner = next(
        (
            item
            for item in corners
            if item.selection == win.selection and item.book == win.book
        ),
        None,
    )
    if corner is None:
        return None
    combined = win.quotedOdds * corner.quotedOdds
    joint = win.probability * corner.probability
    if not math.isfinite(combined) or combined <= 1 or not 0 < joint <= 1:
        return None
    win_name = win.label.split(" · ")[0].strip()
    corner_name = corner.label.split(" · ")[0].strip()
    return SameGameBuilderOut(
        label=f"{win_name} + {corner_name} · {model_percent(joint)}% model probability",
        probability=joint,
        quotedOdds=round(combined, 4),
        book=win.book,
        note=SAME_GAME_NOTE,
        legs=[
            SameGameLegOut(
                market=win.market,
                selection=win.selection,
                label=win_name,
                probability=win.probability,
                quotedOdds=win.quotedOdds,
                book=win.book,
            ),
            SameGameLegOut(
                market=corner.market,
                selection=corner.selection,
                label=corner_name,
                probability=corner.probability,
                quotedOdds=corner.quotedOdds,
                book=corner.book,
            ),
        ],
    )


def assemble_bundle(db: Session, match: Match, compact: bool = False) -> MatchBundleOut:
    # One batch read per fixture: every helper below works from the same prices.
    at = now_utc()
    batches = latest_batches(db, match.id, at)
    home = match.home_team
    away = match.away_team
    competition = match.competition
    score = (
        Score(home=match.home_score, away=match.away_score)
        if match.home_score is not None and match.away_score is not None
        else None
    )
    prediction_row = match.prediction
    prediction = None
    invalid = False
    if prediction_row:
        total = prediction_row.home + prediction_row.draw + prediction_row.away
        invalid = abs(total - 1) > 0.01 or not all(
            math.isfinite(v) and 0 <= v <= 1
            for v in (prediction_row.home, prediction_row.draw, prediction_row.away)
        )
        if not invalid:
            prediction = PredictionOut(
                matchId=match.id,
                probabilities=Probabilities(
                    home=prediction_row.home,
                    draw=prediction_row.draw,
                    away=prediction_row.away,
                ),
                predictedOutcome=prediction_row.predicted_outcome,
                generatedAt=_iso(prediction_row.generated_at),
                modelVersion=prediction_row.model_version,
                factors=prediction_row.factors or [],
                isDemo=prediction_row.is_demo,
            )

    frozen = latest_forecast(db, match.id, "1x2")
    if prediction and frozen:
        prediction.forecastId = frozen.id
        prediction.basis = frozen.evidence.get("basis", "model_only")
        prediction.rawProbabilities = frozen.raw
        prediction.marketProbabilities = frozen.market_probabilities
        prediction.dataCutoff = _iso(frozen.data_cutoff)
        prediction.validated = frozen.evidence.get("validated", False)
        prediction.featureCoverage = frozen.evidence.get("feature_coverage")
        prediction.evaluationMode = frozen.evidence.get("evaluation_mode", "baseline")
    before = match.kickoff_utc
    stats: list[StatRowOut] = []
    markets: list[MarketOut] = []
    home_form: list[FormItemOut] = []
    away_form: list[FormItemOut] = []
    coverage = None
    projections: list[SampleProjectionOut] = []
    head_to_head = None
    evidence_layers = None
    candidates: list[CandidateOut] = []
    headline = _headline_pick(db, match, at, batches)

    if not compact:
        stats = [
            StatRowOut(
                id="gf",
                label="Goals scored",
                period="Last 5 completed matches",
                home=_goal_avg(db, match.home_team_id, before, True),
                away=_goal_avg(db, match.away_team_id, before, True),
            ),
            StatRowOut(
                id="ga",
                label="Goals conceded",
                period="Last 5 completed matches",
                home=_goal_avg(db, match.home_team_id, before, False),
                away=_goal_avg(db, match.away_team_id, before, False),
            ),
        ]
        for field, label, unit in STAT_FIELDS:
            home_value = _obs_avg(db, match.home_team_id, before, field)
            away_value = _obs_avg(db, match.away_team_id, before, field)
            if home_value is None and field in (
                "shots",
                "shots_on_target",
                "corners",
                "saves",
                "offsides",
            ):
                home_value = _avg_stat(db, match.home_team_id, before, field)
            if away_value is None and field in (
                "shots",
                "shots_on_target",
                "corners",
                "saves",
                "offsides",
            ):
                away_value = _avg_stat(db, match.away_team_id, before, field)
            stats.append(
                StatRowOut(
                    id=field,
                    label=label,
                    period=(
                        "Unavailable in recent completed matches"
                        if home_value is None and away_value is None
                        else "Last 5 completed matches with this statistic"
                    ),
                    unit=None if home_value is None and away_value is None else unit,
                    home=home_value,
                    away=away_value,
                )
            )
        coverage = _coverage_out(db, match)
        projections = _sample_projections(db, match)
        head_to_head = _head_to_head_out(db, match)
        evidence_layers = _evidence_layers_out(db, match)
        candidates = _candidates(db, match, at, batches)
        home_form = _form(db, match.home_team_id, before)
        away_form = _form(db, match.away_team_id, before)
        for row in (
            db.query(MarketSelection)
            .filter(
                MarketSelection.match_id == match.id,
                MarketSelection.published.is_(True),
            )
            .all()
        ):
            markets.append(
                MarketOut(
                    id=row.id,
                    market=row.market,
                    line=row.line,
                    side=row.side,
                    label=f"{market_label(row.market, row.side)} · {round(row.probability * 100)}% chance",
                    probability=row.probability,
                    fairOdds=row.fair_odds,
                    consensusOdds=row.consensus_odds,
                    generatedAt=_iso(row.generated_at),
                    modelVersion=row.model_version,
                    factors=row.factors or [],
                    isDemo=row.is_demo,
                )
            )

    withheld = None
    if "boycotts" in match.__dict__:
        withheld = next(
            (
                item
                for item in sorted(
                    match.boycotts, key=lambda row: row.created_at, reverse=True
                )
                if item.market == "1x2"
            ),
            None,
        )
    else:
        withheld = (
            db.query(BoycottLog)
            .filter(BoycottLog.match_id == match.id, BoycottLog.market == "1x2")
            .order_by(BoycottLog.created_at.desc())
            .first()
        )
    withheld_copy = None
    if withheld and not prediction:
        if withheld.reason == "odds_too_long":
            withheld_copy = "This selection was withheld because market odds were unusually long versus the model."
        elif withheld.reason == "book_disagreement":
            withheld_copy = (
                "This selection was withheld because bookmakers disagreed too widely."
            )
        else:
            withheld_copy = "This selection was withheld because it could not be checked against liquid odds."

    return MatchBundleOut(
        match=MatchOut(
            id=match.id,
            competition=CompetitionRef(id=competition.id, name=competition.name),
            home=TeamRef(id=home.id, name=home.name, crestUrl=home.crest_url),
            away=TeamRef(id=away.id, name=away.name, crestUrl=away.crest_url),
            kickoffUtc=_iso(match.kickoff_utc),
            status=match.status,
            score=score,
            minute=match.minute,
            updatedAt=_iso(match.updated_at),
            venue=match.venue,
        ),
        prediction=None if invalid else prediction,
        probabilitiesInvalid=invalid,
        withheldReason=withheld_copy,
        bookmakerOdds=_bookmaker_odds(match, batches),
        homeForm=home_form,
        awayForm=away_form,
        stats=stats,
        markets=markets,
        evidenceCoverage=coverage,
        sampleProjections=projections,
        headToHead=head_to_head,
        evidenceLayers=evidence_layers,
        candidates=candidates,
        headlinePick=headline,
        sameGameBuilder=None
        if compact
        else same_game_builder(
            match, _selection_candidates(db, match, HEADLINE_MARKETS, at, batches)
        ),
    )


def bundle_has_visible_pick(bundle: MatchBundleOut) -> bool:
    if bundle.headlinePick:
        return True
    if bundle.prediction and not bundle.probabilitiesInvalid:
        return True
    if bundle.withheldReason:
        return True
    if bundle.bookmakerOdds:
        return True
    return False


def _merge_twin_fixtures(db: Session, rows: list[Match]) -> list[Match]:
    """Show one row per real fixture, keeping the copy that carries a price."""
    from app.models import OddsSnapshot
    from app.services.board import dedupe_matches

    upcoming = [m for m in rows if m.status == "scheduled"]
    if len(upcoming) < 2:
        return rows
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    priced = {
        row[0]
        for row in db.query(OddsSnapshot.match_id)
        .filter(
            OddsSnapshot.match_id.in_([m.id for m in upcoming]),
            OddsSnapshot.captured_at >= since,
        )
        .distinct()
    }
    keep = {m.id for m in dedupe_matches(upcoming, priced)}
    return [m for m in rows if m.status != "scheduled" or m.id in keep]


def list_bundles(
    db: Session,
    competition: str | None = None,
    status: str | None = None,
) -> list[MatchBundleOut]:
    now = datetime.now(timezone.utc)
    query = db.query(Match).options(
        joinedload(Match.home_team),
        joinedload(Match.away_team),
        joinedload(Match.competition),
        joinedload(Match.prediction),
        selectinload(Match.boycotts),
    )
    if status:
        query = query.filter(Match.status == status)
    else:
        query = query.filter(
            or_(
                Match.status == "live",
                and_(
                    Match.status.in_(["scheduled", "postponed"]),
                    Match.kickoff_utc <= now + timedelta(days=14),
                    Match.kickoff_utc >= now - timedelta(hours=12),
                ),
                and_(
                    Match.status == "finished",
                    Match.kickoff_utc >= now - timedelta(days=2),
                ),
            )
        )
    if competition:
        query = query.filter(Match.competition_id == competition)
    if db.query(Match.id).filter(Match.provider.in_(LIVE_PROVIDERS)).first() is not None:
        query = query.filter(Match.provider.in_(LIVE_PROVIDERS))
    rows = query.order_by(Match.kickoff_utc.asc()).all()
    rows = _merge_twin_fixtures(db, rows)
    return [
        bundle
        for match in rows
        if bundle_has_visible_pick(bundle := assemble_bundle(db, match, compact=True))
    ]
