# Level 1: pipeline

Google calls level 1 *ML pipeline automation*. The steps a person ran by hand at [level 0](level-0.md) become one pipeline. A trigger such as a schedule runs it, so the model keeps training on new data without anyone starting it. Google calls that *continuous training*. Along the way the pipeline validates the data and the model, and it records what each run used and produced. Here, Great Expectations (a data-validation library) does the validating, and MLflow (an experiment tracker and model registry) does the recording. A promotion gate decides whether a candidate replaces the champion, the model making today's forecasts.

Level 1 doesn't automate changes to the pipeline's own code. A person still tests a change by hand and deploys it themselves. Automating that is level 2's job.

## How level 1 works here

Level 1 has two halves. A training pipeline trains a candidate and adds it to the model registry, MLflow's numbered list of model versions, where the promotion gate decides whether it becomes champion. A daily batch job forecasts with the registry's champion and monitors its forecasts. A schedule runs both.

## Training pipeline

One command runs the training pipeline, from the snapshot to a registered, gated model:

```bash
uv run python -m grid_forecast.pipeline
```

In Colab, [`notebooks/05_pipeline.ipynb`](../../notebooks/05_pipeline.ipynb) runs the same pipeline and walks through what each step found. Add `--live` to train on the refreshed data in `data/live/` too. The refresh, `uv run python -m grid_forecast.refresh`, fetches the days since the snapshot ([Data](../data.md)).

| Step | Code | What it does |
|---|---|---|
| Ingest | [`data.py`](../../src/grid_forecast/data.py) | Reads the snapshot |
| Validate raw | [`validation.py`](../../src/grid_forecast/validation.py) | Checks demand and weather with Great Expectations. Drops the demand hours that break a row rule and stops the run if a batch rule fails ([`config/validation.yaml`](../../config/validation.yaml)) |
| Build features | [`features.py`](../../src/grid_forecast/features.py) | Builds the same features as level 0 |
| Validate features | [`validation.py`](../../src/grid_forecast/validation.py) | Checks the feature table, and stops the run if a check fails |
| Train | [`model.py`](../../src/grid_forecast/model.py) | Trains a candidate on everything before the last six weeks |
| Evaluate | [`evaluate.py`](../../src/grid_forecast/evaluate.py) | Scores the candidate and the champion on the last six weeks, with the naive and operator forecasts beside them, and applies the promotion gate ([`config/gate.yaml`](../../config/gate.yaml)) |
| Register | [`registry.py`](../../src/grid_forecast/registry.py) | Logs the run to MLflow and adds the candidate to the registry. If it passed the gate, the `champion` alias moves to it |

**Raw validation.** A row rule judges one operator's hour. Demand must be reported and inside the operator's plausible range, and for SRP alone it must also be within 30% of SRP's own forecast. An hour that breaks a row rule is dropped before features are built, so it never trains a model or becomes a lagged input to another forecast. On the snapshot, the row rules drop missing hours for every operator, NEVP's zeros and ten-times spikes, and PSCO's negative hours. They also drop about 740 SRP hours from 2026 where demand and forecast disagree. The forecast check is off for PSCO on purpose, because PSCO's forecast is the broken number there, not its demand. A batch rule judges a whole table (columns, one row per operator and hour, hours 1 to 25, weather in range), and a failure stops the run. Every run writes Great Expectations' Data Docs, a small website of the results, to `gx/uncommitted/data_docs/local_site/index.html`.

