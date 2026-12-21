# Invalid data: a refresh that fetched a week twice

**Stage 2, data.** Raw validation's batch rules stop the training pipeline before anything trains.

```bash
uv run python -m grid_forecast.scenarios invalid-data
```

The scenario writes a refresh like the one `python -m grid_forecast.refresh` writes to `data/live/`, except that it starts a week too early: it holds the snapshot's last seven Data Dates, 2026-11-24 to 2026-11-30, again. Then it runs the training pipeline on the snapshot plus that refresh, as `python -m grid_forecast.pipeline --live` would.

## What breaks

Every demand and weather hour of that week now appears twice. Three batch rules in raw validation fail:

- `raw_demand_batch`: one row per operator and UTC hour (`operator`, `time_utc`)
- `raw_demand_batch`: one row per operator, target day and hour number (`operator`, `target_day`, `hour`)
- `raw_weather_batch`: one row per operator and UTC hour (`operator`, `time_utc`)

The pipeline raises `ValidationFailed` before it builds features. Nothing is trained, registered or promoted, so the champion is never compared with a model trained on doubled data.

Row rules don't stop a run: they drop bad hours and go on. A duplicated hour isn't bad on its own; only the batch as a whole shows it. That's what batch rules are for.

## Where to look

- **Data Docs**, `scenarios/invalid-data/state/gx/uncommitted/data_docs/local_site/index.html`. Open the latest `raw_demand_batch` and `raw_weather_batch` runs: the failed checks are marked.
- **The rules**, `config/validation.yaml` (`batch_rules`) and `demand_batch_suite` and `weather_batch_suite` in [`validation.py`](../../src/grid_forecast/validation.py).
- **The bad refresh**, `scenarios/invalid-data/state/refresh/`: demand and weather forecasts, named as in `data/live/`.

To try: drop the uniqueness checks from the raw suites and run the scenario again. The run still stops, one step later, in feature building, with pandas' *cannot handle a non-unique multi-index!* and no word about which rows or why.
