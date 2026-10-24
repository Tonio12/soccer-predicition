# Market-First Probabilities Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve the margin-removed bookmaker consensus as the headline probability, let our model move it only by a fitted, gated weight, label every pick by what it is made of, and score everything against the bookmaker.

**Architecture:** `services/quotes.py` produces the consensus (Shin or proportional de-vig). `make_forecast` blends consensus and model with a per-market `model_weight` read from the layer config (fitted by `modeling/layer_backtest.py`, default 0). A `basis` value (`market`, `market+model`, `model_only`) is stored in `Forecast.evidence`, carried through board/campaign candidates and API schemas, and drives UI labels. `modeling/evaluation.py` gains RPS and a bookmaker benchmark.

**Tech Stack:** Python 3 / FastAPI / SQLAlchemy / pytest (backend, `backend/`); Expo Router / TypeScript (app, `src/`).

**Spec:** `docs/superpowers/specs/2026-10-24-market-first-probabilities-design.md`

## Global Constraints

- Backend tests run from `backend/`: `pytest tests -q`. App checks from repo root: `npm run typecheck`, `npm test`, and an Expo web export (`npx expo export --platform web`). All three plus pytest must pass before the last task is done (AGENTS.md).
- Tokens only from `src/theme/tokens.ts`; reuse `StatusChip`. No new colors or fonts.
- Preserve demo labelling. Demo matches never get a market basis (demo quotes are excluded by `latest_batches`, `QuoteEvidence.is_demo`).
- Never claim an edge over the bookmaker, and never call `market` or `model_only` picks "tested" or "validated".
- Combined decimal odds are the product of valid legs from distinct matches; do not drop a leg or invent a combination.
- `blend_max_model_weight = 0.35`; weight grid steps of `0.05`; gate needs `n >= settings.min_validation_matches` (100) and a paired 95% interval wholly below zero versus the pure market.
- Rank score penalties (`-0.05` untested, `-0.05` thin data) apply to `model_only` picks only.
- Corners and shots are always `model_only` and stay hidden unless the user enables early estimates.
- `market_first_enabled` ships `False` and is flipped to `True` only in Task 7, after the backtest report shows no log-loss regression against the current served stack.

## Review Focus

- A market with an outcome missing or overround outside 0.98 to 1.30: no consensus, so `model_only`, never a half-blended probability (Task 4).
- One book only: consensus still works, `books == 1`, `spread == 0.0` (Task 1).
- Consensus and model selection keys differ (for example a goals line the model lacks): serve `model_only`, do not crash or renormalise a partial dict (Task 4).
- Old forecast rows with no `basis` in evidence: read as `model_only` everywhere (Tasks 4, 5).
- A fixture priced under 1.20 or over 6.00 stays out of the board even when its `market` probability is high (Task 5).
- A demo fixture with fictional prices: `model_only`, still labelled demo (Task 4).

## File Structure

- Modify `backend/app/services/quotes.py`: `devig`, `no_vig`, `market_consensus`, `consensus_meta`.
- Modify `backend/app/config.py`: three settings.
- Modify `backend/app/modeling/evaluation.py`: `rps`, `probability_metrics`, bookmaker benchmark helper.
- Modify `backend/app/modeling/pipeline.py`: `MarketPolicy.model_weight`, `market_policy`, skipping probability layers when market-first.
- Modify `backend/app/modeling/layer_backtest.py`: `fit_model_weight`, wire into `fit_policies`, report.
- Modify `backend/app/services/poisson.py`: `blend_with_market`, `forecast_basis`, `make_forecast`.
- Modify `backend/app/services/quotes.py` (`screen_selection`), `services/board.py`, `services/campaigns.py`: basis-aware eligibility and ranking.
- Modify `backend/app/schemas.py`, `src/types/football.ts`, `src/api/client.ts`, `src/lib/campaignBuilder.ts` and the four components that read `validated`.
- Create tests: `backend/tests/test_devig.py`, `test_rps.py`, `test_market_first.py`, `test_blend_weight_fit.py`; extend `test_board.py`, `test_campaign_rules.py`.
- Modify `backend/MODEL_REWORK.md`: results section.

---

### Task 1: De-vig methods and consensus metadata

**Files:**
- Modify: `backend/app/services/quotes.py` (`no_vig`, `market_consensus`)
- Modify: `backend/app/config.py` (add `devig_method: str = "proportional"`)
- Test: `backend/tests/test_devig.py`

