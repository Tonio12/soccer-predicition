# Prediction engine: implementation and operation

Implemented September 15, 2026. Model improvements are candidates, not measured accuracy or profit claims.

## What changed

- `forecast_ledger` preserves every new forecast, raw probabilities, market probabilities, calibrated probabilities, model artifact, observation IDs, quote IDs, data cutoff and publication time. `predictions` remains the current 1X2 API projection. Finished-match projections are no longer regenerated.
- Result/statistics observations and bookmaker quotes are append-only. PostgreSQL triggers reject updates/deletes to evidence tables; corrections are new observations. Existing history is first observed at migration time, never assigned fictitious pre-match availability.
- Quotes require verified provider fixture mapping, regulation-time market semantics, a coherent complete bookmaker batch, finite odds, plausible overround, and collection/provider timestamps that are not in the future. Latest stored odds do not expire by default (`ODDS_MAX_AGE_MINUTES=0`). The latest incomplete batch invalidates that book instead of reviving older outcomes.
- Baseline goal rates use separately normalized home/away league means, date-based decay, and partial pooling. There is no fixed home multiplier or arbitrary bookmaker blend.
- Fitted candidates include regularized team attack/defence Poisson and Dixon–Coles models for goals; Poisson and negative-binomial models for corners, shots, shots on target and goal kicks. All related outcomes come from a coherent score/count grid before any market-specific calibration.
- Historical statistics ingestion preserves missing values and provenance. It supports only unambiguous full-time fixtures; extra-time statistics are excluded. Availability depends on the provider plan, coverage, and verified mappings.
- Canonical markets include 1X2, BTTS, half-line total/team goals/corners/shots/goal-kicks, and three-way most shots. Integer/quarter Asian lines and unfamiliar bookmaker names are withheld until their exact rules are supported. Most-shots ties are an explicit draw, not a two-way dead heat.
- Every campaign leg goes through the same eligibility check. Default policy allows unvalidated baseline models and requires adequate team samples, fresh data, the user's conservative long-odds exclusion, cross-book disagreement checks, and positive expected value at a conservative probability.
- Combinations have 2–5 distinct matches, one bookmaker, a genuine product of prices, and a 90–110% target band. Joint probability takes precedence over target proximity. There is no forced fallback. The bounded search considers up to 16 matches and two alternatives per bookmaker/match; it is not a proof of a global optimum over every market.
- Published campaign legs retain their original forecast, price, book, selection and kickoff. Refreshes cannot replace them. Unresolved previous days prevent new publication; losses stop progression. Empty days may be skipped. Campaign deletion archives history. Legacy active campaigns without verifiable leg evidence become `unverified` history and cannot supply a current slip.
- Settlement records regulation-time wins/losses and cancellation voids with evidence, preserving corrections. Postponements remain unresolved. Rules are explicitly `regulation-time-v1`; provider-specific cancellation/abandonment overrides and actual bet-account execution are not implemented.
- API outputs expose original forecast/quote identifiers, model validation status, publication timestamps, and combination probabilities with an independence assumption. The old `fairOdds` campaign field remains for compatibility but contains quoted odds; `quotedOdds` makes this explicit.

## Start and verify

```sh
docker compose up --build -d
curl http://localhost:8000/health
```

Schema initialization is additive and idempotent. Back up the database before upgrading an existing installation. This implementation saved the local pre-upgrade database under `.local/backups/pre-model-v1.dump`.

Backend checks, from the project root:

```sh
backend/.venv/bin/pip install -r backend/requirements-dev.txt
backend/.venv/bin/pytest -q backend/tests
npm run typecheck
npm test
npx expo export --platform web
```

## Operator workflow

Commands below run inside the existing API container, which already has the configured database connection and API keys. Do not put keys in command-line arguments.

```sh
docker compose exec api python -m app.modeling.cli init
docker compose exec api python -m app.modeling.cli sync-statistics --limit 30
docker compose exec api python -m app.modeling.cli refresh
docker compose exec api python -m app.modeling.cli walk-forward --competition epl --family goals --output /tmp/epl-replay.json
docker compose exec api python -m app.modeling.cli train --competition epl --family goals
docker compose exec api python -m app.modeling.cli promote ARTIFACT_ID
docker compose exec api python -m app.modeling.cli report --lead-minutes 60 --output /tmp/model-report.json
```

`sync-statistics` is bounded and resumable; failed/missing fixtures are retried after 24 hours so repeated runs progress past unavailable dates. Repeat to backfill more matches within the provider's request allowance. Results/odds refresh remains wired into the existing app lifecycle. Statistics sync, fitting and promotion are explicit operator jobs, not unauthenticated new HTTP endpoints. `docker compose cp api:/tmp/model-report.json .local/model-report.json` copies a report out.

