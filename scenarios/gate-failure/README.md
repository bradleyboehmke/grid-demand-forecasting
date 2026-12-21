# Gate failure: a candidate that wins overall but makes NEVP worse

**Stage 3, model development.** The promotion gate refuses a candidate whose mean MAPE beats the champion's.

```bash
uv run python -m grid_forecast.scenarios gate-failure
```

The scenario registers the level-0 model, `models/level0_lightgbm.txt`, as champion. Then it runs the training pipeline with one change to `config/model.yaml`: `objective: regression_l1`, absolute error in place of squared error. To switch it on by hand instead, make that change in `config/model.yaml` and run `uv run python -m grid_forecast.pipeline` against a registry whose champion was trained without it.

## What breaks

On the holdout, the last six weeks, the candidate is better for four of the five gated operators, and better on average:

| Operator | Champion MAPE (%) | Candidate MAPE (%) | Limit (champion + 10%) |
|---|---|---|---|
| ERCOT | 3.27 | 3.26 | 3.60 |
| PJM | 3.34 | 2.95 | 3.68 |
| PSCO | 5.74 | 5.28 | 6.31 |
| NEVP | 3.90 | **4.63** | 4.29 |
| CAISO | 3.63 | 3.49 | 4.00 |
| Mean | 3.98 | 3.92 | |

NEVP's MAPE rises 19%, past the gate's 10% limit ([`config/gate.yaml`](../../config/gate.yaml)). The gate fails with *more than 10% worse than the champion for NEVP*. The candidate is registered as version 2, tagged `gate: failed`, and version 1 stays champion. `python -m grid_forecast.promote 2` would refuse it too.

A gate on the mean alone would have promoted it. The per-operator limit is there so that one operator's forecasts don't get worse to buy a better average.

## Where to look

- **The MLflow UI**: `uv run mlflow ui --backend-store-uri sqlite:///scenarios/gate-failure/state/mlflow.db`. In the run, the tags `gate.passed` and `gate.reason`, the `mape.candidate.*` and `mape.champion.*` metrics, and `evaluation/gate_checks.csv`. In Models, version 2 carries the tag `gate: failed`, and the alias `champion` stays on version 1.
- **The gate**, `gate` in [`evaluate.py`](../../src/grid_forecast/evaluate.py).

To try: set `max_worse_relative` in `config/gate.yaml` to 0.20 and run it again. The candidate passes.