**Interfaces:**
- Produces:
  - `devig(quotes: dict[str, OddsSnapshot], method: str | None = None) -> dict[str, float]`: `method` of `None` reads `settings.devig_method`; values `"proportional"` or `"shin"`; result sums to 1.
  - `no_vig(quotes)` keeps its signature and delegates to `devig`.
  - `consensus_meta(batches: dict, market: str) -> dict`: `{"books": int, "spread": float}`; spread is the largest per-selection max minus min of de-vigged probabilities across books, `0.0` for one book.

- [ ] **Step 1: Write failing tests** in `test_devig.py` using a tiny `Q = namedtuple("Q", "odds")`:
  - `test_proportional_sums_to_one`: odds 2.0, 3.5, 4.0 gives probabilities summing to 1 within 1e-9.
  - `test_shin_sums_to_one_and_matches_proportional_for_two_outcomes`: odds 1.90/1.90 and 1.50/2.60: Shin equals proportional within 1e-6.
  - `test_shin_lowers_favourite_share_less_than_longshot_inflation`: for 1.20/6.50/13.0, Shin gives the longshot a smaller probability than proportional and the favourite a larger one.
  - `test_unknown_method_raises_value_error`.
  - `test_consensus_meta_single_book`: `{"books": 1, "spread": 0.0}`.
  - `test_consensus_meta_two_books_spread`: two books with home 2.0/2.2 give `books == 2` and `spread > 0`.
- [ ] **Step 2: Run** `cd backend && pytest tests/test_devig.py -q`. Expected: FAIL (`devig` missing).
- [ ] **Step 3: Implement** `devig`, `consensus_meta` and the `no_vig` delegation in `quotes.py`; add the setting. Shin: solve for `z` in `[0, 0.4)` by bisection so the Shin probabilities sum to 1 (standard formula `p_i = (sqrt(z^2 + 4(1-z) q_i^2 / S) - z) / (2(1-z))` with `q_i = 1/odds_i`, `S = sum q_i`); fall back to proportional if `S <= 1`. Use Shin only for three outcomes, proportional otherwise. `market_consensus` keeps median-then-renormalise.
- [ ] **Step 4: Run** `pytest tests/test_devig.py tests/test_model_engine.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: Shin and proportional de-vig with consensus metadata`.

### Task 2: RPS and bookmaker benchmark in evaluation

**Files:**
- Modify: `backend/app/modeling/evaluation.py`
- Test: `backend/tests/test_rps.py`

**Interfaces:**
- Produces:
  - `rps(p: dict[str, float], actual: str, order: list[str] | None = None) -> float`: ranked probability score; `order` defaults to `["home","draw","away"]` when `p` has exactly those keys, else `sorted(p)`.
  - `probability_metrics(records)` result gains key `"rps"` (mean, or `None` for no records).
  - `benchmark_interval(records, benchmark: str = "bookmaker", draws: int = 1000) -> list[float] | None`: same as `paired_loss_interval` (which already takes a `benchmark` key name); expose it as the named entry point and document that records carry `r["bookmaker"] = consensus dict`.

