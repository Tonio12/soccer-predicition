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
