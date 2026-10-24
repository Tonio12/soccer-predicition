# Market-first probabilities: design

Date: 2026-10-24. Status: draft for approval. Scope: steps 1 to 3 of the engine
recommendation (price-first headline, learned blend weight, bookmaker-relative scoring).
Steps 4 to 6 (stat data, injuries/lineups, new model families) are out of scope.

## Why

The app's own backtest (`backend/MODEL_REWORK.md`, Round 2) found that no market beats the
bookmaker; 1x2 and goals 1.5 are significantly worse, and the earlier 1x2 "validated" flag held
only because no benchmark existed. Published football work agrees: bookmaker odds are the hardest
baseline to beat, Opta's public model starts from them, and blends of odds and team history
(Egidi et al.) are the best-supported hybrid. The owner does not trust the current numbers.

Today the headline probability is the Poisson/Dixon-Coles output, mixed with the market at a
guessed weight of 0.25 (`market_anchor_weight`, `calibrated_probabilities`, pipeline `anchor`
layer), then temperature-scaled. Barcelona v Racing reads 73.9% against a 90.0% price.

## Goals

1. Where a market has a usable price, the headline probability starts from the margin-removed
   market consensus, not from our model.
2. Our model may move that probability only by a learned, bounded amount, and only for markets
   where the move has been shown to help against the market on settled fixtures.
3. Every served probability carries an honest label of what it is made of.
4. Evaluation always includes the bookmaker as a benchmark and reports ranked probability score
   (RPS) with log loss, so "better than the market" is a measured claim.

## Non-goals

- No new goals, corners or shots model; no xG; no pi-ratings or tree models.
- No injuries or lineups in the served probability (the `lineup_delta` feature stays unserved).
- No new bookmaker feeds. Pinnacle is not available (see Constraints).
- No claim of edge over the bookmaker anywhere in the product.

## Anti-goals

- Presenting market probabilities as "our model".
- Letting a model-only pick keep a "validated" or "tested" label.
- Silently dropping a leg or inventing a combination (AGENTS.md rule stays in force).
- A blend weight that is a guess dressed up as a fit.

## Constraints from the code

- Prices exist from Bet365 and 1xBet (`PREFERRED_BOOKS` in `services/apifootball.py`) and
  SportyBet. No sharp book. "Weight toward the sharpest book" is therefore not possible; the
  consensus is the median of the de-vigged books present, as `market_consensus` does now.
- `latest_batches` already rejects incomplete markets and overround outside 0.98 to 1.30.
- Forecasts are immutable rows (`Forecast`) with `market_probabilities`, `calibrated`, `raw`,
  `lower`, `evidence`. Keep that shape; add fields to `evidence`, do not change columns unless
  needed.
- Only ~280 priced fixtures per market are settled, and the 300 threshold for fitting the
  market weight is not yet met for every market. The design must degrade gracefully below it.
- AGENTS.md: demo labelling preserved; run `npm run typecheck`, `npm test`, web export for UI
  changes; backend tests under `backend/tests`.

## Design

### 1. De-vig method (`services/quotes.py`)

Replace proportional normalisation in `no_vig` with a selectable method, default Shin for
three-way markets, proportional for two-way markets (Shin and additive coincide there).
`market_consensus` keeps the per-market median across books, then renormalises.

Shin is the best-supported choice for football 1x2 in the literature, but a 2026 preprint
disputes its assumption, so the method is a setting (`devig_method`: `shin` or `proportional`)
and the backtest reports both. Default to whichever has lower log loss on settled priced
fixtures; if indistinguishable, use proportional (simpler). That choice is the builder's, made
from the data, and recorded in the doc's results section.

Also record the number of books and the spread (max minus min de-vigged probability) in the
forecast evidence, as `market_anchor.books` and `market_anchor.spread`.

### 2. Market-first headline (`services/poisson.py`, `modeling/pipeline.py`)

New served probability for a market with a consensus:

    p_final = normalise( (1 - w) * p_market + w * p_model_calibrated )

with `w` the learned model weight (section 3), clamped to `[0, w_max]`. `w_max` defaults to
0.35 (my call; it stops a noisy fit from overriding the market). Without a consensus the model
probability is served as before and labelled model-only.

This inverts the current meaning: today `market_weight` is the market's share; after this the
stored quantity is the model's share. To avoid silent misreads, name the new quantity
`model_weight` everywhere, keep `market_weight` readable for old artifacts, and convert once at
the read site (`model_weight = 1 - market_weight`). Existing artifacts keep their old value only
if it was fitted; the unfitted default 0.25 market weight is discarded (see below).

Temperature scaling still runs last on the blended probability only when its own held-out gate
passed, as now. The H2H, mismatch, form and anchor layers no longer move a probability when a
consensus exists; they are not deleted, and the withhold-only screens that read them still run.
(Rationale: the market already contains this information, and the backtest kept them only for
small gains on a model that is itself worse than the market.)

