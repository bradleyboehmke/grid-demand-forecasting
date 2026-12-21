# Drifted batch: cloud cover arrives as a fraction

**Stage 5, monitoring.** The drift report flags an input that raw validation let through, while the forecasts barely move.

```bash
uv run python -m grid_forecast.scenarios drifted-batch
```

The scenario registers the level-0 model as champion and replays the daily job over the snapshot's last two weeks, issue dates 2026-11-16 to 2026-11-29. It's the replay notebook 6 runs, with one change: from 2026-11-16 the weather forecasts report cloud cover as a fraction of the sky, 0 to 1, where Open-Meteo reports a percent, 0 to 100. A new weather source, or a changed request, could send that.

## What breaks

Drift against the snapshot's holdout, the fixed reference ([`config/monitoring.yaml`](../../config/monitoring.yaml)):

| Input | Replay as in notebook 6 | This batch | Threshold |
|---|---|---|---|
| lagged demand (4 columns) | 0.03 | 0.03 | 0.1 |
| temperature (3 columns) | 0.59 to 0.69 | 0.59 to 0.69 | 0.1 |
| `relative_humidity_2m` | 0.11 | 0.11 | 0.1 |
| `cloud_cover` | 0.05 | **1.07** | 0.1 |

The temperatures and humidity drift with the season every late November, and notebook 6 explains why that's no fault. Cloud cover never drifts that way. Here it does, and it takes the share of drifted columns to 5 of 9, over Evidently's dataset-drift share of half.

Raw validation didn't catch it: 0 to 1 is inside the 0 to 100 range in `config/validation.yaml`. The model forecast's MAPE moves by 0.1 to 0.3 points, because cloud cover matters little to demand. Drift says where to look. Performance says whether it mattered. The cause is still upstream and still needs fixing.

## Where to look

- **The drift report**, `scenarios/drifted-batch/state/reports/drift.html`: `cloud_cover`'s distributions, current against reference.
- **The performance report**, `scenarios/drifted-batch/state/reports/performance.html`, beside the one notebook 6 shows.
- **The reference**, `drift_reference` in [`monitor.py`](../../src/grid_forecast/monitor.py): built from the committed snapshot, so a bad batch changes only what is compared with it.

To try: write a rule for `config/validation.yaml` that would catch cloud cover sent as a fraction, and find the real hours it would wrongly fail. Clear skies are 0% either way.
