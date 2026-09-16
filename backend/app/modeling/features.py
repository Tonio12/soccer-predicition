"""Optional features are observed inputs. Missing coverage is explicit and never fabricated."""

from app.modeling.data import feature_values, standings_rows, training_rows
from app.modeling.standings import standings_features
from app.models import FeatureObservation, Match, StatObservation
from app.services.evidence import utc


def features_as_of(db, rows, match, cutoff):
    known_results = training_rows(
        db, cutoff, match.competition_id, "goals", match.provider == "bootstrap"
    )
    values = feature_values(
        known_results, match.home_team_id, match.away_team_id, match.kickoff_utc, cutoff
    )
    # Table standing needs the whole competition, not the fixture's own sample.
    values.update(
        standings_features(
            standings_rows(
                db, match.competition_id, match.provider == "bootstrap"
            ),
            match.home_team_id,
            match.away_team_id,
            match.kickoff_utc,
            cutoff,
        )
    )
    at = min(utc(cutoff), utc(match.kickoff_utc))
    latest = {}
    for stat in (
        db.query(StatObservation)
        .join(Match, Match.id == StatObservation.match_id)
        .filter(
            StatObservation.available_at < at,
            Match.kickoff_utc < at,
            Match.competition_id == match.competition_id,
            StatObservation.is_demo.is_(False),
            StatObservation.period == "regular_time",
        )
        .order_by(Match.kickoff_utc, StatObservation.available_at, StatObservation.id)
    ):
        latest[(stat.match_id, stat.team_id)] = stat
    xgs = {}
    for team in (match.home_team_id, match.away_team_id):
        data = [
            s.values["xg"]
            for s in latest.values()
            if s.team_id == team and s.values.get("xg") is not None
        ][-10:]
        if len(data) >= 5:
            xgs[team] = sum(data) / len(data)
    if len(xgs) == 2:
        values["xg_delta"] = (xgs[match.home_team_id] - xgs[match.away_team_id]) / 3
    observation = (
        db.query(FeatureObservation)
        .filter(
            FeatureObservation.match_id == match.id,
            FeatureObservation.available_at <= at,
        )
        .order_by(FeatureObservation.available_at.desc(), FeatureObservation.id.desc())
        .first()
    )
    if observation:
        # Confirmed lineup strength is a supplied, versioned feature; no LLM estimates.
        values.update(observation.values)
    return values
