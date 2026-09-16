from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_ROOT_DIR = _BACKEND_DIR.parent
_ENV_FILES = tuple(
    path for path in (_ROOT_DIR / ".env", _BACKEND_DIR / ".env") if path.exists()
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_ENV_FILES or ".env", extra="ignore")

    database_url: str = (
        "postgresql+psycopg://soccer:soccer@localhost:5433/soccer_predictions"
    )
    football_data_token: str = ""
    api_football_key: str = ""
    api_football_base: str = "https://v3.football.api-sports.io"
    cors_origins: str = (
        "http://localhost:8081,http://localhost:19006,http://127.0.0.1:8081"
    )
    model_version: str = "soccer-model-1.0"
    odds_max_age_minutes: int = 0  # Zero keeps the latest stored prices without expiry.
    prediction_max_age_minutes: int = 30
    prediction_half_life_days: float = 180.0
    prediction_history_days: int = 1095
    prediction_min_team_matches: int = 8
    selection_min_ev: float = 0.02
    selection_probability_buffer: float = 0.05
    selection_require_validated_model: bool = False
    min_validation_matches: int = 100
    statistics_background_enabled: bool = True
    statistics_daily_budget: int = 6000
    stats_sync_limit: int = 30
    team_history_request_limit: int = 2
    # Enough for one fixture's home+away last-12 sample plus fixture-mapping calls.
    team_statistics_request_limit: int = 48
    team_history_refresh_hours: int = 6
    team_history_matches: int = 12
    # Brief pause after a hard provider failure; never block other fixtures for an hour.
    statistics_provider_pause_seconds: int = 60
    h2h_refresh_hours: int = 24
    h2h_blend_max_weight: float = 0.55
    h2h_conflict_min_meetings: int = 4
    h2h_conflict_min_hits: int = 3
    h2h_conflict_min_rate: float = 0.6
    # Squads turn over: a meeting older than this says nothing about this fixture.
    h2h_max_age_days: int = 1825
    # Soft L2 weight for supporting stats (shots/xG → goals); never exceeds this.
    support_blend_max_weight: float = 0.25
    support_min_team_fields: int = 3
    # Cap API-Football statistic calls when enriching H2H meetings.
    h2h_statistics_request_limit: int = 5
    # A final score is public once the match is over, so archived results are dated
    # from the fixture rather than from the moment this service happened to ingest them.
    result_settle_minutes: int = 150
    # How long a process may reuse the derived league tables. Callers filter by their own
    # cutoff, so this only bounds how quickly a fresh result reaches the next forecast.
    standings_cache_seconds: int = 300
    # Shrink team rates toward the competition mean, not toward the two teams' own
    # average, whenever the competition has this many observed matches.
    baseline_league_min_matches: int = 60
    # Pull model probabilities toward a fresh no-vig consensus. Not yet fitted from
    # stored prices; see docs/model-gaps.md before changing.
    market_anchor_weight: float = 0.25
    # Promotion always needs held-out evidence against the baseline. The bookmaker
    # benchmark is additionally required only once enough priced fixtures exist.
    promotion_require_market_benchmark: bool = False
    # Wall-clock budget for training missing models on the background worker.
    training_budget_seconds: int = 900
    # Completed seasons of history to keep per competition, and how long to wait before
    # retrying a season the provider plan refused.
    history_seasons: int = 3
    history_retry_hours: int = 168


settings = Settings()
