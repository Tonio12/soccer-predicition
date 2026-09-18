"""Point-in-time observations; timestamps mean when this service knew a fact."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Match, ResultObservation, StatObservation


def utc(value: datetime) -> datetime:
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def result_availability(match: Match, at: datetime | None = None) -> datetime:
    """When the final score became public, which for archived seasons predates ingest.

    A finished fixture's score is knowable once regulation time plus stoppage is done.
    Dating a backfilled season from the ingest run instead makes every historical
    result look like it arrived today, which hides it from chronological training.
    """
    at = at or now_utc()
    if match.status != "finished" or match.kickoff_utc is None:
        return at
    return min(
        at, utc(match.kickoff_utc) + timedelta(minutes=settings.result_settle_minutes)
    )


def observe_result(db: Session, match: Match, at: datetime | None = None) -> None:
    at = result_availability(match, at)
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
    """Write a result observation for every finished or cancelled match.

    Matches already observed as scheduled or live still need a finished row once
    the score is on the fixture, or campaign legs stay pending forever.
    """
    latest: dict[str, ResultObservation] = {}
    for observation in db.query(ResultObservation).order_by(ResultObservation.id):
        latest[observation.match_id] = observation
    count = 0
    for match in db.query(Match).filter(Match.status.in_(["finished", "cancelled"])):
        previous = latest.get(match.id)
        values = (match.status, match.home_score, match.away_score)
        if previous and values == (
            previous.status,
            previous.home_score,
            previous.away_score,
        ):
            continue
        observe_result(db, match)
        count += 1
    db.flush()
    return count


def backfill_result_availability(db: Session) -> int:
    """Re-date archived results to when they were public, as append-only corrections.

    Evidence tables reject updates, so a correction is a new observation carrying the
    availability the score actually had. Without this, a backfilled season is invisible
    to every chronological query and no model can be trained on it.
    """
    latest: dict[str, tuple[Match, datetime]] = {}
    for observation, match in (
        db.query(ResultObservation, Match)
        .join(Match, Match.id == ResultObservation.match_id)
        .filter(
            Match.status == "finished",
            ResultObservation.status == "finished",
            ResultObservation.is_demo.is_(False),
            ResultObservation.home_score.isnot(None),
            ResultObservation.away_score.isnot(None),
        )
        .order_by(ResultObservation.available_at)
    ):
        earliest = latest.get(match.id)
        available = utc(observation.available_at)
        if not earliest or available < earliest[1]:
            latest[match.id] = (match, available)
    corrected = 0
    for match, available in latest.values():
        settled = result_availability(match)
        if available <= settled or match.home_score is None or match.away_score is None:
            continue
        db.add(
            ResultObservation(
                match_id=match.id,
                available_at=settled,
                source=f"{match.provider}-archive",
                status="finished",
                home_score=match.home_score,
                away_score=match.away_score,
                is_demo=False,
            )
        )
        corrected += 1
    db.flush()
    return corrected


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
