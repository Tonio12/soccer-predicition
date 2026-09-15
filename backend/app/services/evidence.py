"""Point-in-time observations; timestamps mean when this service knew a fact."""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Match, ResultObservation, StatObservation


def utc(value: datetime) -> datetime:
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def observe_result(db: Session, match: Match, at: datetime | None = None) -> None:
    at = at or now_utc()
    previous = (
        db.query(ResultObservation)
        .filter_by(match_id=match.id)
        .order_by(ResultObservation.id.desc())
        .first()
    )
    values = (match.status, match.home_score, match.away_score)
    if previous and values == (
        previous.status,
        previous.home_score,
        previous.away_score,
    ):
        return
    db.add(
        ResultObservation(
            match_id=match.id,
            available_at=at,
            source=match.provider,
            status=match.status,
            home_score=match.home_score,
            away_score=match.away_score,
            is_demo=match.provider == "bootstrap",
        )
    )


def observe_existing_results(db: Session) -> int:
    """Bootstrap existing history honestly: its availability starts NOW, never retroactively."""
    ids = {x[0] for x in db.query(ResultObservation.match_id).distinct()}
    count = 0
    for match in db.query(Match).filter(Match.status.in_(["finished", "cancelled"])):
        if match.id not in ids:
            observe_result(db, match)
            count += 1
    db.flush()
    return count


def results_as_of(
    db: Session, cutoff: datetime, competition: str | None = None, demo: bool = False
):
    query = (
        db.query(ResultObservation, Match)
        .join(Match, Match.id == ResultObservation.match_id)
        .filter(
            ResultObservation.available_at <= cutoff,
            Match.kickoff_utc < cutoff,
            ResultObservation.is_demo == demo,
        )
    )
    if competition:
        query = query.filter(Match.competition_id == competition)
    latest = {}
    for observation, match in query.order_by(
        ResultObservation.available_at, ResultObservation.id
    ):
        latest[match.id] = (observation, match)
    return [
        (o, m)
        for o, m in latest.values()
        if o.status == "finished"
        and o.home_score is not None
        and o.away_score is not None
    ]


def stats_as_of(db: Session, cutoff: datetime, competition: str | None = None):
    query = (
        db.query(StatObservation, Match)
        .join(Match, Match.id == StatObservation.match_id)
        .filter(
            StatObservation.available_at <= cutoff,
            StatObservation.is_demo.is_(False),
            StatObservation.period == "regular_time",
            Match.kickoff_utc < cutoff,
        )
    )
    if competition:
        query = query.filter(Match.competition_id == competition)
    latest = {}
    for stat, match in query.order_by(StatObservation.available_at, StatObservation.id):
        latest[(match.id, stat.team_id)] = (stat, match)
    finished = {m.id for _, m in results_as_of(db, cutoff, competition)}
    return [(s, m) for s, m in latest.values() if m.id in finished]
