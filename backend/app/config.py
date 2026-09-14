from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_ROOT_DIR = _BACKEND_DIR.parent
_ENV_FILES = tuple(path for path in (_ROOT_DIR / ".env", _BACKEND_DIR / ".env") if path.exists())


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_ENV_FILES or ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://soccer:soccer@localhost:5433/soccer_predictions"
    football_data_token: str = ""
    api_football_key: str = ""
    api_football_base: str = "https://v3.football.api-sports.io"
    cors_origins: str = "http://localhost:8081,http://localhost:19006,http://127.0.0.1:8081"
    model_version: str = "poisson-league-0.4"


settings = Settings()