Train separately for each competition and family: `goals`, `corners`, `shots`, `shots_on_target`, `goal_kicks`. New markets remain unavailable until supported observations, real quotes, and validation exist. Campaign backtest validation is optional; baseline picks are labeled as unvalidated.

### Validation and promotion

The candidate workflow uses distinct chronological blocks: first 50% of match dates for training, next 15% for model/half-life/feature selection, next 15% for calibration, final 20% for testing. Labels must have been available before the next block. Calibration learns a bookmaker weight and probability temperature only when archived market coverage is sufficient. Raw, market and calibrated probabilities remain separate.

Promotion currently requires at least 100 final-test observations **and 100 archived market comparisons per market**, and an upper bound below zero for day-block bootstrap 95% log-loss differences against both the baseline and bookmaker probabilities. These are deliberately conservative operational gates; passing them does not establish profitable selections. Final-test calibration-bin lower bounds are used for subsequent live selection risk buffers, so post-promotion live evidence is required to assess that selection policy independently. Sparse bins fall back to an explicitly configured probability buffer, not a claimed statistical confidence bound.

`walk-forward` provides a separate expanding-window comparison with frozen models per 30-day test block. It cannot promote artifacts. `report` evaluates original forecasts at a fixed decision horizon, not retrospectively regenerated predictions or whichever forecast happened to win.

Reports include log loss, multiclass Brier score (sum over outcomes), calibration bins with Wilson intervals, accuracy and samples/date ranges. Published-selection and daily-slip returns use unit stakes at the recorded quotes, with day-block ROI uncertainty, drawdown and available closing-line value. Campaign returns multiply only actual published, settled days. These are hypothetical quote-based returns, not customer bet executions. Missing data and insufficient samples return `null`/unavailable rather than invented performance.

### Existing historical data

Existing scores do not prove which prices, statistics or lineups were available before those games. A model may use those scores for a forecast **today**, but historical training tests will correctly reject unsupported availability. You need forward observation collection or a genuine timestamped archive.

For a verified archive, import JSONL after copying it into the container:

```sh
docker compose exec api python -m app.modeling.cli import-archive /tmp/archive.jsonl
```

Each line identifies an existing `match_id`, `source`, `available_at` (original availability, UTC), and `period: "regular_time"`. Formats:

```json
{"kind":"result","match_id":"fd-EXISTING_ID","source":"verified-provider-archive","available_at":"2026-01-10T17:00:00Z","period":"regular_time","status":"finished","home_score":2,"away_score":1}
{"kind":"statistics","match_id":"fd-EXISTING_ID","team_id":"fd-EXISTING_TEAM","source":"verified-provider-archive","available_at":"2026-01-10T17:05:00Z","period":"regular_time","values":{"shots":12,"corners":5,"xg":1.4}}
{"kind":"odds","match_id":"fd-EXISTING_ID","fixture_id":"VERIFIED_API_FOOTBALL_ID","source":"verified-provider-archive","available_at":"2026-01-10T14:00:00Z","source_updated_at":"2026-01-10T13:59:00Z","period":"regular_time","book":"Bet365","markets":{"1x2":{"home":2.0,"draw":3.5,"away":4.0}}}
```

Examples are schema illustrations, not real observations. Archive odds require an existing verified provider fixture mapping. Importing validates the structure, timing and values; it cannot authenticate a vendor's historical timestamps. Do not invent them. Import files once; keep the original source files for auditing.

### Additional features

Rest differences are derived from known historical fixtures. Historical xG is used only when at least five prior observations per team are available. Feature ablations compare baseline features against rest and, with sufficient coverage, rest plus xG or rest plus confirmed-lineup strength. Missing required fitted features withhold serving forecasts.

Confirmed-lineup strength requires an externally computed, documented numerical feature, not an LLM guess. CSV import columns: `match_id,available_at,source,lineup_delta`, with `lineup_delta` normalized to [-1,1]. Its timestamp must precede kickoff:

```sh
docker compose exec api python -m app.modeling.cli import-features /tmp/confirmed-lineup-features.csv
```

This is an input contract and experiment path, not an implemented player-rating/injury feed. There is no automatic claim to account for injuries, tactics, weather, or motivation when those data are absent. Explanations are generated from actual structured model inputs.

## Configuration

Defaults: stored odds do not expire; prediction max age 30 minutes; baseline half-life 180 days; history window 1,095 days; minimum eight observed matches per team; conservative expected-value margin 2%; uncalibrated probability buffer 5 percentage points; validated model optional for campaigns; 100 held-out matches for promotion. Set through corresponding uppercase `Settings` environment names. These policies are initial operational choices and should be evaluated prospectively.

## Limits to keep visible

