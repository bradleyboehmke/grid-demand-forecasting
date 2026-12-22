# Observed weather: better offline, worse in production

**Stage 8, whole system: the architectural teardown.** A variant trained on observed weather, not archived forecasts. It beats the champion on the holdout, the promotion gate promotes it, and in production it forecasts worse than the champion it replaced.

```bash
uv run python -m grid_forecast.scenarios observed-weather
```

The scenario goes back to 1 February 2026, when the team has demand through 31 January. It runs the training pipeline twice on that demand:

1. On the archived weather forecasts, as the system does ([ADR 0001](../../docs/adr/0001-weather-from-previous-runs-archive.md)). This makes the champion.
2. On observed weather, `data/snapshot/weather_observed.parquet`. This makes the variant. Observed weather is what actually happened, and it looks like cleaner data than a forecast.

Then it scores the variant as it would forecast in production. The daily job builds features at the issue time, 13:00 US Eastern the day before the target day. The target day hasn't happened yet, so the job has only weather forecasts. Nothing is faked: the demand, the weather forecasts and the observed weather are the snapshot's.

## What breaks

Holdout MAPE (%), the 42 target days from 21 December 2025 to 31 January 2026:

| Operator | Champion, weather forecasts | Variant, observed weather (offline) | Champion, observed weather | Variant, weather forecasts (in production) |
|---|---|---|---|---|
| ERCOT | 4.70 | 4.07 | 4.65 | 5.14 |
| PJM | 4.57 | 4.23 | 4.39 | 4.74 |
| PSCO | 6.02 | 5.72 | 6.09 | 5.91 |
| NEVP | 3.35 | 3.62 | 4.99 | 3.97 |
| CAISO | 3.22 | 3.23 | 3.26 | 3.29 |
| SRP (not gated) | 5.13 | 5.27 | 4.83 | 10.77 |
| **Mean, gated** | **4.37** | **4.17** | **4.67** | **4.61** |

- **Offline, the variant looks better:** 4.17% against the champion's 4.37%. But its holdout gives it the observed weather for each target hour, so the forecast's error never reaches the model. The score counts that error as the model's skill.
- **The gate is fooled the same way.** In the variant's run, the pipeline scores both models on what it was given: observed weather. The champion was trained on forecasts, and on observed weather it does worse: 4.67%. The variant wins by 0.5 points, no operator is more than 10% worse, and it becomes champion.
- **In production, it's worse:** 4.61% against the 4.37% of the champion it replaced. ERCOT goes from 4.70 to 5.14. SRP, which the gate leaves out, doubles.

Nothing here is a bug the tests could catch. Every step works as designed. The flaw is in the design: the variant is trained and judged on data the system will never have when it forecasts. This is training–serving skew, the reason ADR 0001 trains on forecasts made 48 hours before each hour.

**The effect is small and depends on the window.** With `TRAINED_THROUGH` set to the last day of other months:

| Trained through | Champion, weather forecasts | Variant, observed weather (offline) | Champion, observed weather | Variant, weather forecasts (in production) | Gate |
|---|---|---|---|---|---|
| 2025-01-31 | 5.06 | 5.03 | 5.46 | 5.18 | promoted |
| 2025-07-31 | 4.79 | 4.72 | 5.47 | 4.91 | promoted |
| 2025-08-31 | 4.33 | 4.20 | 5.35 | 4.34 | promoted |
| 2025-09-30 | 4.49 | 4.18 | 5.45 | 4.40 | promoted |
| **2026-01-31** | **4.37** | **4.17** | **4.67** | **4.61** | **promoted** |
| 2026-06-30 | 4.85 | 4.73 | 5.08 | 4.88 | promoted |
| 2026-07-31 | 5.14 | 5.15 | 5.51 | 5.01 | promoted |
| 2026-08-31 | 4.72 | 4.89 | 5.19 | 4.86 | refused |
| 2026-09-30 | 5.00 | 4.74 | 5.48 | 4.74 | promoted |
| 2026-11-30 | 3.89 | 3.99 | 3.90 | 4.02 | refused |

These are gated means. The gate promoted the variant in 8 of the 10 windows. In 5 of the 10 the variant was better offline and worse in production. In 7, its offline score was better than its score in production. The champion, scored on observed weather, did worse in every window. The scenario uses 2026-01-31, where the gap is widest. The failure that repeats is in the evaluation, not in the size of the error: an offline score, and a gate, that can't see that in production the model gets only weather forecasts.

## Where to look

- **The two training runs** in the MLflow UI: `uv run mlflow ui --backend-store-uri sqlite:///scenarios/observed-weather/state/mlflow.db`. Version 1 is the champion. Version 2, the variant, passed the gate, and the alias `champion` moved to it. The variant's run logs a `mape.champion.*` metric for each operator: the champion scored on observed weather.
- **The pipeline's evaluation**, `run` in [`pipeline.py`](../../src/grid_forecast/pipeline.py): the candidate and the champion are scored on the holdout built from the weather forecasts or observed weather the pipeline was given.
- **The rule** in the docstring of [`features.py`](../../src/grid_forecast/features.py), and why it holds, in [ADR 0001](../../docs/adr/0001-weather-from-previous-runs-archive.md).

To try: set `TRAINED_THROUGH` in [`scenarios.py`](../../src/grid_forecast/scenarios.py) to `date(2026, 11, 30)`, the snapshot's own holdout. In late November the variant doesn't even look better offline, and the gate refuses it. Then ask what in the architecture would have caught the variant in January.
