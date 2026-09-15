# Multi-market prediction model plan

Planning proposal — September 15, 2026. No model implementation or promotion is included in this document.

## Objective and existing decisions

For each upcoming fixture, estimate the probabilities of supported bookmaker outcomes from team performance, opposition, venue and recent head-to-head evidence. Compare available lines across markets and build one daily combination whose individual selections meet the user's 70% model-probability minimum and whose actual multiplied odds reach the requested target (currently up to 10% above it). Use distinct fixtures and a single bookmaker. Retain the latest stored prices without a 30-minute expiry. Never raise probabilities or include a lower-probability leg to force a target.

Historical validation remains a model-development tool, not a prerequisite that blocks all baseline campaign predictions. Clearly distinguish baseline, retrospectively evaluated and prospectively evaluated probabilities. No performance target is promised before measurement.

## Current implementation gaps

- The API-Football Pro account and access to older fixture statistics have been verified; the former Free-plan date restriction is resolved.
- Statistics ingestion currently retains total shots, shots on target, corners, goal kicks and optional xG. It discards the other requested fields.
- Two team records currently make a fixture count as complete even if individual fields are absent. Replace this with field-level coverage so expanding the schema can backfill existing records.
- Automatic collection still has small per-request budgets and cooldowns designed around the Free plan. Move bulk collection to a resumable worker; public page requests should read cached state and request refresh work, not wait for a historical backfill.
- Serving falls back to competition-specific, time-weighted count rates. Optional fitted features currently include rest, limited xG and externally supplied lineup strength. There is no comprehensive recent-form or H2H feature table.
- Domestic history is not automatically a valid strength comparison for cup games. Competition normalization and cross-competition transfer need explicit treatment.
- Campaign construction already handles the 70% per-leg floor and multiple lines, but unsupported market semantics and data gaps still reduce coverage.

## 1. Data foundation

Keep provider fixture/team IDs alongside verified internal mappings. Fetch fixture history, per-fixture statistics and H2H fixtures, then deduplicate by provider fixture ID. H2H data is an additional view of historical fixtures, not a second copy of the same observations.

Retain the raw payload and normalized fields for both teams:

- Goals and regulation-time score.
- Corners.
- Total/on-target/off-target/blocked shots and shots inside/outside the box.
- Possession, attempted/completed passes, passing accuracy.
- Fouls, offsides, yellow/red cards.
- Goalkeeper saves and free kicks.
- xG when present. Goal kicks remain a separate field from free kicks.

Store percentages consistently and preserve nulls. Missing corners are not zero corners. Validate nonnegative counts and percentage ranges; flag inconsistencies without assuming every provider's shot categories have identical definitions. Store match duration/period and exclude extra time from regulation-time models.

Record kickoff, collection time, provider update time when supplied, and observation revision. Never substitute collection time with a fabricated original publication time.

Build a coverage matrix by competition, season, team and field. Consult provider coverage flags, then verify actual returned fields. Revisit formerly failed requests after the plan upgrade. Do not retry fields indefinitely where the provider supplies no coverage.

Initial collection order: today's participants, next seven days, then two completed seasons plus the current season for the best-covered supported competitions. The two-season target is a starting scope, not an assertion that every competition has that coverage. Pool broader history as coverage permits.

Use a persistent queue, request deduplication and shared quota accounting. A proposed initial budget is at most 6,000 of the 7,500 daily calls for backfill, preserving capacity for live operations; use actual remaining quota and per-minute headers. Retry transient failures with backoff, and report permission/coverage failures separately. Do not refetch unchanged historical fixtures on every page load.

## 2. Pre-match feature table

Construct one feature snapshot per fixture and decision time. A fixture's own final statistics are targets, never inputs to its pre-match prediction.

For each team compute recent 5-, 10- and 20-match summaries, longer-term rates and exponentially weighted trends. Include venue-specific performance, statistics produced and conceded, variation, missingness and effective sample size. Tune recency windows/decay on chronological development data.

Normalize against competition/season environment and opponent strength. Estimate strength from prior fixtures only. Newly promoted teams and cross-competition fixtures need pooling and explicit uncertainty; never silently treat an unknown team as well measured.

H2H features: recent direct-meeting goal/corner/shot patterns, home/away orientation, dates and sample counts. Downweight older meetings and shrink sparse samples toward current team/league estimates. Learn whether H2H adds value instead of assigning an arbitrary percentage of confidence. Do not double count direct meetings in team history.

Other context: days of rest, fixture congestion and, later, genuinely available pre-match injuries/lineups. Historical lineup data may be used only under a decision-time availability contract; a confirmed lineup is not known a day before kickoff.

## 3. Models and probability consistency

Use a shared feature pipeline with separate model families:

- Goals: extend the current regularized goal-count baseline and compare Poisson/Dixon–Coles candidates with richer covariates. A coherent home/away score distribution produces 1X2, BTTS, totals and team totals.
- Corners: model home/away corner counts and their dependence; compare Poisson and negative-binomial candidates and check interval/tail coverage. Derive total/team over-under probabilities from count distributions.
- Shots: separate distributions for total shots and shots on target, with consistency checks and shared attack/defence context. Do not combine marginal outputs as if nested statistics were independent.
- Cards/fouls/offsides/saves/free kicks: collect now as potential predictors. Add standalone outcome models only after coverage and exact bookmaker/settlement contracts are implemented. Yellow/red-card treatment and card points must not be conflated.

A gradient-boosted candidate can learn interactions among performance variables; compare it with the simpler baseline. For count markets, predict a coherent count distribution or reconcile ordered cumulative probabilities before converting to lines. Do not publish independently calibrated lines that imply P(under 2.5) > P(under 3.5).

Use ablation experiments: baseline; +shots/pressure; +possession/passing; +discipline; +H2H; +optional lineup context. Retain features based on out-of-sample benefit and coverage, not availability alone. No hand-built sum of correlated indicators presented as a probability.

## 4. Evaluation without the previous availability deadlock

Maintain distinct evaluation modes:

1. Reconstructed historical research: use only earlier completed fixtures to create each later fixture's inputs. Imported final statistics may contain corrections; disclose that their original publication state is unknown. If a conservative post-match availability lag is assumed, store it as an assumption in the research dataset, never overwrite immutable source timestamps. Assess sensitivity to the lag and corrections.
2. Prospective replay: use actually timestamped observations and forecasts collected by this service. This supports stronger statements about what the app genuinely knew at the time.

Split by kickoff date into chronological training, tuning, calibration and untouched final-test blocks. Keep every market and alternate line for a fixture in the same block; fit imputers, strength ratings and calibration within their proper cutoffs. Never random-split correlated lines or count them as independent matches.

Measure log loss, Brier score, probability calibration, count-distribution coverage and sample size per competition/market. Specifically measure observed performance of the 70–79%, 80–89% and 90%+ groups with uncertainty. Compare to the existing baseline; compare with bookmaker probabilities only where genuine archived quotes exist. Do not require unavailable historical prices for evaluating prediction accuracy. Return/odds-based backtests require historically valid prices and must be reported separately.

Begin with baseline forecasts visibly labeled. Replace them market-by-market with candidates supported by evaluation. Evaluation never fabricates a validated label just to fill the campaign.

## 5. Daily selection and explanations

Daily fixtures -> cached team/H2H evidence -> feature snapshots -> market distributions -> probabilities for every supported quoted line -> 70% per-leg filter -> distinct-match, same-book target combination.

Show all eligible alternatives as well as the chosen ticket so users can see why a goals, corner or win selection was selected. Display model probability separately from data coverage/reliability, quote timestamp, model version and main evidence. State exact reasons for exclusion: below threshold, missing statistics, missing odds or unsupported settlement rules.

Keep the latest stored odds policy and frozen published selections. Refreshing predictions must not rewrite existing selected prices or history. Changes before kickoff should produce a versioned replacement rather than silently altering published evidence.

Rank combinations by estimated joint success within the target range. One selection per fixture avoids direct same-match overlap but does not establish independence across fixtures; display products of marginal probabilities as an independence approximation. Do not invent correlation discounts without evidence. More legs do not make the whole ticket 70% likely.

## Delivery sequence and acceptance

1. Coverage/import milestone: expanded fields, raw evidence, field-level completeness, Pro-aware queue and a coverage report for today's teams. Verify missing-vs-zero, ID mapping, extra-time exclusion, quota handling and repeat-run deduplication.
2. Feature milestone: time-correct rolling, venue, opponent and H2H snapshots. Verify no future fixture leakage, no H2H double counting, robust sparse-team and cross-competition handling.
3. Initial models: goals/1X2/BTTS, corners and shots. Produce coherent line probabilities, baseline comparisons, calibration reports and versioned artifacts. Benchmark one richer candidate against the baseline before expanding complexity.
4. Product integration: show evidence coverage and candidate alternatives, run daily selection with the existing 70% policy, and verify all published legs satisfy it using genuine prices.
5. Expansion: discipline and other markets, lineup inputs and better dependence models only when data and experiments support them.

The first milestone should precede further model complexity: report exactly which historical fields and team samples are available, rather than mistaking a paid subscription for an already populated training dataset.

## References

- API-Football endpoints, coverage and statistics: https://www.api-football.com/news/post/how-to-get-started-with-api-football-the-complete-beginners-guide
- Probability calibration: https://scikit-learn.org/stable/modules/calibration.html
- Chronological evaluation: https://scikit-learn.org/stable/modules/cross_validation.html
- Gradient boosting candidate: https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.HistGradientBoostingClassifier.html
