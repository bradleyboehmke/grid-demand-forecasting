# Cold snap: January 2025's arctic outbreak

**Stage 5, monitoring.** Performance degrades: the champion's errors about double for ERCOT and PJM while the operators' own forecasts hold.

```bash
uv run python -m grid_forecast.scenarios cold-snap
```

The scenario goes back to Monday 2025-01-06. The training pipeline makes a champion from the data before that day, as the Monday retrain would have, and the daily job runs each issue date from 2025-01-06 to 2025-01-26. Nothing is faked: the weather forecasts and demand are the snapshot's.

## What breaks

The champion trained on February to November 2024, because the archived weather forecasts start in February 2024. It has never seen deep cold. On 19 to 22 January an arctic outbreak reached Texas and the East:

| Model forecast MAPE (%) | ERCOT | PJM | CAISO |
|---|---|---|---|
| On the champion's holdout, when it was judged | 3.7 | 5.4 | 3.9 |
| Last two weeks, 12 to 25 January | 9.0 | 10.4 | 2.5 |
| Worst day | 25.6 (20 Jan) | 22.0 (21 Jan) | 5.4 |
| Operator forecast, last two weeks | 3.4 | 3.1 | 8.2 |

The model forecast too low, by 11,000 to 18,000 MW a day for ERCOT and 20,000 to 29,000 MW for PJM at the worst. A tree model can't forecast past the coldest hours it trained on: its forecasts level off where demand keeps climbing. California missed the cold, and CAISO's errors stayed low. The operators forecast the cold well: on those days the model forecast and the operator forecast differ by 20 to 32%, past the review queue's 15% ([`config/review.yaml`](../../config/review.yaml)), so a person reviewing would have been asked about them.

This is degradation, not a data fault: the inputs are right, and the model has never seen anything like them.

## Where to look

- **The monitoring app**: `GRID_FORECAST_STATE=scenarios/cold-snap/state uv run streamlit run app/streamlit_app.py`. Monitoring's daily MAPE panels show ERCOT and PJM spiking against flat operator forecasts.
- **The performance report**, `scenarios/cold-snap/state/reports/performance.html`: errors over the last two weeks, with the model forecasting too low. The scenario writes no drift report: its fixed reference, the snapshot's holdout, comes almost two years later.
- **The prediction log**, `scenarios/cold-snap/state/predictions/prediction_log.parquet`.
- **The champion's run** in the MLflow UI: `uv run mlflow ui --backend-store-uri sqlite:///scenarios/cold-snap/state/mlflow.db`. Its holdout MAPE is the "when it was judged" row above.

To try: change `COLD_SNAP` in [`scenarios.py`](../../src/grid_forecast/scenarios.py) to a year later, `(date(2026, 1, 5), date(2026, 1, 25))`, and see how a champion that has seen a winter does.
