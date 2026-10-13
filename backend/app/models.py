from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    JSON,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

# Demo rows use provider "bootstrap". Live catalogs and campaigns only read these.
LIVE_PROVIDERS = ("football-data", "api-football")


class Competition(Base):
    __tablename__ = "competitions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    provider: Mapped[str] = mapped_column(String, default="bootstrap")

    matches: Mapped[list["Match"]] = relationship(back_populates="competition")


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    crest_url: Mapped[str | None] = mapped_column(String, nullable=True)


class Match(Base):
    __tablename__ = "matches"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    competition_id: Mapped[str] = mapped_column(ForeignKey("competitions.id"))
    home_team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"))
    away_team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"))
    kickoff_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status: Mapped[str] = mapped_column(String, nullable=False)
    home_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    away_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    venue: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    provider: Mapped[str] = mapped_column(String, default="bootstrap")

    competition: Mapped[Competition] = relationship(back_populates="matches")
    home_team: Mapped[Team] = relationship(foreign_keys=[home_team_id])
    away_team: Mapped[Team] = relationship(foreign_keys=[away_team_id])
    prediction: Mapped["Prediction | None"] = relationship(
        back_populates="match", uselist=False
    )
    stats: Mapped[list["MatchStat"]] = relationship(back_populates="match")
    odds: Mapped[list["OddsSnapshot"]] = relationship(back_populates="match")
    markets: Mapped[list["MarketSelection"]] = relationship(back_populates="match")
    boycotts: Mapped[list["BoycottLog"]] = relationship(back_populates="match")


class MatchStat(Base):
    __tablename__ = "match_stats"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"))
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"))
    shots: Mapped[float | None] = mapped_column(Float, nullable=True)
    shots_on_target: Mapped[float | None] = mapped_column(Float, nullable=True)
    corners: Mapped[float | None] = mapped_column(Float, nullable=True)

    match: Mapped[Match] = relationship(back_populates="stats")


class Prediction(Base):
    __tablename__ = "predictions"

    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), primary_key=True)
    home: Mapped[float] = mapped_column(Float, nullable=False)
    draw: Mapped[float] = mapped_column(Float, nullable=False)
    away: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_outcome: Mapped[str] = mapped_column(String, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    model_version: Mapped[str] = mapped_column(String, nullable=False)
    is_demo: Mapped[bool] = mapped_column(default=False)
    factors: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), default=list
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    match: Mapped[Match] = relationship(back_populates="prediction")


class OddsSnapshot(Base):
    __tablename__ = "odds_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"))
    market: Mapped[str] = mapped_column(String, nullable=False)
    book: Mapped[str] = mapped_column(String, nullable=False)
    selection: Mapped[str] = mapped_column(String, nullable=False)
    odds: Mapped[float] = mapped_column(Float, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    match: Mapped[Match] = relationship(back_populates="odds")


class MarketSelection(Base):
    __tablename__ = "market_selections"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"))
    market: Mapped[str] = mapped_column(String, nullable=False)
    line: Mapped[float] = mapped_column(Float, nullable=False)
    side: Mapped[str] = mapped_column(String, nullable=False)
    probability: Mapped[float] = mapped_column(Float, nullable=False)
    fair_odds: Mapped[float] = mapped_column(Float, nullable=False)
    consensus_odds: Mapped[float | None] = mapped_column(Float, nullable=True)
    published: Mapped[bool] = mapped_column(default=True)
    is_demo: Mapped[bool] = mapped_column(default=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    model_version: Mapped[str] = mapped_column(String, nullable=False)
    factors: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), default=list
    )

    match: Mapped[Match] = relationship(back_populates="markets")


class BoycottLog(Base):
    __tablename__ = "boycott_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"))
    market: Mapped[str] = mapped_column(String, nullable=False)
    model_p: Mapped[float] = mapped_column(Float, nullable=False)
    fair_odds: Mapped[float] = mapped_column(Float, nullable=False)
    market_odds: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    match: Mapped[Match] = relationship(back_populates="boycotts")


class CampaignTemplate(Base):
    __tablename__ = "campaign_templates"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    days: Mapped[int] = mapped_column(Integer, nullable=False)
    odds_min: Mapped[float] = mapped_column(Float, nullable=False)
    odds_max: Mapped[float] = mapped_column(Float, nullable=False)
    markets: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), default=list
    )


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    template_id: Mapped[str] = mapped_column(ForeignKey("campaign_templates.id"))
    status: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    start_date: Mapped[str | None] = mapped_column(String, nullable=True)
    time_zone: Mapped[str | None] = mapped_column(String, nullable=True)
    target_odds: Mapped[float | None] = mapped_column(Float, nullable=True)
    day_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # What the user allowed this campaign to be built from; null means defaults.
    rules: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True
    )

    template: Mapped[CampaignTemplate] = relationship()
    legs: Mapped[list["CampaignLeg"]] = relationship(back_populates="campaign")


