# Precomputed artifacts

What each stage would otherwise have to produce first, committed so that any lesson or lab can start cold: validated data, a registered champion, a prediction log, and the reports and Data Docs written along the way. All of it is made from the snapshot in `data/snapshot/`.

## Start from them

Copy the committed state folder to where every command looks for one (the repository, or the folder `GRID_FORECAST_STATE` names):

```bash
uv run python -m grid_forecast.artifacts restore
```

In a notebook, `from grid_forecast import artifacts; artifacts.restore()`. Then the commands of any stage run as if the training pipeline and the daily batch job had already run: the API serves the champion, the app shows the log and the review queue, and the batch job and the pipeline carry on from them. `restore` won't replace a registry, log or reports already in that folder; `--force` replaces them. The copies are ignored by git, so the committed artifacts never change when a command writes to its state.

To only look at them, open the files below where they are, without restoring.

## Which stage uses which

| Stage | Starts from | Instead of first |
|---|---|---|
| 1 Framing | Nothing here. The maturity tags `level-0-manual` and `level-1-pipeline` | — |
| 2 Data | `data/validated_demand.parquet`, and the Data Docs in `state/gx/` | Running raw validation |
| 3 Model development | `data/feature_table.parquet`, and the registry: `state/mlflow.db` and `state/mlartifacts/` | Building and validating features; running the training pipeline |
| 4 Deployment | The registry's champion, in `state/mlflow.db` and `state/mlartifacts/` | Training and registering a model before the API or its container can serve |
| 5 Monitoring | `state/predictions/prediction_log.parquet`, `state/reports/drift.html`, `state/reports/drift_scores.csv` and `state/reports/performance.html` | Replaying four weeks of the daily batch job |
| 6 Testing | Nothing here. The tests build what they need in temporary folders, and CI's container job registers the level-0 model file | — |
| 7 Responsible ML | `state/predictions/prediction_log.parquet`: scored days for errors by operator, and the last two target days, not yet scored, for the review queue | Replaying the daily batch job |
| 8 Whole system | All of them, with the [failure scenarios](../scenarios/README.md) | Running every stage before the teardown |

## What each one is

| Artifact | What it holds | Made by |
|---|---|---|
| `data/validated_demand.parquet` | Hourly demand from 2023-12-01 to 2026-11-30, one row per operator and target hour, after raw validation's row rules dropped what they catch: 156,645 rows | `validation.raw` on the snapshot |
| `data/feature_table.parquet` | The model's features for every target hour from 2024-02-01, where weather forecasts start, with the actuals and the operator forecast: 147,718 rows. It passed feature validation | `features.table` on the validated demand |
| `state/mlflow.db` | MLflow's runs and registry: one training run, with its settings, rows dropped, holdout scores and the gate's decision, and version 1 of `grid-demand`, tagged `gate: passed`, with the `champion` alias | The training pipeline |
| `state/mlartifacts/` | The champion's model files, and the run's logged files: `evaluation/holdout_mape.csv`, `validation/checks.csv` and `validation/rows_dropped.csv` | The training pipeline |
| `state/gx/` | Great Expectations' suites and results, and its Data Docs: open `state/gx/uncommitted/data_docs/local_site/index.html` | The training pipeline's two validation steps |
| `state/predictions/prediction_log.parquet` | The daily batch job's forecasts for target days 2026-11-03 to 2026-11-30, issued 2026-11-02 to 2026-11-29: 4,032 target hours, scored through 2026-11-28 | The daily batch job, replayed |
| `state/reports/drift.html` | Evidently's drift report on the last day: the model's inputs over the last two weeks against the holdout | The daily batch job on its last day |
| `state/reports/drift_scores.csv` | The drift report's score for each input, its threshold and whether it drifted | The daily batch job on its last day |
| `state/reports/performance.html` | Evidently's performance report on the last day: MAPE over the last two weeks for the model, served, naive and operator forecasts | The daily batch job on its last day |

The champion is the training pipeline's own model, not the level-0 file in `models/` that notebook 3 saves. On the holdout, 2026-10-20 to 2026-11-30, its MAPE is 3.39% for ERCOT, 3.29% for PJM, 5.66% for PSCO, 3.49% for NEVP and 3.65% for CAISO. SRP's is 13.44%, scored only on the hours raw validation kept.

To browse the registry, restore it and run `uv run mlflow ui --backend-store-uri sqlite:///mlflow.db`. The committed database names its state folder `/precomputed-artifacts/state`, and `restore` replaces that with the folder it restores to, so MLflow finds the run's files and new runs log theirs beside them. Opened where it is committed, the UI still lists the run, its metrics and parameters, and the model version, but not the run's files.

## Making them again

```bash
uv run python -m grid_forecast.artifacts build
```

This runs the training pipeline, then the daily batch job for each issue date of the four weeks before the snapshot's last day (2026-11-02 to 2026-11-29), in a temporary folder. It writes the validated demand and the feature table, and replaces `state/` and `data/` here. Run it when the snapshot is re-cut each term, or when a change to the code changes what the artifacts would hold, then update the numbers above. `tests/test_artifacts.py` fails when the committed data no longer matches what the code makes from the snapshot.

MLflow records who ran each run, and absolute paths: the files it ran from and where it kept its own. The build replaces the user with `grid-forecast`, the repository's path with `.` and the temporary folder with `/precomputed-artifacts/state`, so the committed database says nothing about whose machine built it.
