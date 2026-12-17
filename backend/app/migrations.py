"""Additive, idempotent schema setup. No rewriting of historical predictions or prices."""

from sqlalchemy import text

import app.models  # noqa: F401 - register all tables
from app.db import Base

LEDGERS = (
    "stat_payloads",
    "forecast_ledger",
    "quote_evidence",
    "odds_snapshots",
    "result_observations",
    "stat_observations",
    "feature_observations",
    "campaign_leg_evidence",
    "settlement_ledger",
)


# Read-path indexes. Additive and idempotent: IF NOT EXISTS, never drops or rewrites data.
INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_odds_snapshots_match_captured ON odds_snapshots (match_id, captured_at DESC)",
    "CREATE INDEX IF NOT EXISTS ix_forecast_ledger_match_market_generated ON forecast_ledger (match_id, market, generated_at DESC)",
    "CREATE INDEX IF NOT EXISTS ix_matches_status_kickoff ON matches (status, kickoff_utc)",
    "CREATE INDEX IF NOT EXISTS ix_result_observations_match_available ON result_observations (match_id, available_at)",
    "CREATE INDEX IF NOT EXISTS ix_stat_observations_team_available ON stat_observations (team_id, available_at)",
)


def ensure_indexes(connection) -> None:
    for statement in INDEXES:
        connection.execute(text(statement))


def initialize_schema(engine):
    Base.metadata.create_all(bind=engine)
    if engine.dialect.name != "postgresql":
        return
    with engine.begin() as connection:
        ensure_indexes(connection)
        for column, kind in (
            ("start_date", "VARCHAR"),
            ("time_zone", "VARCHAR"),
            ("target_odds", "FLOAT"),
            ("day_count", "INTEGER"),
            ("rules", "JSONB"),
        ):
            connection.execute(
                text(f"ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS {column} {kind}")
            )
        connection.execute(
            text("""CREATE OR REPLACE FUNCTION reject_evidence_mutation() RETURNS trigger AS $$
            BEGIN RAISE EXCEPTION 'Prediction evidence is append-only; insert a correction'; END;
            $$ LANGUAGE plpgsql""")
        )
        for table in LEDGERS:
            connection.execute(
                text(f"DROP TRIGGER IF EXISTS immutable_evidence ON {table}")
            )
            connection.execute(
                text(
                    f"CREATE TRIGGER immutable_evidence BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_evidence_mutation()"
                )
            )

        connection.execute(
            text("""CREATE OR REPLACE FUNCTION protect_model_artifact() RETURNS trigger AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Model artifacts are immutable'; END IF;
                IF (to_jsonb(NEW) - 'promoted') IS DISTINCT FROM (to_jsonb(OLD) - 'promoted')
                THEN RAISE EXCEPTION 'Model artifacts are immutable'; END IF;
                RETURN NEW;
            END; $$ LANGUAGE plpgsql""")
        )
        connection.execute(
            text("DROP TRIGGER IF EXISTS immutable_artifact ON model_artifacts")
        )
        connection.execute(
            text(
                "CREATE TRIGGER immutable_artifact BEFORE UPDATE OR DELETE ON model_artifacts FOR EACH ROW EXECUTE FUNCTION protect_model_artifact()"
            )
        )