- The code does not establish higher accuracy or profitability until real validation succeeds.
- Products of probabilities assume independent match outcomes; common model error and competition-level effects can violate that assumption. Conservative per-leg probabilities are sensitivity assumptions, not a formal joint confidence interval.
- Unavailable statistics, ambiguous provider mappings, and stale quotes reduce coverage intentionally.
- Subscription authentication and per-user campaign ownership are outside this model change; the existing application still uses its shared preview campaign infrastructure.

## Method references

[Dixon and Coles, 1997](https://doi.org/10.1111/1467-9876.00065), [SciPy optimization](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.minimize.html), [probability calibration](https://scikit-learn.org/stable/modules/calibration.html), [API-Football documentation](https://www.api-football.com/documentation-v3).

## Targeted match data collection

Upcoming predictions collect evidence for the participating teams before odds
and forecasts refresh. The catalog, individual scheduled-match endpoint, campaign
creation, startup refresh, and admin prediction refresh use this flow.

Live forecasts use a **fixture sample**, not a multi-year league archive:

- Last `TEAM_HISTORY_MATCHES` finished games for the home team and the same for
  the away team (default 12 each).
- Goals from football-data.org; shots/corners and related fields from API-Football
  `/fixtures/statistics` when present. Missing fields stay missing.
- Odds for the upcoming fixture itself (Bet365, then 1xBet).
- Each Picks card exposes `headlinePick`: the highest-probability priced selection
  across 1X2, goals, BTTS, corners, shots, saves and offsides for that fixture
  when a verified book price exists. Team totals (home/away) and most-corners /
  most-shots are included in the Pro market set.

Team history uses football-data.org's `/v4/teams/{id}/matches`, with finished
results over the preceding year. Only supported competitions and results actually
involving that team are accepted. Existing result observations are reused.
- Detailed statistics use the existing verified API-Football fixture mapping and
  `/fixtures/statistics` importer. For a specific match refresh, statistics for
  that fixture's sample are fetched synchronously before predicting. Broad catalog
  sweeps may still enqueue background jobs.
- Defaults allow two team-history requests and enough statistics requests to finish
  one fixture sample (`TEAM_STATISTICS_REQUEST_LIMIT`, default 48). Provider failures
  stop the remaining requests for that refresh only; they do not lock every other
  fixture. Failed finished matches keep their own 24-hour retry keys.
- Configure `TEAM_HISTORY_REQUEST_LIMIT`, `TEAM_STATISTICS_REQUEST_LIMIT`,
  `TEAM_HISTORY_REFRESH_HOURS`, and `TEAM_HISTORY_MATCHES` through the backend settings.
- `python -m app.modeling.cli sync-statistics` defaults to upcoming teams only.
  Pass `--all` for an optional historical backfill. `--force` skips the brief
  provider pause.
- `/v1/admin/predict` returns `dataCollection` counts and provider failure/cooldown
  reasons; the phase7 response and server logs also include collection diagnostics.
- Competition-wide training, walk-forward and promotion remain operator research
  tools. They do not block baseline picks from a fixture sample.

Team-history endpoint reference: https://docs.football-data.org/general/v4/team.html

Campaign policy update: `SELECTION_REQUIRE_VALIDATED_MODEL` now defaults to `false` at the user’s request. Baseline forecasts may supply campaign picks, while freshness, team sample, value, and combination checks still apply. Training and promotion thresholds are unchanged. Campaign leg responses expose `validated` from the original forecast, and baseline picks are labeled in the campaign screen. Set the flag to `true` to restore strict campaign eligibility.

Stored-odds policy update: `ODDS_MAX_AGE_MINUTES=0` is now the default, disabling quote age expiry at the user’s request. Latest verified complete bookmaker batches remain usable regardless of age. Future timestamps, invalid prices, incomplete batches, and mixed-book combinations remain excluded. A positive setting restores an age limit.

## Campaign selection: minimum 80% per pick

Campaigns now require an unrounded calibrated/model probability of at least 0.80
for every leg. They consider every available priced market, including alternate
goal lines, and all qualifying distinct fixtures with the same bookmaker. The
previous five-leg, 16-fixture and two-alternative search limits are removed.
Campaigns use this probability floor instead of the positive-value eligibility
gate; other callers retain their value screen. Data provenance, model freshness,
team samples, price coherence and anomaly checks remain in place.

The target must be reached (up to 10% above target); the builder never fills a gap
with a sub-80% selection. It maximizes estimated joint probability among the
combinations found. Search uses exact prices/probabilities with two retained states
per leg-count/log-odds bucket (width 0.005), so it is bounded and approximate, not
a guarantee of a global optimum. Campaign publication records policy version
`min80-target-v2`. The 80% floor is per leg, not a ticket-level success claim.

Campaign threshold update: the per-pick minimum is now 70% (`min70-target-v3`), superseding the earlier 80% rule.