### 3. Learned blend weight (`modeling/layer_backtest.py`, `modeling/training.py`)

Fit `w` per market family (1x2, btts, goals totals; corners and shots excluded) by minimising log
loss on settled fixtures that had a pre-kickoff consensus, searching a grid `0.00 to w_max` in
steps of 0.05. Report, per family:

- n priced settled fixtures, best `w`, log loss and RPS at `w = 0` (pure market), at best `w`,
  and for the raw model;
- paired day-block bootstrap 95% interval of (blend minus pure market), reusing
  `paired_loss_interval`.

Rule: `w > 0` is served for a family only if the whole interval is below zero and
`n >= settings.min_validation_matches`. Otherwise `w = 0` and the family is labelled market-only.
Below the sample threshold, that means pure market for everything. This is the expected
outcome today for most families, and that is acceptable.

Do not fit on the same fixtures used to report; keep the existing tune/report block split.

### 4. Labels (`schemas`, `services/board.py`, `src/` UI)

Each pick gets one `basis` value, replacing reliance on `validated`:

| basis | Meaning | Served when |
|---|---|---|
| `market` | de-vigged consensus, `w = 0` | consensus exists, no validated model gain |
| `market+model` | blend with `w > 0` | the gate in section 3 passed |
| `model_only` | no usable price | no consensus; shown as "early estimate", never validated |

`tested` in `Candidate` becomes `basis == "market+model"`; `market` is shown as "Bookmaker
implied", not "tested". Rank score penalties (`-0.05` untested, `-0.05` thin data) apply to
`model_only` only; for `market` picks they would penalise picks for the model's own weakness.
Corners and shots remain out unless the user switches them on, and are always `model_only`.

UI copy: never "our model says" for `market` picks. Strings live next to the existing labels in
`src/` and reuse the glass StatusChip. Demo labelling is unchanged.

### 5. Value and slips

With market-first probabilities the "good value" flag (`lower * odds >= 1 + min_ev`) is almost
never true by construction, and that is correct. Keep the field, keep it honest; do not
manufacture value. Combined decimal odds remain the product of valid legs from distinct
matches. The correlation discount (default 0.95) is applied as now; re-estimate it from settled
slips if enough exist, otherwise leave it labelled a judgement.

### 6. Evaluation (`modeling/evaluation.py`, `modeling/layer_backtest.py`)

Add `rps` to `probability_metrics` (ordered outcomes: home, draw, away for 1x2; two-outcome
markets use the Brier-equivalent). Add a `bookmaker` benchmark record on every priced fixture
and report, for each served basis, log loss, RPS and Brier against it with paired intervals.
Add closing-line value (existing `mean_clv`) for picks the model moved away from the market.

The report must state plainly when a configuration does not beat the bookmaker. It is written
to `.local/backtests/` like existing runs and summarised in `backend/MODEL_REWORK.md`.

## Settings

New: `devig_method`, `blend_max_model_weight` (0.35), `blend_min_fixtures` (reuses
`min_validation_matches`). Removed from effect: `market_anchor_weight` (unfitted 0.25); keep
the field for compatibility but ignore it when a consensus exists and note it as deprecated.

## Rollout and safety

- Behind a setting `market_first_enabled` (default on after the backtest shows no regression
  against the current served stack on log loss; builder confirms from the report).
- Forecasts are immutable; new forecasts carry `evidence.basis`. Old rows without it read as
  `model_only`. `/v1/matches` and board snapshots rebuild on the next refresh cycle.
- Campaigns: `campaign_require_validated` currently excludes nearly everything. With
  `market` picks, define "eligible" as `basis in {market, market+model}` with a consensus from
  at least one fresh book; keep the price-age, 70% floor and lower-bound EV rules, and say in
  the campaign evidence which basis each leg has. (My call: the 70% floor and EV rule remain
  unchanged; the owner can relax them separately.)

## Tests

- `no_vig` / Shin: sums to 1, matches proportional on two-way markets, reduces favourite-longshot
  distortion on a known case.
- Blend: `w = 0` returns the consensus exactly; `w` clamped; no consensus returns model-only.
- Gate: a synthetic set where the model helps passes; one where it does not stays `w = 0`; below
  the sample threshold stays `w = 0`.
- Labels: `basis` for each case; corners/shots always `model_only`.
- Slips: product of odds and distinct-match rules unchanged (existing tests stay green).
- Frontend: typecheck, `npm test`, Expo web export; check Home, Picks, match detail copy.

## Left to the builder

- Choice of default de-vig method from the data (section 1).
- Exact grid and day-block split reuse in the weight fit.
- Where to compute RPS for non-ordered markets.
- Exact UI wording within the rules above.

## Open question for the owner

Campaign eligibility (above) now admits market-based legs. Confirm that is wanted, since it
changes which legs campaigns can use from "validated model" to "bookmaker consensus".
