import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.db import Base


@pytest.fixture
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def fk(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as session:
        yield session
    engine.dispose()


@pytest.fixture(autouse=True)
def disable_sportybet(monkeypatch):
    monkeypatch.setattr("app.config.settings.sportybet_enabled", False)
    monkeypatch.setattr("app.services.sportybet.settings.sportybet_enabled", False)


@pytest.fixture(autouse=True)
def isolated_layer_config(monkeypatch, tmp_path):
    # Tests choose their own gated layers; the committed backtest output never leaks in.
    monkeypatch.setattr(
        "app.config.settings.layer_config_path", str(tmp_path / "no-layers.json")
    )


@pytest.fixture(autouse=True)
def fresh_read_caches(monkeypatch):
    # Tests mutate data between calls, so the preview pool is off unless a test enables it.
    from app.services import campaigns, catalog_cache

    monkeypatch.setattr("app.config.settings.candidate_cache_seconds", 0)
    from app.services import board

    campaigns.clear_candidate_cache()
    board.clear_cache()
    board.clear_boards()
    catalog_cache.clear()
    yield
    catalog_cache.clear()
    board.clear_boards()


@pytest.fixture(autouse=True)
def fresh_provider_quota():
    # The provider quota is process state learned from responses; no test inherits another's.
    from app.services import provider_budget

    provider_budget.reset()
    yield
    provider_budget.reset()
