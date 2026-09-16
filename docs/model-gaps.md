# Why model probabilities sat below the market

Investigation — September 15, 2026. Trigger: Barcelona were priced at 1.06 for the home
win against Racing (90.1% after removing the bookmaker margin) while the served
probability was 60.3%.

The gap was systematic, not specific to that fixture. Across the seventeen upcoming
fixtures that had both a price and a forecast, the served probability was below the
no-vig price on sixteen, and the shortfall grew with the bookmaker's confidence:
−8.5 points on longshots, −9.0 in the 50–65% band, −16.2 at 65–75% and −22.0 above 85%.
A one-sided, monotone gap is the signature of over-shrinkage, not of noise.

## What was actually wrong

The fitted league-wide model could never be served. Every result observation carried
an `available_at` of the ingest run rather than of the match, with a median lag of 254
days between kickoff and recorded availability. Every chronological training query
therefore returned zero rows, `train_candidate` raised "Historical availability does
not support this backtest", no artifact existed, and `_promoted_artifact` returned
`None` for every fixture. Serving fell back to `baseline()` on a twelve-match,
two-team sample for every match in the product, and the fitted calibration —
including its market blend — was dead code.

That fallback cannot express a heavy favourite. Replayed over 3,074 historical
fixtures it put only two above 80% and four above 75%, with a ceiling of 80.3%. The
fitted Dixon-Coles family scored on the same 1,613 fixtures reached 92.6% at the top,
placed 44 fixtures above 75%, and beat the fallback on 1x2 log loss 1.0084 against
1.0452.

The fallback also shrank each team's rate toward the mean of the two teams' own
matches rather than toward the competition. For Barcelona v Racing that meant an away
goals prior of 1.88 — a figure inflated by Barcelona's own away scoring — applied to
Racing at Camp Nou.

## What was refuted

Lowering the shrinkage prior looked like the obvious fix and is wrong. Barcelona's own
home record carried only 33.8% of its estimate against a prior weight of eight, and
sweeping the prior downward did reproduce the market for that one fixture (87.2% at a
prior of 0.5). Scored over 6,001 fixtures it is worse in every market, monotonically:
1x2 log loss rises from 1.0388 at prior 8 to 1.0933 at prior 0.5. A five-game home
average of 3.56 goals is noise, not a rate. The prior stays at eight.

## Changes and their evidence

| Change | Status |
| --- | --- |
| `baseline()` shrinks toward the competition mean (`league_means`) | Validated on 6,001 fixtures: 1x2 log loss 1.0478 → 1.0388, BTTS 0.6966 → 0.6927, over/under 2.5 0.6941 → 0.6903 |
| Archived results dated from the fixture (`result_settle_minutes`, `backfill_result_availability`) | Unblocks training; chronological queries return data for the first time |
| History extended to `history_seasons` completed seasons | 4,157 → 7,271 finished matches; held-out test blocks 92–221 instead of 58–102 |
| Market anchoring (`market_anchor_weight`) | **Not validated.** Only seven finished fixtures have a pre-kickoff price, so the weight of 0.25 is a judgement, not a fit |
| Promotion no longer blocked when no market benchmark exists (`promotion_require_market_benchmark`) | Held-out evidence against the baseline is still required; artifacts record `market_benchmark: unavailable` |
| `latest_batches` and `_latest_forecasts` resolve the newest rows in the database instead of loading a fixture's whole ledger | `/v1/matches` fell from about 7s to about 2s; the busiest fixture held 1,242 forecasts and 3,418 snapshots |

## The pooled fit

Per-competition training could not clear the gate. The fitted model won on point
estimate in eight of ten competitions, but with 92–221 held-out fixtures per league
only Eredivisie produced an interval clear of zero ([−0.0778, −0.0149] on 120
fixtures). That is statistical power, not a defect, and a fourth season is outside the
provider plan.

`train_pooled` fits one model across every competition instead. Teams meeting in
continental competition keep the ratings comparable, and the held-out block grows to
1,163 fixtures. On that block the pooled Dixon-Coles fit passes conclusively for the
match result and fails for the goal totals:

| Market | Model | Baseline | Paired 95% interval |
| --- | --- | --- | --- |
| 1x2 | 1.0354 | 1.0501 | [−0.0262, −0.0043] |
| BTTS | 0.6871 | 0.6808 | [0.0000, 0.0119] |
| over/under 1.5 | 0.5171 | 0.5147 | [−0.0064, 0.0102] |
| over/under 2.5 | 0.6850 | 0.6797 | [−0.0017, 0.0121] |
| over/under 3.5 | 0.6184 | 0.6164 | [−0.0062, 0.0104] |

So `_promoted_artifact` now resolves per market: a model serves only the markets it
validated, and the goal totals stay on the baseline. A model promoted with no
prospective validation at all, such as one evaluated on reconstructed history, still
serves every market and is labelled unvalidated, as before.

All eleven competitions now serve the pooled model for 1x2. Barcelona reads 70.5%
published, from a fitted 73.9% and expected goals of 2.78–1.03.

## What is still open

Newly promoted teams have no fitted rating. `expected_counts` falls back to zero for
attack and defence, so Racing is modelled as an average La Liga team; the market's
90.1% reflects a side clearly below average, which no current code path can express.
Racing is also why that fixture is still not selectable for a campaign: with five
matches in our sample against a floor of eight, screening returns `insufficient_data`
regardless of the probability. Their Segunda record is not ingested.

The goals family has no validated model. Pooling team ratings helps the result and not
the totals, which suggests goal counts need shot or xG structure rather than more
history.

Pre-kickoff prices are only now accumulating. Until roughly 300 priced fixtures have
settled, `fit_calibration` cannot fit `market_weight`, the promotion market benchmark
cannot be judged, and the anchor weight remains unvalidated.