- [ ] **Step 1: Write failing tests**: `rps({"home":1,"draw":0,"away":0}, "home") == 0.0`; `rps({"home":0,"draw":0,"away":1}, "home") == 1.0`; `rps({"home":0.5,"draw":0.3,"away":0.2}, "draw") == pytest.approx(0.145)` (cumulative 0.5, 0.8 against 0, 1: `(0.5^2 + 0.2^2) / 2`); `probability_metrics([])["rps"] is None`; a two-outcome record uses sorted keys.
- [ ] **Step 2: Run** `pytest tests/test_rps.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `rps` (sum of squared cumulative differences over `len(order) - 1` cut points, divided by `len(order) - 1`), add `"rps"` to `probability_metrics`, add `benchmark_interval` delegating to `paired_loss_interval`.
- [ ] **Step 4: Run** `pytest tests/test_rps.py tests/test_layer_backtest.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: ranked probability score and bookmaker benchmark helper`.

### Task 3: Fit and gate the model weight

**Files:**
- Modify: `backend/app/config.py` (`blend_max_model_weight: float = 0.35`, `market_first_enabled: bool = False`)
- Modify: `backend/app/modeling/layer_backtest.py` (replace the `anchor@w` stage in `fit_policies`, lines ~788 to 838)
- Modify: `backend/app/modeling/pipeline.py` (`MarketPolicy`, `market_policy`)
- Test: `backend/tests/test_blend_weight_fit.py`

**Interfaces:**
- Produces:
  - `layer_backtest.fit_model_weight(records: list[dict], market: str, max_weight: float, min_n: int) -> dict`. Each record has `block` (`"anchor_fit"` or `"report"`), `actual`, `date`, `model` (calibrated model probs) and `implied` (consensus probs or `None`). Returns `{"enabled": bool, "model_weight": float, "fit_n": int, "report_n": int, "loss_market": float | None, "loss_blend": float | None, "interval": list | None, "reason": str | None}`.
  - Config entry per market: `entry["blend"]` equal to that dict; `MarketPolicy.model_weight: float = 0.0` is `blend["model_weight"]` when `blend["enabled"]`, else `0.0`.
- Consumes: `poisson.blend_with_market` from Task 4 is not needed here; implement the mix inline in the fit with the same formula `normalise((1-w)*implied + w*model)` (write `_mix` as a small private helper and have Task 4 import it, so there is one formula).

- [ ] **Step 1: Write failing tests**:
  - `test_weight_is_zero_when_model_adds_nothing`: 150 synthetic fixtures where `implied` equals the true generating probabilities and `model` is noisier; result `enabled is False`, `model_weight == 0.0`.
  - `test_weight_is_positive_when_model_has_extra_signal`: synthetic outcomes drawn from a mix where the model carries independent signal; `enabled is True`, `0 < model_weight <= 0.35`, `interval[1] < 0`.
  - `test_below_sample_threshold_stays_zero`: 40 report records, `min_n=100`: `enabled is False`, `reason` mentions the count.
  - `test_weight_never_exceeds_max`: `max_weight=0.2` gives `model_weight <= 0.2`.
  - `test_policy_reads_blend_from_config`: `market_policy("1x2", {"markets": {"1x2": {"blend": {"enabled": True, "model_weight": 0.15}}}}).model_weight == 0.15`, and with `enabled False` it is `0.0`.
- [ ] **Step 2: Run** `pytest tests/test_blend_weight_fit.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `fit_model_weight`: grid `0.00` to `max_weight` step `0.05`; pick the best mean log loss on `anchor_fit` records that have `implied`; gate on `report` records with `paired_loss_interval` of blend versus `"market"` (add `r["market"] = implied` for the benchmark key); enabled only if interval upper bound `< 0`, `report_n >= min_n`, weight `> 0`. In `fit_policies` replace the anchor loop with a call to it, store the result under `decision["blend"]`, and set `decision["calibration"]["market_weight"]` to `0.0` (the old key stays readable). Extend `market_policy` and `MarketPolicy`.
- [ ] **Step 4: Run** `pytest tests/test_blend_weight_fit.py tests/test_layer_backtest.py -q`. Expected: PASS (update any `test_layer_backtest.py` assertion that reads the old `anchor` decision to read `blend`).
- [ ] **Step 5: Commit** `feat: fitted and gated model weight replaces the guessed market anchor`.

### Task 4: Serve market-first forecasts with a basis

**Files:**
- Modify: `backend/app/services/poisson.py` (`blend_with_market`, `forecast_basis`, `make_forecast`, `_projection` if it reads `validated`)
- Modify: `backend/app/modeling/pipeline.py` (`run_pipeline`: new keyword `market_first: bool = False`)
- Test: `backend/tests/test_market_first.py`

**Interfaces:**
- Consumes: `quotes.market_consensus`, `consensus_meta` (Task 1); `MarketPolicy.model_weight` (Task 3); `layer_backtest._mix` (Task 3).
- Produces:
  - `blend_with_market(model: dict, consensus: dict | None, model_weight: float) -> dict`: if `consensus` is falsy or `set(consensus) != set(model)` returns `dict(model)`; otherwise `normalise((1-w)*consensus + w*model)` with `w = min(max(model_weight, 0), settings.blend_max_model_weight)`.
  - `forecast_basis(consensus: dict | None, model: dict, model_weight: float) -> str`: `"model_only"` when no usable consensus (falsy or key mismatch); `"market+model"` when `model_weight > 0`; else `"market"`.
  - `Forecast.evidence["basis"]` (str), `evidence["model_weight"]` (float), `evidence["market_anchor"]` gains `"books"` and `"spread"`; `evidence["validated"]` is `True` only for `market+model` (gate passed).
  - `run_pipeline(..., market_first=False)`: when `True` and `implied` is usable, skip the `support`, `form`, `h2h` and `anchor` stages and skip temperature; return the model probabilities unchanged so `make_forecast` can blend. `mismatch` and `corners_form` still shape the model means (they change `lh`/`la`, not a post-hoc probability), and the withhold-only screens are untouched.

