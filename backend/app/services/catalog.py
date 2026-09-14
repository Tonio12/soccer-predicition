from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import BoycottLog, Match, MatchStat, MarketSelection
from app.schemas import (
    BookmakerOddsOut,
    CompetitionRef,
    FormItemOut,
    MarketOut,
    MatchBundleOut,
    MatchOut,
    PredictionOut,
    Probabilities,
    Score,
    StatRowOut,
    TeamRef,
)

FINISHED = "finished"


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _bookmaker_odds(match: Match) -> BookmakerOddsOut | None:
    rows = match.odds if "odds" in match.__dict__ else []
    by_book: dict[str, dict[str, float]] = {}
    for row in rows:
        if row.market != "1x2":
            continue
        by_book.setdefault(row.book, {})[row.selection] = row.odds
    preferred = ("Bet365", "1xBet")
    skip = {"sharp", "retail_a", "retail_b"}
    for book in preferred:
        selections = by_book.get(book) or {}
        if {"home", "draw", "away"} <= selections.keys():
            return BookmakerOddsOut(
                book=book,
                home=selections["home"],
                draw=selections["draw"],
                away=selections["away"],
            )
    for book, selections in by_book.items():
        if book in skip:
            continue
        if {"home", "draw", "away"} <= selections.keys():
            return BookmakerOddsOut(
                book=book,
                home=selections["home"],
                draw=selections["draw"],
                away=selections["away"],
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
        .filter(MatchStat.team_id == team_id, Match.kickoff_utc < before, Match.status == FINISHED)
        .order_by(Match.kickoff_utc.desc())
        .limit(5)
        .all()
    )
    values = [getattr(row, field) for row in rows if getattr(row, field) is not None]
    if not values:
        return None
    return round(sum(values) / len(values), 1)


def _goal_avg(db: Session, team_id: str, before: datetime, scored: bool) -> float | None:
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


def assemble_bundle(db: Session, match: Match, compact: bool = False) -> MatchBundleOut:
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
        invalid = abs(total - 1) > 0.01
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

    before = match.kickoff_utc
    stats: list[StatRowOut] = []
    markets: list[MarketOut] = []
    home_form: list[FormItemOut] = []
    away_form: list[FormItemOut] = []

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
            StatRowOut(
                id="shots",
                label="Shots",
                period="Last 5 completed matches",
                home=_avg_stat(db, match.home_team_id, before, "shots"),
                away=_avg_stat(db, match.away_team_id, before, "shots"),
            ),
            StatRowOut(
                id="corners",
                label="Corners",
                period="Last 5 completed matches",
                home=_avg_stat(db, match.home_team_id, before, "corners"),
                away=_avg_stat(db, match.away_team_id, before, "corners"),
            ),
        ]
        home_form = _form(db, match.home_team_id, before)
        away_form = _form(db, match.away_team_id, before)
        for row in (
            db.query(MarketSelection)
            .filter(MarketSelection.match_id == match.id, MarketSelection.published.is_(True))
            .all()
        ):
            noun = "corners" if row.market.startswith("corners") else "shots"
            markets.append(
                MarketOut(
                    id=row.id,
                    market=row.market,
                    line=row.line,
                    side=row.side,
                    label=f"{row.side.title()} {row.line:g} {noun} · {round(row.probability * 100)}% model probability",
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
                for item in sorted(match.boycotts, key=lambda row: row.created_at, reverse=True)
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
            withheld_copy = "This selection was withheld because bookmakers disagreed too widely."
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
        bookmakerOdds=_bookmaker_odds(match),
        homeForm=home_form,
        awayForm=away_form,
        stats=stats,
        markets=markets,
    )


def bundle_has_visible_pick(bundle: MatchBundleOut) -> bool:
    if bundle.prediction and not bundle.probabilitiesInvalid:
        return True
    if bundle.withheldReason:
        return True
    if bundle.bookmakerOdds:
        return True
    return False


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
        selectinload(Match.odds),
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
    if (
        db.query(Match.id)
        .filter(Match.provider == "football-data")
        .first()
        is not None
    ):
        query = query.filter(Match.provider == "football-data")
    rows = query.order_by(Match.kickoff_utc.asc()).all()
    return [
        bundle
        for match in rows
        if bundle_has_visible_pick(bundle := assemble_bundle(db, match, compact=True))
    ]
