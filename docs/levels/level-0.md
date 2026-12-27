# Level 0: manual

Google's guide [MLOps: Continuous delivery and automation pipelines in machine learning](https://cloud.google.com/architecture/mlops-continuous-delivery-and-automation-pipelines-in-machine-learning) sorts ML systems into three **maturity levels**, by how much of the work runs without a person. At level 0 a person does every step by hand. Level 1 automates training, and level 2 automates testing and shipping changes to the code. This system was built in that order, and each level is tagged in git, so you can check out `level-0-manual`, `level-1-pipeline` or `level-2-ci-cd` and see the system as it stood then.

Google calls level 0 the *manual process*. A data scientist prepares the data, trains and evaluates a model in notebooks, and hands the model file to whoever serves it. Training happens rarely, and nothing checks the data or records how the model was made. Google notes that this can be enough when a model seldom changes. It stops being enough when the data keeps moving, as electricity demand does.

## How level 0 works here

A person runs four notebooks in order, saves the model file, and hands it to serving, which loads it and forecasts. Nothing is scheduled, validated, tracked or gated. [Level 1](level-1.md) adds all four.

| Step | Where | What it does |
|---|---|---|
| Ingest | [`notebooks/01_ingest.ipynb`](../../notebooks/01_ingest.ipynb) | Reads the snapshot, shows the raw mess, and builds one tidy table keyed by operator and UTC hour |
| Explore | [`notebooks/02_explore.ipynb`](../../notebooks/02_explore.ipynb) | Looks at demand over time, temperature against demand, and how good each operator forecast is |
| Train | [`notebooks/03_train.ipynb`](../../notebooks/03_train.ipynb) | Trains one LightGBM model for all operators with the fixed settings in [`config/model.yaml`](../../config/model.yaml), explains it with SHAP, and saves `models/level0_lightgbm.txt` |
| Evaluate | [`notebooks/04_evaluate.ipynb`](../../notebooks/04_evaluate.ipynb) | Scores the saved model on the snapshot's last six weeks against the naive forecast and each operator forecast |
| Serve | The last step of [`notebooks/04_evaluate.ipynb`](../../notebooks/04_evaluate.ipynb) | Hands the saved model file to serving, which forecasts every target hour of one target day |

**The forecast.** At the issue time, 13:00 US Eastern, the model forecasts every target hour of the next target day in each operator's local time. Its features use demand from 48 hours or more before each target hour, including the same local hour a week earlier (the naive forecast). They also use the weather forecast made 48 hours before the target hour, and the calendar ([`src/grid_forecast/features.py`](../../src/grid_forecast/features.py)). Training and serving build features with the same code, so the model sees the same inputs in both.

**Holdout MAPE (%).** MAPE is the mean absolute percentage error, so lower is better. The holdout runs from 2026-10-20 to 2026-11-30 and uses the snapshot alone, and every forecast is scored on the same hours.

| Operator | Model forecast | Naive forecast | Operator forecast |
|---|---|---|---|
| ERCOT | 3.3 | 7.0 | 1.1 |
| PJM | 3.3 | 4.2 | 3.0 |
| PSCO | 5.7 | 7.2 | 22.0 |
| NEVP | 3.9 | 4.8 | 17.8 |
| CAISO | 3.6 | 5.7 | 9.3 |
| SRP | 30.0 | 32.0 | 32.7 |

The model beats the naive forecast for every operator, and it beats the operator forecasts of PSCO, NEVP and CAISO. It doesn't beat ERCOT's or PJM's. All three forecasts miss SRP by 30% or more. SRP's reported demand stopped matching its own forecast in 2026.

**Serving.** At level 0, serving was a script, `scripts/serve.py`, that loaded whatever file was in `models/`. You can still find it at the `level-0-manual` tag. On `main`, level 1's daily batch job does the serving, and notebook 4's last step hands it the level-0 model file.

**What level 0 leaves to a person:** checking the data before training, recording which data and settings made the model file, deciding whether it's good enough to replace the last one, and running everything each day.
