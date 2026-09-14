# Soccer Predictions API

FastAPI + Postgres serving the same `MatchBundle` contract the Expo app uses.

## Run locally

```bash
docker compose up db -d
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env
uvicorn app.main:app --reload --port 8000
```

Or the full stack:

```bash
docker compose up --build
```

- Health: http://localhost:8000/health
- Catalog: http://localhost:8000/v1/matches
- Match: http://localhost:8000/v1/matches/ars-che
- Campaigns: http://localhost:8000/v1/campaigns
- Plans: http://localhost:8000/v1/plans

Postgres is mapped to **5433** on the host (5432 is often already taken). The API container still talks to `db:5432` on the compose network.

## Live fixtures

Set `FOOTBALL_DATA_TOKEN` from [football-data.org](https://www.football-data.org/) and `API_FOOTBALL_KEY` from [API-Football](https://www.api-football.com/) in the repo-root `.env`, then:

```bash
curl -X POST http://localhost:8000/v1/admin/ingest
```

Fixtures come from football-data.org. 1X2 odds come from API-Football when the key is present; otherwise labeled demo odds are used. Probabilities are recomputed with `isDemo: false` for ingested fixtures.

## Model

`poisson-1x2-0.1` — independent Poisson from shrunken home/away scoring and conceding rates. Factors are computed from stored finished matches only. No LLM probabilities.
