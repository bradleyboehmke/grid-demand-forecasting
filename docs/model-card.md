# Model card: grid-demand

The model that makes the system's model forecasts: one LightGBM model that forecasts every target hour of the next target day's electricity demand for six U.S. grid operators. This card describes the champion the training pipeline makes from the snapshot, version 1 of `grid-demand` in the [precomputed artifacts](../artifacts/README.md). The champion on the `live` branch is retrained on newer data each Monday and approved by a person; its scores are in that branch's MLflow runs, not here. Terms like *champion* and *naive forecast* are defined in [`GLOSSARY.md`](../GLOSSARY.md).

## Model details

- **Type:** a gradient-boosted tree regression, [LightGBM](https://lightgbm.readthedocs.io/), predicting demand in MW for one operator's target hour. One model covers all six operators; `operator` is one of its features.
- **Made by:** the training pipeline, [`pipeline.py`](../src/grid_forecast/pipeline.py), with [`model.py`](../src/grid_forecast/model.py). The level-0 file in `models/` is the same model trained by notebook 3 without raw validation; it is what CI's container check serves.
- **Trained on:** target days 2024-02-01 to 2026-10-19, 142,030 target hours. **Scored on:** the holdout, 2026-10-20 to 2026-11-30.
- **Registry:** MLflow on SQLite, registered model `grid-demand`, served through the `champion` alias. Each version is tagged with the promotion gate's decision.
- **License:** MIT, as the repository. The data keeps its own licenses (see the [README](../README.md#sources-and-licenses)).
- **Questions and problems:** [GitHub Issues](https://github.com/bradleyboehmke/grid-demand-forecasting/issues).

**Settings.** Nothing is tuned. The settings are fixed in [`config/model.yaml`](../config/model.yaml) so that labs can change one and see what moves.

| Setting | Value | Why |
|---|---|---|
| `objective` | `regression` | Squared error on demand in MW |
| `num_leaves` | `31` | LightGBM's default |
| `learning_rate` | `0.05` | Small, with many rounds |
| `min_data_in_leaf` | `20` | LightGBM's default |
| `num_boost_round` | `500` | Enough rounds at that learning rate |
| `num_threads` | `2` | Free Colab has two cores |
| `seed` | `7075` | Same model on every run |
| `deterministic` | `true` | Same model on every run |
| `verbose` | `-1` | Quiet |
| `holdout_days` | `42` | The holdout, six weeks; also the promotion gate's window |

**Features.** Fourteen, all built by [`features.py`](../src/grid_forecast/features.py) from what existed at the issue time, 13:00 US Eastern the day before the target day. Training, the daily batch job and the API all build them with that code.

| Feature | What it is |
|---|---|
| `operator` | Which of the six operators (categorical) |
| `hour` | Target hour, 1 to 24 in local time (23 or 25 on daylight saving days) |
| `day_of_week`, `day_of_year`, `holiday` | The target day's calendar; holidays are U.S. federal holidays |
| `demand_48h_before`, `demand_72h_before` | Demand 48 and 72 hours before the target hour |
| `demand_same_hour_last_week` | Demand at the same local hour seven days earlier; also the naive forecast |
| `mean_demand_week_to_48h_before` | Mean demand over the week ending 48 hours before the target hour |
| `temperature_2m`, `relative_humidity_2m`, `cloud_cover` | The weather forecast for the target hour at the operator's weather point, made 48 hours before it |
| `day_max_temperature`, `day_min_temperature` | The highest and lowest forecast temperature of the target day |

Zero, negative and missing demand never feed a lag.

## Intended use

- **For:** teaching. It is the model of the reference system for the Designing ML Systems path and BANA 7075. Students train it, serve it, monitor it and break it.
- **Forecasts:** each operator's demand for every target hour of the next target day, issued once a day at the issue time.
- **Users:** students and instructors, reading forecasts in the prediction log, the API and the Streamlit app.
- **Not for:** operating a grid, trading power, or any decision with money or reliability at stake. The operator forecasts it is compared with are made by teams with far more data; it doesn't beat ERCOT's or PJM's. Not for operators other than the six, horizons other than the next target day, or forecasts made later than the issue time, without retraining and scoring again. Not for commercial use without Open-Meteo's paid API.

## Factors

What its errors depend on:

- **The operator.** Each operator's size, climate, data quality and how well one weather point stands for its territory. Reported one by one below.
- **The season and the weather.** The holdout is late autumn only. Errors are larger at the extremes: in the [cold-snap scenario](../scenarios/cold-snap/README.md), January 2025's arctic outbreak about doubles ERCOT's and PJM's.
- **The hour.** Errors are larger in each operator's peak hours (below).
- **The data.** Demand that is missing, implausible or, for SRP, far from its own forecast is dropped by raw validation before training. Scores in the holdout count only the hours that remain.

## Metrics

**MAPE**, the mean absolute percentage error, by operator. A percentage puts operators of different sizes on one scale: ERCOT's demand is about twelve times NEVP's. Every forecast is scored on the same hours, those with demand above zero and a value from every forecast, so the columns compare fairly.

Two yardsticks give the model's MAPE a scale. Neither decides a promotion:

- **The naive forecast**, demand at the same hour a week earlier, is the floor any model should beat.
- **The operator forecast**, the operator's own day-ahead forecast in EIA-930, shows how good a forecast can be.

The **promotion gate** uses the same scores: a candidate must have a lower MAPE than the champion averaged over the gated operators, and make no gated operator more than 10% worse ([`config/gate.yaml`](../config/gate.yaml)).

## Training and evaluation data

- **Demand and the operator forecast:** EIA-930's hourly balance files for the six operators, from the snapshot in `data/snapshot/`, data dates 2023-12-01 to 2026-11-30. Demand before 2024-02-01 only feeds lags.
- **Weather:** Open-Meteo's Previous Runs API, the forecast made 48 hours before each hour, at one city per operator. It starts 2024-02-01, because that archive is patchy before then ([ADR 0001](adr/0001-weather-from-previous-runs-archive.md)). Observed weather is never used.
- **Raw validation** dropped 1,179 of 157,824 operator hours before features were built: 394 missing, 46 implausible (NEVP's zeros and ten-times spikes, PSCO's negatives), and 739 SRP hours from 2026 that disagree with SRP's own forecast by more than 30%.
- **Split by time:** the last 42 target days are the holdout, 5,688 target hours, and everything before them trains. No hour of the holdout trains the model.

## Holdout scores

MAPE (%) on the holdout, 2026-10-20 to 2026-11-30, every forecast scored on the same hours. From the champion's run, `evaluation/holdout_mape.csv`.

| Operator | Model forecast | Naive forecast | Operator forecast | Hours scored |
|---|---|---|---|---|
| ERCOT | 3.4 | 7.0 | 1.1 | 1,008 |
| PJM | 3.3 | 4.2 | 3.0 | 960 |
| PSCO | 5.7 | 7.2 | 22.0 | 1,008 |
| NEVP | 3.5 | 4.8 | 17.8 | 960 |
| CAISO | 3.7 | 5.7 | 9.3 | 933 |
| SRP (not gated) | 13.4 | 16.5 | 12.7 | 539 |

Averaged over the five gated operators, the model forecast's MAPE is 3.9%. It beats the naive forecast for every operator, and the operator forecasts of PSCO, NEVP and CAISO. It doesn't beat ERCOT's or PJM's. SRP is scored only on the hours raw validation kept, about half of them.

## Errors by operator

The same model is not equally good for every operator, and who gets the worse forecasts follows from the data, not from chance. Computed from the champion on the holdout hours above:

| Operator | MAPE (%) | MAPE in its peak hours (%) | Mean absolute error (MW) | Mean error, signed (%) |
|---|---|---|---|---|
| ERCOT | 3.4 | 4.3 | 1,764 | −2.7 |
| PJM | 3.3 | 5.2 | 2,990 | −3.0 |
| PSCO | 5.7 | 7.2 | 264 | −0.1 |
| NEVP | 3.5 | 6.5 | 152 | −1.3 |
| CAISO | 3.7 | 6.1 | 922 | −0.4 |
| SRP | 13.4 | 16.6 | 463 | +0.1 |

Peak hours are each operator's top tenth of holdout hours by demand. A negative signed error means the forecast ran low.

- **Peaks are worst everywhere.** In each operator's highest-demand hours, which matter most to a grid, MAPE is 0.9 to 3.2 points higher than over all hours.
- **ERCOT and PJM run low.** On the holdout the model under-forecasts both by about 3% on average; for PJM that is about 3,000 MW an hour. The other operators are close to unbiased.
- **PSCO has the highest error among the gated operators.** It is a small system, so a given swing in MW is a larger share of demand. Its operator forecast is far worse (22%), so the model still serves PSCO better than anything else on hand.
- **The percentage hides the size.** PJM's 3.3% is the largest error in MW, twenty times NEVP's.
- **SRP's forecasts are the worst, and the gate doesn't protect them.** SRP's reported demand stopped matching its own forecast in 2026, and nobody can tell which is wrong. So SRP is forecast and monitored but kept out of the promotion gate, and a candidate can make SRP much worse and still be promoted: in the [observed-weather scenario](../scenarios/observed-weather/README.md) SRP's error doubles while the gate passes the candidate. Leaving an operator out of the gate is a choice about whose errors count, and it is recorded in [`config/operators.yaml`](../config/operators.yaml).

The gate's limit is relative (10% worse than the champion, operator by operator) so that it treats ERCOT's 3% and PSCO's 6% alike. The monitoring page shows MAPE by operator every day, so a change in who gets the worse forecasts shows up there.

## What the model relies on

Mean absolute SHAP value on 3,000 training hours, in MW: how far each feature moves the model forecast. Notebook 3 draws this chart for the level-0 model.

| Feature | Mean \|SHAP\| (MW) |
|---|---|
| `operator` | 12,990 |
| `demand_48h_before` | 7,464 |
| `demand_same_hour_last_week` | 4,884 |
| `mean_demand_week_to_48h_before` | 3,703 |
| `demand_72h_before` | 1,959 |
| `temperature_2m` | 1,155 |
| `day_max_temperature` | 718 |
| Everything else | under 700 each |

`operator` leads because it sets the scale: PJM's demand is about twenty times NEVP's, and SHAP values are in MW, so the large operators dominate this ranking. Recent demand carries most of the rest, and the forecast temperature adds what recent demand can't know. Humidity, cloud cover and holidays move it little.

## Caveats and recommendations

- **One weather point per operator** is a simplification, crudest for PJM, which spans 13 states and the District of Columbia. The [weather-point check](../README.md#weather-point-check) gives each point's fit.
- **The holdout is six weeks of late autumn.** It shows nothing about summer peaks or winter extremes, and the gate, which uses the same window, can't either. Read monitoring through the seasons before trusting a score.
- **Training and serving must see the same weather.** The model trains on forecasts made 48 hours ahead because that is all it has at the issue time. A model trained on observed weather scores better offline and worse in production ([stage 8's scenario](../scenarios/observed-weather/README.md)).
- **Monitoring scores raw actuals**, without raw validation, so SRP looks worse there than on the holdout.
- **Scores are from one run on one window.** Retraining on newer data moves them. Read the champion's own run in MLflow before relying on the numbers here.
- **No personal data.** Inputs are operator-level demand and the weather forecast for a city. The people affected by a bad forecast are those who depend on the grid; this model isn't used to run one.