class CampaignLeg(Base):
    __tablename__ = "campaign_legs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"))
    day_index: Mapped[int] = mapped_column(Integer, nullable=False)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"))
    label: Mapped[str] = mapped_column(String, nullable=False)
    market: Mapped[str] = mapped_column(String, nullable=False)
    probability: Mapped[float] = mapped_column(Float, nullable=False)
    fair_odds: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)

    campaign: Mapped[Campaign] = relationship(back_populates="legs")
    match: Mapped[Match] = relationship()


class CampaignBooking(Base):
    """SportyBet share code for one published campaign day. Not a prediction ledger."""

    __tablename__ = "campaign_bookings"
    __table_args__ = (UniqueConstraint("campaign_id", "day_index"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"), index=True)
    day_index: Mapped[int] = mapped_column(Integer, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String, nullable=False)
    book: Mapped[str] = mapped_column(String, default="SportyBet")
    country: Mapped[str] = mapped_column(String, nullable=False)
    code: Mapped[str | None] = mapped_column(String, nullable=True)
    share_url: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


# Append-only evidence. Existing tables remain compatibility projections.
class ResultObservation(Base):
    __tablename__ = "result_observations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), index=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    source: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)
    home_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    away_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_demo: Mapped[bool] = mapped_column(default=False)


class StatObservation(Base):
    __tablename__ = "stat_observations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), index=True)
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"), index=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    source: Mapped[str] = mapped_column(String)
    period: Mapped[str] = mapped_column(String, default="regular_time")
    values: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    is_demo: Mapped[bool] = mapped_column(default=False)


class ProviderFixture(Base):
    __tablename__ = "provider_fixtures"
    __table_args__ = (
        UniqueConstraint("provider", "fixture_id"),
        UniqueConstraint("provider", "match_id"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String)
    fixture_id: Mapped[str] = mapped_column(String)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"))
    home_id: Mapped[str] = mapped_column(String)
    away_id: Mapped[str] = mapped_column(String)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class QuoteEvidence(Base):
    __tablename__ = "quote_evidence"
    quote_id: Mapped[int] = mapped_column(
        ForeignKey("odds_snapshots.id"), primary_key=True
    )
    batch_id: Mapped[str] = mapped_column(String, index=True)
    source: Mapped[str] = mapped_column(String)
    source_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fixture_id: Mapped[str] = mapped_column(String)
    period: Mapped[str] = mapped_column(String, default="regular_time")
    is_demo: Mapped[bool] = mapped_column(default=False)


class ModelArtifact(Base):
    __tablename__ = "model_artifacts"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    competition_id: Mapped[str] = mapped_column(String, index=True)
    family: Mapped[str] = mapped_column(String)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data_cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    parameters: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    metrics: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    promoted: Mapped[bool] = mapped_column(default=False)


class Forecast(Base):
    __tablename__ = "forecast_ledger"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), index=True)
    market: Mapped[str] = mapped_column(String, index=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    data_cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    model_version: Mapped[str] = mapped_column(String)
    artifact_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_artifacts.id"), nullable=True
    )
    raw: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    market_probabilities: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    calibrated: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    lower: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    evidence: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    is_demo: Mapped[bool] = mapped_column(default=False)


class CampaignLegEvidence(Base):
    __tablename__ = "campaign_leg_evidence"
    leg_id: Mapped[int] = mapped_column(
        ForeignKey("campaign_legs.id"), primary_key=True
    )
    forecast_id: Mapped[int] = mapped_column(ForeignKey("forecast_ledger.id"))
    quote_id: Mapped[int] = mapped_column(ForeignKey("odds_snapshots.id"))
    selection: Mapped[str] = mapped_column(String)
    book: Mapped[str] = mapped_column(String)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kickoff_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    policy_version: Mapped[str] = mapped_column(String)
    probability_lower: Mapped[float] = mapped_column(Float)


class Settlement(Base):
    __tablename__ = "settlement_ledger"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    leg_id: Mapped[int] = mapped_column(ForeignKey("campaign_legs.id"), index=True)
    settled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String)
    return_multiplier: Mapped[float] = mapped_column(Float)
    evidence: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))


from sqlalchemy import event


def _immutable_evidence(*args):
    raise ValueError("Evidence is append-only; record a new observation or correction")


for _model in (
    ResultObservation,
    StatObservation,
    QuoteEvidence,
    Forecast,
    CampaignLegEvidence,
    Settlement,
):
    event.listen(_model, "before_update", _immutable_evidence)
    event.listen(_model, "before_delete", _immutable_evidence)


class FeatureObservation(Base):
    __tablename__ = "feature_observations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), index=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    source: Mapped[str] = mapped_column(String)
    values: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))


