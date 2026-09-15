# Soccer Predictions API

FastAPI + PostgreSQL serving the Expo application. Start from the project root with `docker compose up --build -d`; the API is at `http://localhost:8000` and PostgreSQL is available inside the Compose network as `db:5432`.

Set `FOOTBALL_DATA_TOKEN` and `API_FOOTBALL_KEY` in the root `.env`. Real fixtures come from football-data.org; verified odds and historical statistics come from API-Football where the provider plan supports them. Missing data never creates synthetic production odds.

See [MODEL_OPERATIONS.md](MODEL_OPERATIONS.md) for schema changes, ingestion, forecast history, fitted models, chronological evaluation, calibration, settlement, promotion gates, archive imports and commands. Live picks use a per-fixture recent-team sample; baseline forecasts are explicitly unvalidated. Multi-year train/walk-forward/promote remain operator research tools and do not block serving. Campaigns still apply their own probability floor and price checks.
