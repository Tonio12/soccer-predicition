# Model rework: layer backtest

Each stage was scored separately on held-out fixtures rebuilt as of kickoff, with a
paired day-block bootstrap 95% interval against the previous stage
(`modeling/layer_backtest.py`, `modeling/evaluation.py`). Raw output is in
`.local/backtests/before.json`, `after.json` and `layer_config.json` (not committed).

Goals/1x2/BTTS report block: 1,861 fixtures. Corners and shots: only 50 fixtures with
stored stats, so those results are weak evidence.

## Before and after (report-block log loss, lower is better)

"Before" is the full stack (every layer on). "After" is the served stack with only the
layers that passed the gate. Interval is after minus before; wholly below zero is a real gain.

| Market | Before | After | After vs before, 95% | Layers kept | Layers disabled |
|---|---|---|---|---|---|
| 1x2 | 1.0325 | 1.0231 | -0.0155 to -0.0026 | mismatch, h2h, anchor | support, temperature |
| BTTS | 0.6974 | 0.6844 | -0.0216 to -0.0050 | temperature | mismatch, support, h2h, anchor |
| Goals 1.5 | 0.5303 | 0.5258 | -0.0108 to +0.0020 | mismatch | form, h2h, anchor, temperature |
| Goals 2.5 | 0.6856 | 0.6816 | -0.0095 to +0.0018 | mismatch, anchor, temperature | form, h2h |
| Goals 3.5 | 0.6108 | 0.6034 | -0.0143 to -0.0000 | h2h | mismatch, form, anchor, temperature |
| Corners 8.5 to 11.5 | 0.66 to 0.71 | 0.66 to 0.72 | all straddle zero | none | all (n=50, nothing passed) |
| Shots 24.5 to 26.5 | 0.58 to 0.59 | 0.66 to 0.68 | worse, +0.02 to +0.19 | none | mismatch, h2h, anchor |

Reading it:
- The honest picture on goals markets is "removing layers that did not earn their place
  helps a little". 1x2, BTTS and goals 3.5 improve with the interval below zero; goals
  1.5 and 2.5 are point improvements only.
- Shots got worse. The mismatch layer showed a large gain (-0.08) in the before run but
  with n=50 its interval was not wholly below zero, so the gate turned it off. That is a
  consequence of tiny sample size, not evidence the layer is bad. It should be revisited
  once more shot stats are stored.
- Corners layers showed no reliable gain at n=50 and are all off.

## Validation and calibration

- Calibration (temperature plus market weight) now runs last in `make_forecast`.
- `validated` is true only when the served probability is the validated artifact's own
  output with no unvalidated layer applied. In the after run only 3% of 1x2 fixtures
  (61 of 1,861) were served from a validated artifact, so almost nothing qualifies yet.

## Campaign rules (`services/campaigns.py`)

- Legs come only from validated forecasts (`campaign_require_validated`, default on).
- Lower-bound probability times price must be at least 1 + `selection_min_ev`, besides
  the 70% floor.
- Joint probability is discounted for correlation. The backtest estimated a same-day
  correlation ratio of 1.0036 (lower 95% 0.967). The configured default is 0.95
  (`campaign_leg_correlation_discount`); that default is a judgement, used when the
  backtest cannot estimate it.
- Leg odds must be no older than `campaign_odds_max_age_minutes` (default 360). Displayed
  odds are unchanged.

## Not done, by instruction

No new goals, corners or shots models and no opponent-adjusted baseline. What the backtest
suggests: the biggest lever is more stored corner and shot stats (n=50 cannot validate
anything), then a validated artifact for BTTS and goals totals, where nothing is served
from one yet.

## Round 2

Fresh pooled goals fit (train_pooled, as of 2026-10-13, 1,586 held-out fixtures) against the
baseline, paired 95% interval of log-loss difference (negative favours the fit), plus the
bookmaker benchmark on about 280 priced fixtures per market:

| Market | Fit | Baseline | vs baseline 95% | vs bookmaker 95% | Promoted |
|---|---|---|---|---|---|
| 1x2 | 1.0393 | 1.0931 | -0.078 to -0.032 | +0.030 to +0.184 (worse) | no |
| BTTS | 0.6877 | 0.6916 | -0.011 to +0.002 | -0.014 to +0.023 | no |
| Goals 1.5 | 0.5282 | 0.5369 | -0.020 to +0.002 | +0.004 to +0.047 (worse) | no |
| Goals 2.5 | 0.6849 | 0.6979 | -0.026 to -0.003 | -0.005 to +0.036 | no |
| Goals 3.5 | 0.6115 | 0.6247 | -0.025 to -0.002 | -0.012 to +0.035 | no |