event.listen(FeatureObservation, "before_update", _immutable_evidence)
event.listen(FeatureObservation, "before_delete", _immutable_evidence)


class ApiCacheEntry(Base):
    """Raw provider response keyed by endpoint plus normalised parameters."""

    __tablename__ = "api_cache"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    endpoint: Mapped[str] = mapped_column(String, index=True)
    params: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"), default=dict)
    status: Mapped[int] = mapped_column(Integer)
    body: Mapped[dict | list | None] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # None means the response is final and is never fetched again.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PlayerInjury(Base):
    """A provider injury or doubt entry for one upcoming fixture.

    `first_seen_at` is when we first observed it; that is the earliest time the entry
    may be used for any forecast. `provider_ts` is the fixture timestamp the provider
    attaches, kept as given and never used as availability.
    """

    __tablename__ = "player_injuries"
    __table_args__ = (UniqueConstraint("fixture_id", "player_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fixture_id: Mapped[str] = mapped_column(String, index=True)
    match_id: Mapped[str | None] = mapped_column(ForeignKey("matches.id"), nullable=True, index=True)
    team_api_id: Mapped[str] = mapped_column(String)
    player_id: Mapped[str] = mapped_column(String)
    player_name: Mapped[str | None] = mapped_column(String, nullable=True)
    kind: Mapped[str | None] = mapped_column(String, nullable=True)
    reason: Mapped[str | None] = mapped_column(String, nullable=True)
    provider_ts: Mapped[int | None] = mapped_column(Integer, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FixtureLineup(Base):
    """Published lineup for one team in one fixture. `available_at` is the fetch time."""

    __tablename__ = "fixture_lineups"
    __table_args__ = (UniqueConstraint("fixture_id", "team_api_id", "player_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fixture_id: Mapped[str] = mapped_column(String, index=True)
    match_id: Mapped[str | None] = mapped_column(ForeignKey("matches.id"), nullable=True, index=True)
    team_api_id: Mapped[str] = mapped_column(String)
    player_id: Mapped[str] = mapped_column(String)
    player_name: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[str] = mapped_column(String)  # "start" or "sub"
    position: Mapped[str | None] = mapped_column(String, nullable=True)
    formation: Mapped[str | None] = mapped_column(String, nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ApiCallLog(Base):
    """One row per request that actually left the machine, for counting spend."""

    __tablename__ = "api_call_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String, index=True)
    endpoint: Mapped[str] = mapped_column(String, index=True)
    status: Mapped[int] = mapped_column(Integer)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class IngestionAttempt(Base):
    __tablename__ = "ingestion_attempts"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    outcome: Mapped[str] = mapped_column(String)


class HeadToHeadSnapshot(Base):
    """Cached last meetings between the two sides for an upcoming fixture."""

    __tablename__ = "head_to_head_snapshots"
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    source: Mapped[str] = mapped_column(String, default="local")
    home_api_id: Mapped[str | None] = mapped_column(String, nullable=True)
    away_api_id: Mapped[str | None] = mapped_column(String, nullable=True)
    meetings: Mapped[list] = mapped_column(JSON().with_variant(JSONB, "postgresql"), default=list)


@event.listens_for(ModelArtifact, "before_update")
def _protect_artifact(mapper, connection, target):
    from sqlalchemy import inspect

    state = inspect(target)
    if any(
        state.attrs[name].history.has_changes()
        for name in (
            "id",
            "competition_id",
            "family",
            "trained_at",
            "data_cutoff",
            "parameters",
            "metrics",
        )
    ):
        raise ValueError("Model artifacts are immutable; train a new version")


event.listen(ModelArtifact, "before_delete", _immutable_evidence)


class StatPayload(Base):
    __tablename__ = "stat_payloads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), index=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    schema_version: Mapped[int] = mapped_column(Integer)
    payload: Mapped[list] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    coverage: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))


class StatisticsJob(Base):
    __tablename__ = "statistics_jobs"
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), primary_key=True)
    priority: Mapped[int] = mapped_column(Integer, default=100)
    state: Mapped[str] = mapped_column(String, default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    outcome: Mapped[str | None] = mapped_column(String, nullable=True)


event.listen(StatPayload, "before_update", _immutable_evidence)
event.listen(StatPayload, "before_delete", _immutable_evidence)


class OddsRefreshRun(Base):
    """One cycle of the scheduled bookmaker price refresh, for health and auditing."""

    __tablename__ = "odds_refresh_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fixtures_due: Mapped[int] = mapped_column(Integer, default=0)
    fixtures_refreshed: Mapped[int] = mapped_column(Integer, default=0)
    calls: Mapped[int] = mapped_column(Integer, default=0)
    stopped: Mapped[str | None] = mapped_column(String, nullable=True)
    error: Mapped[str | None] = mapped_column(String, nullable=True)
