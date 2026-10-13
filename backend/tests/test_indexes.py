"""Read-path indexes are additive, named, and safe to apply repeatedly."""

import re

from sqlalchemy import create_engine, text

from app.migrations import INDEXES, ensure_indexes, initialize_schema


def test_every_index_is_if_not_exists_and_uniquely_named():
    names = []
    for statement in INDEXES:
        assert statement.startswith("CREATE INDEX IF NOT EXISTS ")
        assert "DROP" not in statement.upper()
        names.append(re.search(r"EXISTS (\w+)", statement).group(1))
    assert len(names) == len(set(names))


def test_indexes_apply_twice_without_error_and_schema_setup_is_repeatable():
    engine = create_engine("sqlite://")
    initialize_schema(engine)
    initialize_schema(engine)
    with engine.begin() as connection:
        # SQLite accepts the same plain statements apart from the DESC ordering syntax.
        for _ in range(2):
            ensure_indexes(connection)
        found = {row[0] for row in connection.execute(text("select name from sqlite_master where type='index'"))}
    assert "ix_odds_snapshots_match_captured" in found
    assert "ix_matches_status_kickoff" in found