- [ ] **Step 1: Write failing tests** (reuse `fixture`, `forecast`, `prices` from `test_model_engine.py`):
  - `test_blend_zero_weight_returns_consensus_exactly` and `test_blend_clamps_to_max` (`model_weight=0.9` gives the same result as `0.35`).
  - `test_blend_key_mismatch_returns_model`.
  - `test_forecast_basis_values` for the three cases.
  - `test_forecast_with_prices_is_market_basis`: `market_first_enabled=True`, two books priced for 1x2: `evidence["basis"] == "market"`, `calibrated` equals the consensus within 1e-9, `evidence["validated"] is False`.
  - `test_forecast_without_prices_is_model_only`.
  - `test_incomplete_market_is_model_only` (one outcome missing).
  - `test_demo_fixture_is_model_only`.
  - `test_flag_off_keeps_current_behaviour`: `market_first_enabled=False` gives today's numbers (capture current output of a seeded fixture as the expected values).
  - `test_market_plus_model_when_weight_positive`: monkeypatch `market_policy` to return `model_weight=0.2`: `basis == "market+model"` and `calibrated` lies between consensus and model.
- [ ] **Step 2: Run** `pytest tests/test_market_first.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the functions and the `make_forecast` branch behind `settings.market_first_enabled`; compute `implied` before the pipeline as now; when market-first and usable, set `probabilities = blend_with_market(raw_after_pipeline, implied, policy.model_weight)`; `lower` still comes from `lower_bounds` on the final probabilities. When the flag is off, keep today's computation unchanged and write `evidence["basis"] = "model_only"` (the old behaviour is a model forecast). Artifact-served forecasts follow the same branch.
- [ ] **Step 4: Run** `pytest tests -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: market-first forecasts with a basis`.

### Task 5: Basis-aware screening, ranking and campaign eligibility

**Files:**
- Modify: `backend/app/services/quotes.py` (`screen_selection`)
- Modify: `backend/app/services/board.py` (`Candidate`, `rank_score`, `candidates_for`)
- Modify: `backend/app/services/campaigns.py` (`SlipPick`, `_match_ranked_picks`, `_cached_ranked_picks`, lines ~242, 285, 321, 686, 907, 1023, 1183)
- Test: `backend/tests/test_board.py`, `backend/tests/test_campaign_rules.py`

**Interfaces:**
- Produces:
  - `Candidate.basis: str = "model_only"` (last field, defaulted so existing positional constructors still work); `Candidate.tested` becomes `basis == "market+model"` at construction in `candidates_for`; `public()` includes `basis`.
  - `rank_score(p, odds, tested, enough, good_value, basis: str = "model_only") -> float`: penalties apply only when `basis == "model_only"`.
  - `SlipPick.basis: str = "model_only"`; `SlipPick.validated` stays for compatibility.
  - `screen_selection(...)`: when `forecast.evidence.get("basis") == "market"` skip `insufficient_data`, `model_not_validated`, `insufficient_value`, `h2h_conflict` and the model-derived withholds (`mismatch_under_reason`, `goals_over_reason`, `selection_preference`), and compare `odds_too_long` against the consensus probability rather than `raw`; `market+model` keeps all current checks except `model_not_validated`. All other checks (kickoff, staleness, quote identity, `invalid_probability`, `book_disagreement`) apply to every basis.
  - Campaign eligibility: a pick passes `campaign_require_validated` when `basis in ("market", "market+model")` or `validated`.

**Spec deviation to flag in the commit message:** the spec says the lower-bound EV rule is unchanged. For `market` picks that rule cannot pass by construction (price times de-vigged probability is about 1 minus the margin), so it would exclude every market leg. This task skips the EV rule for `market` basis only. The 70% floor (`MIN_P`), price window and price-age rules are unchanged.

- [ ] **Step 1: Write failing tests**:
  - `rank_score(0.70, 1.60, False, False, False, basis="market") == rank_score(0.70, 1.60, True, True, False)`.
  - `rank_score(..., basis="model_only")` keeps the two `-0.05` penalties (existing test stays green).
  - A `market`-basis forecast with 72% consensus and a fresh price is eligible in `_match_ranked_picks` and appears on the board with `basis == "market"` and `tested is False`.
  - A `market` pick below 70% is excluded by `MIN_P`; one priced at 1.15 is excluded by the price window.
  - A forecast with no `basis` key in evidence behaves as `model_only` (still needs `validated` or the early-estimate switch for campaigns).
  - A corners `model_only` pick stays hidden without `include_unvalidated`.
  - A slip built from `market` legs has odds equal to the product of its legs and distinct matches (extend the existing closest-slip test with `basis="market"` candidates).
- [ ] **Step 2: Run** `pytest tests/test_board.py tests/test_campaign_rules.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** per the interfaces; write `basis` into campaign leg evidence dicts (the dicts at campaigns lines ~907 and ~1023: add `"basis": c.basis` per leg) and into the `ranked-closest-v1` evidence policy text.
- [ ] **Step 4: Run** `pytest tests -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: rank and select picks by basis; market legs eligible for campaigns`.