Finding: with enough priced fixtures the bookmaker benchmark is now available, and no
market beats it. 1x2 and goals 1.5 are significantly worse than the market, so the earlier
1x2 validation held only because the benchmark was "unavailable". Nothing was promoted.
New artifacts were written unpromoted; the 15-16 Sep artifacts stay as they were, so
treat the 1x2 "validated" flag as optimistic.

- H2H cap: `h2h_blend_max_weight` and `goals_ou_h2h_blend_max_weight` lowered to 0.10.
- Opponent-strength baseline and promoted-team starting rating: skipped. The pooled fit
  already adjusts for opponent strength and beats the baseline by a wide margin yet still
  loses to the market, so a new baseline variant would not change what can be validated.
- Corners and shots: skipped (n=50).
- Fresh layer backtest (`.local/backtests/round2.json`): log loss and Brier equal the
  previous run (1x2 1.0231/0.6129, BTTS 0.6844/0.4914, goals 3.5 0.6034/0.4140). The
  gated layer config is unchanged, so the H2H cap did not move these numbers.

## Round 3: API cache, injuries and lineups

- `services/http_cache.py`: DB-backed response cache (`api_cache`) and call log
  (`api_call_log`) behind every API-Football call. Final data is never refetched.
- `services/availability.py`: injuries (one call per 20 fixtures in the next 3 days,
  cached 6 hours) and lineups (only within 90 minutes of kickoff, polled every 10 minutes
  until published, then final). Rows keep nulls; `first_seen_at` / `available_at` are our
  fetch times, never the provider's fixture timestamp.
- Feature: `lineup_delta` in [-1, 1] from the count of players listed "Missing Fixture"
  (home minus away, saturating at 5), written to `feature_observations` with its
  observation time. It is count-based because the database has no per-player minutes or
  goal involvement to weight by.
- It is not served. The layer backtest reports `availability_ablation` with
  `insufficient_history` until 300 finished fixtures have a pre-kickoff observation, the
  same threshold as the market anchor.
- Expected paid calls: about 30 to 40 a day for injuries and roughly 100 to 150 for
  lineups at around 40 fixtures a day, so under 200.

## Round 4: top-flight statistics backfill

- Scope: epl, laliga, seriea, bundesliga, ligue1, eredivisie, primeira, brasileirao,
  jupiler. No second tiers, cups or international sides (`TOP_FLIGHT` in
  `services/statistics_worker.py`).
- Queue: 7,448 finished matches without statistics (2,722 from the last 400 days at
  priority 20, 4,726 older within the 3-year model window at priority 30). The worker takes
  anything below 100, after the live queue at 0 and 10.
- Budget: `statistics_daily_budget` is now 4,500 requests per day counting all traffic, so
  live use keeps at least 1,500. Responses are cached, and a match whose both sides are
  already stored is skipped and its job retired (this removed repeat purchases of
  statistics we already held).
- No-data matches are not asked again for 30 days (`statistics_no_data_retry_days`).
- It does not run by itself. The worker is its own process, not part of the API service:
  `docker compose run --rm api python -m app.services.statistics_worker --top-flight`
  (stop it with Ctrl-C; it resumes from the queue).
- First bounded batch: 214 requests, 171 matches attempted, 165 stored, 6 without data.

## Performance round

Measured against the running stack (3 runs each; full table in the hand-over message):

| Request | Before | After |
|---|---|---|
| GET /v1/matches | 17 to 32 s, 1.49 MB | 0.015 to 0.04 s, about 59 KB gzipped |
| POST preview, default | 9 to 11 s | 0.3 to 0.6 s (first call after a restart about 3 s) |
| POST preview, all options | 3 to 10 s | 0.08 to 0.28 s |
| Home with a stored catalog (web, 390px) | 25 s of skeletons | content at about 0.6 s after navigation |

Causes: a missing index on `odds_snapshots(match_id)` (SQL time 8.0 s to 1.8 s for the list build), the list assembling 596 bundles with about 3,200 queries per request, and a payload where 70% was detail-only prediction data.

Changes: read-path indexes; the match list is a stored snapshot rebuilt after every price cycle (ETag, gzip, detail-only fields trimmed, detail endpoint unchanged); preview candidates come from a per-match pool that gives identical picks to the live path (tested); creating a campaign no longer runs a provider sweep; forecasts are regenerated by the refresher (bounded, oldest first) and `prediction_max_age_minutes` rose from 30 to 180 so a forecast stays usable between refreshes (a judgement, not a fitted value).

