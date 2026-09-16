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

## League standings

The fitted model knew nothing about the table. Its only contextual inputs were an xG
differential and a rest-days differential, and the pooled fit ignored even those:
`train_pooled` set every row's features to an empty mapping, and `_pooled_grids` scored
fixtures without passing features at all, so a coefficient could not have been used.

Standings are now derived from our own result ledger rather than the provider's
standings endpoint, which only reports the table as it looks today and so cannot score
a fixture from an earlier season. `season_start` finds the break in each competition's
own calendar instead of assuming a July-to-June year, because Brasileirão and
Libertadores run inside one calendar year.

The first measurement said standings made the model worse. That was wrong, and the
reason is worth recording: `results_as_of` returns the *newest* observation for a match,
so after the archive backfill each historical result reported its ingest run as its
availability. The table was therefore empty for all but 7 of 1,172 test fixtures, the
feature was absent exactly where it was being scored, and the comparison measured
nothing. `standings_rows` reads first availability instead.

With the table correct, on 1,172 held-out fixtures:

| Features | Tune log loss | Test log loss | Test Brier | Paired 95% vs baseline |
| --- | --- | --- | --- | --- |
| none | 1.0077 | 1.0368 | 0.6236 | [−0.0269, −0.0032] |
| ppg_delta | 1.0053 | 1.0313 | 0.6193 | [−0.0338, −0.0062] |
| ppg_delta + gd_delta | 1.0046 | **1.0306** | 0.6187 | [−0.0341, −0.0071] |
| position_delta | 1.0069 | 1.0325 | 0.6201 | [−0.0318, −0.0058] |

Selection is on the tune block, which picks `ppg_delta + gd_delta`; that set is also
best on test. Position is the weakest of the three, which is expected: it throws away
the margin between adjacent teams. Rates are shrunk toward the competition mean by four
matches of prior, and a side with fewer than three matches played carries no standing
feature at all rather than a fabricated average.

The promoted pooled fit now serves 1x2 at 1.0302 against a 1.0515 baseline, paired 95%
interval [−0.0335, −0.0085]. Goal totals still fail and stay on the baseline.

## What is still open

Newly promoted teams still have no fitted attack or defence rating; `expected_counts`
falls back to zero for both. The standings features soften this, since a promoted side
does carry a points rate once three matches are played, and Barcelona moved from 70.5%
to 73.9% against a book price of 90.0%. The residual gap is not closed. Racing is also
why that fixture is not selectable for a campaign: with five matches in our sample
against a floor of eight, screening returns `insufficient_data` regardless of the
probability. Their Segunda record is not ingested.

Corners and shots have no model at all. Every artifact belongs to the `goals` family,
so those markets are served by a plain Poisson over counts with nothing held out to
check it, and corners carry ten lines per fixture against seven for goals. On a 2.00
target the screen therefore fills with corners: they are the only prices that multiply
to the band, and they are the least validated thing we publish. See the selection audit
for 16 September, where 19 of 33 surviving selections were corners.

Model inputs still missing entirely: injuries, suspensions and confirmed lineups (the
`FeatureObservation` hook exists but nothing supplies it), and Europa League coverage
along with the EFL below the Championship.

The goals family has no validated model. Pooling team ratings helps the result and not
the totals, which suggests goal counts need shot or xG structure rather than more
history.

Pre-kickoff prices are only now accumulating. Until roughly 300 priced fixtures have
settled, `fit_calibration` cannot fit `market_weight`, the promotion market benchmark
cannot be judged, and the anchor weight remains unvalidated.