**The promotion gate.** The gate scores the candidate and the champion over the last six weeks, counting only the gated operators. The candidate's MAPE, averaged over the gated operators, must be lower than the champion's. And no gated operator's MAPE may be more than 10% worse than the champion's, so a champion's 3.0% lets the candidate reach 3.3% and no further. The limit is relative so that it treats ERCOT's 3% and PSCO's 6% alike. At level 1 a candidate that passes becomes champion at once, and the first candidate becomes champion because there's none to beat. Level 2's scheduled retraining adds a person's approval ([Level 2](level-2.md#retraining-and-approved-promotion)).

**Where it keeps its state.** The pipeline writes `mlflow.db` (runs and the registry), `mlartifacts/` (models and logged files) and `gx/` (Great Expectations and Data Docs) inside the repository, and git doesn't commit them. Set `GRID_FORECAST_STATE` to keep them somewhere else. To browse runs and model versions, start the MLflow UI:

```bash
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db
```

## Daily batch job: serve and monitor

At the issue time each day, one command forecasts tomorrow and checks on the forecasts made before it:

```bash
uv run python -m grid_forecast.batch --live
```

In Colab, [`notebooks/06_serve_and_monitor.ipynb`](../../notebooks/06_serve_and_monitor.ipynb) replays the job on the snapshot's last two weeks and shows what it logged and reported. To run it once on the snapshot alone, set the day to 2026-11-29 with `--today`. The job then sees what the issue time on that day saw, and forecasts the snapshot's last day:

```bash
uv run python -m grid_forecast.batch --today 2026-11-29
```

| Step | Code | What it does |
|---|---|---|
| Validate | [`validation.py`](../../src/grid_forecast/validation.py) | Runs the same raw validation as the training pipeline on the data it loaded, and writes Data Docs. A failed batch rule, such as a day of demand fetched twice, stops the job: nothing is scored or forecast, and the command exits with an error, so the scheduled run fails. Demand hours that break a row rule are kept out of the features |
| Score | [`batch.py`](../../src/grid_forecast/batch.py) | Fills in the actuals and the operator forecast for every logged hour whose target day is over. An hour is scored once, against demand as first reported; later revisions don't rescore it |
| Forecast | [`batch.py`](../../src/grid_forecast/batch.py) | Forecasts every target hour of tomorrow with the registry's `champion`, using the same features as training, built from demand that passed raw validation. A target day is forecast once; a second run leaves it alone |
| Log | [`batch.py`](../../src/grid_forecast/batch.py) | Adds the forecast to the prediction log, `predictions/prediction_log.parquet`: the model forecast, the served forecast, the naive forecast, the champion's version and the issue date |
| Monitor | [`monitor.py`](../../src/grid_forecast/monitor.py) | Writes two Evidently reports to `reports/`. `performance.html` scores the last two weeks' forecasts. `drift.html` checks whether the model's weather and lagged-demand inputs have shifted, against a fixed reference, the snapshot's holdout ([`config/monitoring.yaml`](../../config/monitoring.yaml)) |

**Model and served forecasts.** The log keeps both. The served forecast is the one the system stands behind: the model forecast, unless a review overrides it with the operator forecast. Level 1 has no reviews, so the two are equal. Level 2's review queue lets them differ, and because both are scored, the log shows whether reviews helped.

**Features come from validated demand; scores come from raw actuals.** A bad hour of demand that the row rules catch never feeds a lag, as in training. Replayed over Feb 2024 to Dec 2026, that matters most for NEVP: each of its 39 ten-times spikes would otherwise feed the lags of the following days' forecasts, sending 780 of them as high as 25,000 MW against about 5,000. Monitoring, though, scores forecasts against what was reported, without raw validation, and logs the naive forecast from it too, because a filtered yardstick would hide a data problem. SRP's reported demand swings far from its own forecast in late 2026, so the model's SRP scores look bad here, even though they looked fine in the holdout. Notebook 6 walks through the SRP case. (Keeping SRP's disputed hours out of the lags also costs its forecasts a little against those raw actuals, about 0.3 points of MAPE over the same replay; the system keeps the rule so serving sees what training saw.)

The job reads the champion from the registry, so run the training pipeline first. For a day after the snapshot, run the refresh first and pass `--live`. The log and reports go in the same state folder as `mlflow.db`.

## The schedule and the `live` branch

[`.github/workflows/daily.yml`](../../.github/workflows/daily.yml) runs every day at 18:00 UTC. That's the 13:00 Eastern issue time in winter, and an hour later in summer. Each day it refreshes the data, runs the training pipeline with `--live --await-approval` once a week (on the first run since the latest Monday, UTC, or when there's no registry yet), and runs the batch job. Then it commits the results to `live`, an orphan branch that shares no history with `main`. The commit holds the refreshed `data/live/`, the prediction log, `mlflow.db`, every candidate in `mlartifacts/`, and the latest reports. `main` never changes, so its snapshot stays fixed and lessons reproduce. The daily commits also keep GitHub from turning the schedule off after 60 days without activity.

Only this repository runs the schedule, because the job is guarded by `if: github.repository == 'bradleyboehmke/grid-demand-forecasting'`. A copy made from the template skips it until you change that line to your copy's name. Follow the steps in the README's [Your own copy](../../README.md#your-own-copy).

**What level 1 leaves to a person:** reading the reports and acting on them, and deciding whether a day's forecast looks wrong. The gate promotes a Monday candidate on its own, and nobody approves it. Level 2 adds a review queue, a monitoring app, tests and a container, and a person's approval for each promotion.
