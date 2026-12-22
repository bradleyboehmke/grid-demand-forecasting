# Failure scenarios

Ways to break the system on purpose, for the labs of stages 2 to 6 and 8. Each is one command:

```bash
uv run python -m grid_forecast.scenarios <name>
```

| Stage | Scenario | What breaks |
|---|---|---|
| 2 Data | [`invalid-data`](invalid-data/README.md) | A refresh fetched a week twice; raw validation stops the training pipeline |
| 3 Model development | [`gate-failure`](gate-failure/README.md) | A candidate wins overall but makes NEVP worse; the promotion gate refuses it |
| 4 Deployment | [`api-schema-mismatch`](api-schema-mismatch/README.md) | A client posts the model's features; the API's schema refuses them |
| 5 Monitoring | [`drifted-batch`](drifted-batch/README.md) | Cloud cover arrives as a fraction; the drift report flags it, and the forecasts barely move |
| 5 Monitoring | [`cold-snap`](cold-snap/README.md) | January 2025's arctic outbreak; the champion's errors about double for ERCOT and PJM |
| 6 CI | [`ci-failure`](ci-failure/README.md) | A change reads demand past the issue time; the feature tests fail and CI turns red. Also a patch to apply on a branch |
| 8 Architectural teardown | [`observed-weather`](observed-weather/README.md) | A variant trained on observed weather beats the champion offline, passes the gate, and is worse in production |

Each scenario works in a state folder of its own, `scenarios/<name>/state/`, with its own registry, prediction log, reports and Data Docs. It empties that folder first, so every run starts the same, and it never touches the registry or prediction log the rest of the system uses. (With `GRID_FORECAST_STATE` set, the folder is `$GRID_FORECAST_STATE/scenarios/<name>/state/`.) The command prints what broke and the files to open.

The code is in [`src/grid_forecast/scenarios.py`](../src/grid_forecast/scenarios.py), and `tests/test_scenarios.py` checks that each scenario breaks the way its README says.
