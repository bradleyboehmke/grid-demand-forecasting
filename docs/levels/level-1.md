# Level 1: pipeline

Level 1 has two halves: a training pipeline that ends in a gated model registry, and a daily batch job that forecasts with the registry's champion and monitors its forecasts. A schedule runs both.

## Training pipeline

One command runs the training pipeline, from the snapshot to a registered, gated model:

```bash
uv run python -m grid_forecast.pipeline
```

In Colab, [`notebooks/05_pipeline.ipynb`](../../notebooks/05_pipeline.ipynb) runs it and walks through what each step found. Add `--live` to train on the refreshed data in `data/live/` too.

| Step | Code | What it does |
|---|---|---|
| Ingest | [`data.py`](../../src/grid_forecast/data.py) | Reads the snapshot |
| Validate raw | [`validation.py`](../../src/grid_forecast/validation.py) | Checks demand and weather with Great Expectations. Drops the demand hours that break a row rule and stops the run if a batch rule fails ([`config/validation.yaml`](../../config/validation.yaml)) |
| Build features | [`features.py`](../../src/grid_forecast/features.py) | The same features as level 0 |
| Validate features | [`validation.py`](../../src/grid_forecast/validation.py) | Checks the feature table, and stops the run if a check fails |
| Train | [`model.py`](../../src/grid_forecast/model.py) | Trains a candidate on everything before the last six weeks |
| Evaluate | [`evaluate.py`](../../src/grid_forecast/evaluate.py) | Scores the candidate and the champion on the last six weeks, with the naive and operator forecasts beside them, and applies the promotion gate ([`config/gate.yaml`](../../config/gate.yaml)) |
| Register | [`registry.py`](../../src/grid_forecast/registry.py) | Logs the run to MLflow and adds the candidate to the registry. If it passed the gate, the `champion` alias moves to it |

**Raw validation.** Row rules judge one operator's hour: demand must be reported and inside the operator's plausible range, and for SRP alone it must be within 30% of SRP's own forecast. An hour that breaks one is dropped before features are built, so it never trains a model or feeds a lag. On the snapshot they drop missing hours for every operator, NEVP's zeros and ten-times spikes, PSCO's negative hours, and about 740 SRP hours from 2026 where demand and forecast disagree. The forecast check is off for PSCO on purpose: PSCO's forecast is the broken number there, not its demand. Batch rules judge a whole table (columns, one row per operator and hour, hours 1 to 25, weather in range), and a failure stops the run. Every run writes Great Expectations' Data Docs, a small website of the results, to `gx/uncommitted/data_docs/local_site/index.html`.

**The promotion gate.** Over the last six weeks, the candidate's MAPE averaged over the gated operators must be lower than the champion's, and no gated operator's MAPE may be more than 10% worse than the champion's (3.0% may rise to 3.3%, no further). The limit is relative so that it treats ERCOT's 3% and PSCO's 6% alike. At level 1 a candidate that passes becomes champion at once, and the first candidate becomes champion because there is none to beat. Level 2's scheduled retraining adds a person's approval ([Level 2](level-2.md#retraining-and-approved-promotion)).

**Where it keeps its state.** `mlflow.db` (runs and the registry), `mlartifacts/` (models and logged files) and `gx/` (Great Expectations and Data Docs) are written in the repository and not committed. Set `GRID_FORECAST_STATE` to keep them somewhere else. To browse runs and model versions:

```bash
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db
```

## Daily batch job: serve and monitor

At the issue time each day, one command forecasts tomorrow and checks on the forecasts before it:

```bash
uv run python -m grid_forecast.batch --live
```

In Colab, [`notebooks/06_serve_and_monitor.ipynb`](../../notebooks/06_serve_and_monitor.ipynb) replays it on the snapshot's last two weeks and shows what it logged and reported. To run it once on the snapshot alone, as the issue time on 2026-11-29 saw it, which forecasts the snapshot's last day:

```bash
uv run python -m grid_forecast.batch --today 2026-11-29
```

| Step | Code | What it does |
|---|---|---|
| Score | [`batch.py`](../../src/grid_forecast/batch.py) | Fills in the actuals and the operator forecast for every logged hour whose target day is over. An hour is scored once, against demand as first reported; later revisions don't rescore it |
| Forecast | [`batch.py`](../../src/grid_forecast/batch.py) | Forecasts every target hour of tomorrow with the registry's `champion`, using the same features as training. A target day is forecast once; a second run leaves it alone |
| Log | [`batch.py`](../../src/grid_forecast/batch.py) | Adds the forecast to the prediction log, `predictions/prediction_log.parquet`: the model forecast, the served forecast, the naive forecast, the champion's version and the issue date |
| Monitor | [`monitor.py`](../../src/grid_forecast/monitor.py) | Writes two Evidently reports to `reports/`: `performance.html` scores the last two weeks' forecasts, and `drift.html` compares the model's weather and lagged-demand inputs with a fixed reference, the snapshot's holdout ([`config/monitoring.yaml`](../../config/monitoring.yaml)) |

**Model and served forecasts.** The log keeps both. The served forecast is the one the system stands behind: the model forecast, unless a review overrides it with the operator forecast. Level 1 has no reviews, so the two are equal; level 2's review queue makes them differ, and because both are scored, the log shows whether reviews helped.

**Scores come from raw actuals.** Monitoring scores what was reported, without raw validation. SRP's reported demand swings far from its own forecast in late 2026, so the model's SRP scores look bad here while the holdout's looked fine. Notebook 6 walks through it.

The job reads the champion from the registry, so run the training pipeline first. For a day after the snapshot, run the refresh first and pass `--live`. The log and reports go in the same state folder as `mlflow.db`.

## The schedule and the `live` branch

[`.github/workflows/daily.yml`](../../.github/workflows/daily.yml) runs every day at 18:00 UTC, which is the 13:00 Eastern issue time in winter and an hour later in summer. It refreshes the data, runs the training pipeline with `--live --await-approval` on Mondays (or when there is no registry yet), runs the batch job, and commits the results to an orphan branch, `live`: the refreshed `data/live/`, the prediction log, `mlflow.db`, every candidate in `mlartifacts/`, and the latest reports. `main` never changes, so its snapshot stays fixed and lessons reproduce. The daily commits also keep GitHub from turning the schedule off after 60 days without activity.

Only this repository runs the schedule: the job is guarded by `if: github.repository == 'bradleyboehmke/grid-demand-forecasting'`. A copy made from the template skips it until you change that line to your copy's name, as the README's [Your own copy](../../README.md#your-own-copy) says.

**What level 1 leaves to a person:** reading the reports and acting on them, and deciding whether a day's forecast looks wrong. The gate promotes a Monday candidate on its own; nobody approves it. Level 2 adds a review queue, a monitoring app, tests and a container, and a person's approval for each promotion.
