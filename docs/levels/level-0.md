# Level 0: manual

A person runs four notebooks in order, saves the model file, and hands it to serving, which loads it and forecasts. Nothing is scheduled, validated, tracked or gated. Each later level fixes one of those.

| Step | Where | What it does |
|---|---|---|
| Ingest | [`notebooks/01_ingest.ipynb`](../../notebooks/01_ingest.ipynb) | Reads the snapshot, shows the raw mess, and builds one tidy table keyed by operator and UTC hour |
| Explore | [`notebooks/02_explore.ipynb`](../../notebooks/02_explore.ipynb) | Demand over time, temperature against demand, and how good each operator forecast is |
| Train | [`notebooks/03_train.ipynb`](../../notebooks/03_train.ipynb) | Trains one LightGBM model for all operators with the fixed settings in [`config/model.yaml`](../../config/model.yaml), explains it with SHAP, and saves `models/level0_lightgbm.txt` |
| Evaluate | [`notebooks/04_evaluate.ipynb`](../../notebooks/04_evaluate.ipynb) | Scores the saved model on the snapshot's last six weeks against the naive forecast and each operator forecast |
| Serve | The last step of [`notebooks/04_evaluate.ipynb`](../../notebooks/04_evaluate.ipynb) | Hands the saved model file to serving, which forecasts every target hour of one target day |

**The forecast.** At the issue time, 13:00 US Eastern, forecast every target hour of the next target day in each operator's local time. The features use demand from 48 hours or more before each target hour (including the same local hour a week earlier, the naive forecast), the weather forecast made 48 hours before it, and the calendar ([`src/grid_forecast/features.py`](../../src/grid_forecast/features.py)). Training and serving build features with the same code.

**Holdout MAPE (%)**, 2026-10-20 to 2026-11-30, from the snapshot alone, every forecast scored on the same hours:

| Operator | Model forecast | Naive forecast | Operator forecast |
|---|---|---|---|
| ERCOT | 3.3 | 7.0 | 1.1 |
| PJM | 3.3 | 4.2 | 3.0 |
| PSCO | 5.7 | 7.2 | 22.0 |
| NEVP | 3.9 | 4.8 | 17.8 |
| CAISO | 3.6 | 5.7 | 9.3 |
| SRP | 30.0 | 32.0 | 32.7 |

The model beats the naive forecast everywhere, and beats the operator forecasts of PSCO, NEVP and CAISO. It doesn't beat ERCOT's or PJM's. Everything misses SRP, whose reported demand stopped matching its forecast in 2026.

**Serving.** At level 0, serving was a script, `scripts/serve.py`, that loaded whatever file was in `models/`. It survives in the `level-0-manual` tag. On `main`, level 1's daily batch job does the serving, and notebook 4's last step hands it the level-0 model file.

**What level 0 leaves to a person:** checking the data before training, recording which data and settings made the model file, deciding whether it is good enough to replace the last one, and running everything each day.