App: the last catalog is stored and painted at once, then refreshed behind it; "Updated X ago" on Home; the builder keeps the previous preview while a new one loads; match cards no longer re-render on unrelated changes.

Not done: `/v1/campaigns` (about 0.5 to 3 s) and match detail (0.2 to 0.9 s) are still computed per request; optimistic campaign creation and list windowing were not built.

## Selection redesign: ranking instead of gates

- Why "no selections" was real: the strict flow needed a tested market, at least 8 past matches for the teams in it, a 70% model chance and value at the lower bound all at once. Of 4,256 priced selections for the next three days only 12 passed (all early estimates), so the default result was empty.
- Coverage: 35 real fixtures in the next 36 hours after merging 19 listings that appeared twice (a football-data copy and an API-Football copy, spelled differently, for example Wolves / Wolverhampton Wanderers). 34 of the 35 have a fresh price (UEFA Champions League 18 picks, Championship 12, Copa Sudamericana 2, Brasileirão Série B 1, Copa Libertadores 1). Beyond 72 hours nothing is priced by design.
- New flow (`services/board.py`): every priced match gets its best available pick, scored and labelled (tested or early estimate, good value or not, little past data). Odds window 1.20 to 6.00. The score is a documented judgement (model chance, minus 0.05 each when untested or data-poor, plus 0.03 for value at the lower bound, minus a penalty for very short prices). Corners and shots stay out unless the user switches them on. Nothing claims an edge; the backtest found none against bookmakers.
- Ready-made slips (Safer about 1.5, Balanced about 2.0, Bigger about 3.0) are the closest achievable combination of distinct matches from one bookmaker; the preview always returns the closest combination or the exact reason the target is out of reach. Campaigns publish from the same engine (evidence policy `ranked-closest-v1`, within 10% of the target).
- Speed: the board is built by the price refresher and served from a snapshot (about 6 ms warm).

## Round 5: market-first probabilities

Design: `docs/superpowers/specs/2026-10-24-market-first-probabilities-design.md`. Raw output:
`.local/backtests/round5-proportional/` and `round5-shin/` (not committed; goals family only).

The headline probability is now the margin-free bookmaker consensus, blended with our model by a
fitted weight that is served only if it clearly beats the price. Each pick is labelled `market`,
`market+model` or `model_only`. Corners and shots are always `model_only`.

Report block, priced fixtures only (n = 123 to 124 per market, so intervals are wide). Log loss,
lower is better; the interval is the paired day-block 95% difference against the bookmaker
(wholly above zero = worse than the price):

| Market | Bookmaker | Old stack | vs bookmaker, 95% | Model only | vs bookmaker, 95% |
|---|---|---|---|---|---|
| 1x2 | 0.9347 | 0.9873 | +0.018 to +0.101 (worse) | 1.0105 | +0.028 to +0.139 (worse) |
| BTTS | 0.6871 | 0.6810 | -0.030 to +0.018 | 0.6912 | -0.025 to +0.030 |
| Goals 1.5 | 0.5540 | 0.5616 | -0.014 to +0.031 | 0.5652 | -0.006 to +0.035 |
| Goals 2.5 | 0.6406 | 0.6680 | +0.008 to +0.054 (worse) | 0.6800 | +0.029 to +0.055 (worse) |
| Goals 3.5 | 0.5924 | 0.6062 | -0.011 to +0.034 | 0.6097 | -0.010 to +0.046 |

Figures are the Shin run. RPS tells the same story (1x2 bookmaker 0.1806, old stack 0.1951).

- **No market earned a model share.** Every fitted weight is 0 (1x2: the pure price fits best;
  the others: the blend did not clearly beat the price on the report block), so every priced
  pick is `market` and served = the bookmaker consensus.
- **Where the old stack was significantly worse than the price** (1x2, goals 2.5) the change is a
  real gain. Elsewhere the old stack is not distinguishable from the price; BTTS and goals 1.5
  point the other way by 0.006 and 0.008 log loss, within noise at this sample size.
- **De-vig method:** Shin beats proportional on 1x2 by 0.0014 log loss (0.9347 vs 0.9361), above
  the 0.001 threshold set in the plan, so Shin is the default. Two-way markets are identical.
- **Rollout:** `market_first_enabled` is on by default. Set `MARKET_FIRST_ENABLED=false` to restore
  the previous behaviour. Only about 120 settled priced fixtures per market exist so far; revisit the weights as
  settled priced fixtures accumulate (about 300 per market).
- Bookmakers available are Bet365, 1xBet and SportyBet; no sharp book such as Pinnacle, so the
  consensus is the median of soft books.
