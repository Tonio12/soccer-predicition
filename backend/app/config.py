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
    # A forecast older than this cannot back a campaign leg. The refresher regenerates
    # forecasts older than `forecast_regen_minutes` for upcoming fixtures, so the gap stays small.
    prediction_max_age_minutes: int = 180
    forecast_regen_minutes: int = 120
    forecast_regen_per_cycle: int = 40
    prediction_half_life_days: float = 180.0
    prediction_history_days: int = 1095
    prediction_min_team_matches: int = 8
    # Count markets (shots, corners, saves, …) follow recent form, not a three-year
    # archive: personnel and style change faster than 1x2 strength.
    count_half_life_days: float = 45.0
    count_history_matches: int = 6
    count_search_matches: int = 16
    count_min_team_matches: int = 5
    count_shrinkage_prior: float = 3.0
    count_league_min_matches: int = 12
    # Corners: recent for/against across venues, not a two-game away sample.
    # Home factor is a small split; venue Poisson only votes when that venue is sampled.
    corners_form_min_matches: int = 4
    corners_form_home_factor: float = 1.06
    corners_form_venue_prior: float = 4.0
    # Strong sides over-produce shots and goals against weak ones; do not cap the
    # favorite at its mixed-opposition average. Corners stay off this path:
    # volume is playstyle, not a quality mismatch. PPG units are (home−away)/3.
    # A blowout gap (Bayern vs Union ~1.9) uses a higher boost so 7-0 is in the
    # tail, not Under 7.5.
    count_mismatch_min_ppg: float = 0.25
    count_mismatch_boost: float = 0.70
    count_mismatch_boost_cap: float = 0.40
    count_mismatch_blowout_ppg: float = 1.0
    count_mismatch_boost_cap_blowout: float = 1.50
    count_mismatch_dispersion: float = 0.18
    count_mismatch_dispersion_blowout: float = 0.28
    count_mismatch_under_line_factor: float = 1.20
    # Possession-heavy favorites starve the other side of corners. Strength
    # without the ball does not cut the opponent's corner line.
    corners_possession_min_gap: float = 0.10
    corners_possession_min_matches: int = 4
    corners_possession_cut: float = 1.6
    corners_possession_cut_cap: float = 0.55
    # Headline/campaigns prefer the 1x2 win when one side is clearly in front
    # and has actually been winning, not when a total merely has a higher %.
    favorite_win_min_probability: float = 0.58
    favorite_win_min_gap: float = 0.20
    favorite_win_form_matches: int = 5
    favorite_win_min_wins: int = 4
    # Club strength = league mean + residual. Never a ladder of leagues.
    club_rating_half_life_days: float = 180.0
    club_rating_gd_cap: float = 4.0
    club_rating_prior: float = 4.0
    club_rating_shrink_matches: float = 8.0
    club_rating_min_league_teams: int = 4
    club_rating_min_gap: float = 0.25
    selection_min_ev: float = 0.02
    selection_probability_buffer: float = 0.05
    selection_require_validated_model: bool = False
    min_validation_matches: int = 100
    statistics_background_enabled: bool = True
    # Total provider requests per day the statistics worker may bring the account to,
    # live traffic included. The plan allows 6,000; the rest is kept for live use.
    statistics_daily_budget: int = 4500
    # Matches queued by the backfill run after the live queue (priority 0 and 10).
    statistics_backfill_priority: int = 20
    # Comma-separated competition ids the worker may fetch; empty means all.
    statistics_worker_competitions: str = ""
    # A finished match the provider has no statistics for is not asked again for this long.
    statistics_no_data_retry_days: int = 30
    stats_sync_limit: int = 30
    team_history_request_limit: int = 2
    # One API-Football call per national side that still has a thin finished sample.
    api_team_history_request_limit: int = 24
    # Enough for one fixture's home+away last-12 sample plus fixture-mapping calls.
    team_statistics_request_limit: int = 48
    team_history_refresh_hours: int = 6
    team_history_matches: int = 12
    # Brief pause after a hard provider failure; never block other fixtures for an hour.
    statistics_provider_pause_seconds: int = 60
    h2h_refresh_hours: int = 24
    h2h_blend_max_weight: float = 0.10
    h2h_conflict_min_meetings: int = 4
    h2h_conflict_min_hits: int = 3
    h2h_conflict_min_rate: float = 0.6
    # Squads turn over: a meeting older than this says nothing about this fixture.
    h2h_max_age_days: int = 1825
    # Soft L2 weight for supporting stats (shots/xG → goals); never exceeds this.
    support_blend_max_weight: float = 0.25
    support_min_team_fields: int = 3
    # Goals over/under mixer: last-five GPG, goals conceded, line-hit rate, and xG
    # each vote. Missing components are dropped and the rest re-normalized.
    goals_ou_form_matches: int = 5
    goals_ou_form_min_matches: int = 3
    goals_ou_baseline_weight: float = 0.35
    goals_ou_rates_weight: float = 0.30
    goals_ou_line_weight: float = 0.25
    goals_ou_xg_weight: float = 0.10
    # Skip Over when season scored+conceded is not clearly above the line (grind).
    # A side that scores a lot still allows Over even if the other is tight.
    # Easy Overs in an open game stay eligible; only the grind is withheld.
    goals_ou_tight_over_gap: float = 0.75
    goals_ou_h2h_blend_max_weight: float = 0.10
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
    # How the bookmaker margin is removed: "proportional" or "shin". Chosen from the backtest.
    devig_method: str = "shin"
    # Largest share of the headline probability our model may take from the market price.
    blend_max_model_weight: float = 0.35
    # Serve the bookmaker consensus as the headline probability (see MODEL_REWORK.md, round 5).
    market_first_enabled: bool = True
    # Gated stage configuration written by `cli layer-backtest`. Empty uses the
    # committed app/modeling/layer_config.json; a missing file turns every layer off.
    layer_config_path: str = ""
    # Campaign legs: validated served forecasts only, recent prices only, and a
    # joint-probability discount per extra leg for shared model error.
    campaign_require_validated: bool = True
    campaign_odds_max_age_minutes: int = 360
    # Serve the precomputed match list for this long before refreshing it in the background.
    catalog_cache_seconds: int = 60
    # Preview candidate picks are reused for this long; 0 disables the cache.
    candidate_cache_seconds: int = 120
    # Managed statistics backfill (services/stats_scheduler.py). Odds keep a reserve of the
    # shared daily budget so price refreshes are never starved.
    statistics_scheduler_enabled: bool = True
    odds_reserve_calls: int = 700
    statistics_batch_requests: int = 100
    statistics_pause_seconds: float = 20.0
    statistics_idle_minutes: int = 15
    retrain_min_new_matches: int = 300
    retrain_min_hours: int = 24
    # Scheduled bookmaker price refresh (services/odds_refresher.py).
    odds_refresh_enabled: bool = True
    odds_refresh_minutes: int = 15
    # Share of the provider's daily requests kept for odds; head-to-head, statistics,
    # injuries and lineups may use only the rest (services/provider_budget.py).
    odds_reserve_share: float = 0.8
    odds_horizon_hours: int = 72
    odds_max_fixtures_per_cycle: int = 60
    # Health reports "stale" when the newest price is older than this and matches are
    # scheduled in the next 24 hours.
    odds_stale_minutes: int = 180
    # Judgement default used when the backtest has too few same-day pairs to estimate.
    campaign_leg_correlation_discount: float = 0.95
    # Promotion always needs held-out evidence against the baseline. The bookmaker
    # benchmark is additionally required only once enough priced fixtures exist.
    promotion_require_market_benchmark: bool = False
    # Wall-clock budget for training missing models on the background worker.
    training_budget_seconds: int = 900
    # Completed seasons of history to keep per competition, and how long to wait before
    # retrying a season the provider plan refused.
    history_seasons: int = 3
    history_retry_hours: int = 168
    # Public SportyBet share codes for published campaign days. Disabled in tests.
    sportybet_enabled: bool = True
    sportybet_country: str = "ng"


settings = Settings()