### Task 6: API schema and app labels

**Files:**
- Modify: `backend/app/schemas.py` (each model carrying `validated`, lines ~54, 96, 108, 269: add `basis: str = "model_only"`)
- Modify: `src/types/football.ts` (the four `validated?: boolean` sites: add `basis?: 'market' | 'market+model' | 'model_only'`), `src/api/client.ts:260`
- Modify: `src/lib/campaignBuilder.ts` (`COPY`, new `basisLabel`)
- Modify: `src/components/soccer/MatchCard.tsx:125`, `CandidateMarkets.tsx:47`, `CampaignComposer.tsx:458,495`, `src/components/board/PickCard.tsx`, `SlipCard.tsx`, `src/screens/BestPicksScreen.tsx:41`, `CampaignDayBoard.tsx:257`
- Test: `src/lib/__tests__/campaignBuilder.test.ts` (match the existing test location with `npm test`; create beside current lib tests if none)

**Interfaces:**
- Produces: `basisLabel(item: { basis?: string; validated?: boolean }): { label: string; tone: 'good' | 'warn' | 'neutral' }`:
  - `market` gives `{ label: 'Bookmaker implied', tone: 'neutral' }`
  - `market+model` gives `{ label: 'Bookmaker + our model', tone: 'good' }`
  - anything else (including missing) gives `{ label: 'Early estimate: ' + COPY.earlyHint, tone: 'warn' }`
  - `COPY.tested` is used only when `validated` is true and basis is `market+model`.
- Copy rule: no component says "our model says" for a `market` pick. The Picks filter chip "Tested on past results" becomes "Bookmaker backed" and selects `market` and `market+model`.

- [ ] **Step 1: Write failing tests** for `basisLabel` (four cases above plus missing basis) and for the filter predicate used by `BestPicksScreen`.
- [ ] **Step 2: Run** `npm test`. Expected: FAIL.
- [ ] **Step 3: Implement** the schema fields, types, `basisLabel`, and replace every `validated ? COPY.tested : ...` ternary with `basisLabel`. Keep `StatusChip`; no new tokens.
- [ ] **Step 4: Run** `npm run typecheck && npm test`, then `cd backend && pytest tests -q`. Expected: all PASS. Then run `npx expo export --platform web` and confirm it completes without errors.
- [ ] **Step 5: Commit** `feat: show pick basis in the app`.

### Task 7: Backtest, results and rollout

**Files:**
- Modify: `backend/app/modeling/layer_backtest.py` (report: add `basis_table` and RPS per family, bookmaker benchmark with `benchmark_interval`)
- Modify: `backend/app/config.py` (`market_first_enabled` default, `devig_method` default)
- Modify: `backend/MODEL_REWORK.md` (new "Round 5: market-first" section)
- Test: `backend/tests/test_layer_backtest.py`

**Interfaces:**
- Consumes: everything above. Produces the report block per family: n priced settled fixtures, log loss, Brier, RPS for `bookmaker` (pure consensus), `served_before` (current stack), `served_after` (market-first with fitted weight), `raw_model`; paired intervals of each against `bookmaker`.

- [ ] **Step 1: Write failing test**: the report for a small synthetic priced set contains `rps`, a `bookmaker` row, and an interval for `served_after` versus `bookmaker`.
- [ ] **Step 2: Run** `pytest tests/test_layer_backtest.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the report additions. Run the real backtest: `cd backend && python -m app.modeling.cli` with the layer-backtest command used in `MODEL_OPERATIONS.md` (read it for the exact invocation), writing to `.local/backtests/round5.json`. Run it twice, once per `devig_method`, and set the `devig_method` default to the lower log loss (proportional if within 0.001).
- [ ] **Step 4: Decide the flag from evidence.** If `served_after` log loss is not worse than `served_before` on every family (interval upper bound not above zero), set `market_first_enabled = True`; otherwise leave `False` and stop to report. Record the numbers, weights fitted (expected: `0.0` for most families), and the de-vig choice in `MODEL_REWORK.md` in plain language, including where we still lose to the bookmaker.
- [ ] **Step 5: Final verification** (repo root and `backend/`): `npm run typecheck`, `npm test`, `npx expo export --platform web`, `cd backend && pytest tests -q`. All must pass.
- [ ] **Step 6: Commit** `feat: market-first rollout and round 5 results`.
