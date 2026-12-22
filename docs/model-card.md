# Model card: grid-demand

This card describes the model behind the system's model forecasts. It's one LightGBM model that forecasts electricity demand for every target hour of the next target day, for six U.S. grid operators. The card covers the champion the training pipeline makes from the snapshot: version 1 of `grid-demand` in the [precomputed artifacts](../artifacts/README.md). The champion on the `live` branch is retrained on newer data each Monday and approved by a person. Its scores are in that branch's MLflow runs, not here. Terms like *champion* and *naive forecast* are defined in [`GLOSSARY.md`](../GLOSSARY.md).

## Model details

- **Type:** a gradient-boosted tree regression in [LightGBM](https://lightgbm.readthedocs.io/). It adds up many small decision trees, each fit to the errors of the ones before it, to forecast demand in MW for one operator's target hour. One model covers all six operators; `operator` is one of its features.
- **Made by:** the training pipeline, [`pipeline.py`](../src/grid_forecast/pipeline.py), with [`model.py`](../src/grid_forecast/model.py). The level-0 file in `models/` is the same model trained by notebook 3 without raw validation. It's the model CI's container check serves.
- **Trained on:** target days 2024-02-01 to 2026-10-19, 142,030 target hours. **Scored on:** the holdout, 2026-10-20 to 2026-11-30.
- **Registry:** MLflow on SQLite, registered model `grid-demand`, served through the `champion` alias. Each version is tagged with the promotion gate's decision.
- **License:** MIT, like the rest of the repository. The data keeps its own licenses (see the [README](../README.md#sources-and-licenses)).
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

**Features.** The model uses fourteen features. [`features.py`](../src/grid_forecast/features.py) builds them all from what existed at the issue time, 13:00 US Eastern the day before the target day. Training, the daily batch job and the API all use that same code, so the model sees the same inputs everywhere.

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

- **For:** teaching. It's the model of the reference system for the Designing ML Systems path and BANA 7075. Students train it, serve it, monitor it and break it.
- **Forecasts:** each operator's demand for every target hour of the next target day, issued once a day at the issue time.
- **Users:** students and instructors, reading forecasts in the prediction log, the API and the Streamlit app.
- **Not for:** operating a grid, trading power, or any decision with money or reliability at stake. Teams with far more data make the operator forecasts it's compared with, and it doesn't beat ERCOT's or PJM's. Don't use it for other operators, for any day but the next target day, or for forecasts made after the issue time, unless you retrain and score it again. Commercial use needs Open-Meteo's paid API.

## Factors

The model's errors depend on four things:

- **The operator.** Errors depend on each operator's size, climate and data quality, and on how well one weather point stands for its territory. Each operator's scores are reported separately below.
- **The season and the weather.** The holdout is late autumn only. Errors are larger at the extremes: in the [cold-snap scenario](../scenarios/cold-snap/README.md), January 2025's arctic outbreak about doubles ERCOT's and PJM's.
- **The hour.** Errors are larger in each operator's peak hours (below).
- **The data.** Raw validation drops demand that's missing or implausible before training. For SRP it also drops demand that's far from SRP's own forecast. Holdout scores count only the hours that remain.

## Metrics

**MAPE by operator.** The mean absolute percentage error (MAPE) averages each hour's error as a share of that hour's demand. A percentage puts operators of different sizes on one scale, which matters because ERCOT's demand is about twelve times NEVP's. Every forecast is scored on the same hours: those with demand above zero and a value from every forecast. That way the columns compare fairly.

Two yardsticks give the model's MAPE a scale. Neither decides a promotion:

- **The naive forecast**, demand at the same hour a week earlier, is the floor any model should beat.
- **The operator forecast**, the operator's own day-ahead forecast in EIA-930, shows how good a forecast can be.

**The promotion gate** uses the same scores. A candidate must have a lower MAPE than the champion, averaged over the gated operators, and it can't make any gated operator more than 10% worse ([`config/gate.yaml`](../config/gate.yaml)).

## Training and evaluation data

- **Demand and the operator forecast:** these come from EIA-930's hourly balance files for the six operators, stored in the snapshot in `data/snapshot/`. The data dates run from 2023-12-01 to 2026-11-30. Demand before 2024-02-01 only feeds lags, the past demand values used as features.
- **Weather:** the weather forecast made 48 hours before each hour, from Open-Meteo's Previous Runs API, at one city per operator. It starts 2024-02-01, because that archive is patchy before then ([ADR 0001](adr/0001-weather-from-previous-runs-archive.md)). Observed weather is never used.
- **Raw validation** dropped 1,179 of 157,824 operator hours before features were built: 394 missing, 46 implausible (NEVP's zeros and ten-times spikes, PSCO's negatives), and 739 SRP hours from 2026 that disagree with SRP's own forecast by more than 30%.
- **Split by time:** the last 42 target days are the holdout, 5,688 target hours, and everything before them trains. No hour of the holdout trains the model.

## Holdout scores

The table gives MAPE (%) on the holdout, 2026-10-20 to 2026-11-30, with every forecast scored on the same hours. The numbers come from the champion's run, in `evaluation/holdout_mape.csv`.

| Operator | Model forecast | Naive forecast | Operator forecast | Hours scored |
|---|---|---|---|---|
| ERCOT | 3.4 | 7.0 | 1.1 | 1,008 |
| PJM | 3.3 | 4.2 | 3.0 | 960 |
| PSCO | 5.7 | 7.2 | 22.0 | 1,008 |
| NEVP | 3.5 | 4.8 | 17.8 | 960 |
| CAISO | 3.7 | 5.7 | 9.3 | 933 |
| SRP (not gated) | 13.4 | 16.5 | 12.7 | 539 |

Averaged over the five gated operators, the model forecast's MAPE is 3.9%. It beats the naive forecast for every operator. It also beats the operator forecasts of PSCO, NEVP and CAISO. It doesn't beat ERCOT's or PJM's. SRP is scored only on the hours raw validation kept, which is about half of them.

## Errors by operator

The same model isn't equally good for every operator. Which operators get the worse forecasts follows from their data, so the pattern has causes you can name. These scores come from the champion on the same holdout hours as above.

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
- **ERCOT and PJM run low.** On the holdout the model under-forecasts both by about 3% on average. For PJM that's about 3,000 MW an hour. The other operators are close to unbiased.
- **PSCO has the highest error among the gated operators.** It's a small system, so a given swing in MW is a larger share of demand. Its operator forecast is far worse (22%), so the model still serves PSCO better than anything else on hand.
- **The percentage hides the size.** PJM's 3.3% is the largest error in MW, about twenty times NEVP's.
- **SRP's forecasts are the worst, and the gate doesn't protect them.** SRP's reported demand stopped matching its own forecast in 2026, and nobody can tell which is wrong. So SRP is forecast and monitored but kept out of the promotion gate. That means a candidate can make SRP much worse and still be promoted. In the [observed-weather scenario](../scenarios/observed-weather/README.md), SRP's error doubles while the gate passes the candidate. Leaving an operator out of the gate is a choice about whose errors count, and that choice is recorded in [`config/operators.yaml`](../config/operators.yaml).

The gate's limit is relative (10% worse than the champion, operator by operator), so it treats ERCOT's 3% and PSCO's 6% alike. The monitoring page shows MAPE by operator every day, so you'll see it there if a different operator starts getting the worse forecasts.

## What the model relies on

This table ranks the features by their mean absolute SHAP value on 3,000 training hours. A SHAP value measures how far one feature moves one model forecast, in MW. Notebook 3 plots the same ranking for the level-0 model.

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

`operator` leads because it sets the scale: PJM's demand is about twenty times NEVP's, and SHAP values are in MW, so the large operators dominate this ranking. Recent demand carries most of the rest. The forecast temperature adds what recent demand can't know. Humidity, cloud cover and holidays move the forecast little.

## Caveats and recommendations

- **One weather point per operator** is a simplification. It's crudest for PJM, which spans 13 states and the District of Columbia. The [weather-point check](data.md#weather-point-check) gives each point's fit.
- **The holdout is six weeks of late autumn.** It shows nothing about summer peaks or winter extremes, and the gate, which uses the same window, can't either. Read monitoring through the seasons before trusting a score.
- **Training and serving must see the same weather.** The model trains on weather forecasts made 48 hours ahead because that's all it has at the issue time. A model trained on observed weather scores better offline and worse in production ([stage 8's scenario](../scenarios/observed-weather/README.md)).
- **Monitoring scores raw actuals**, without raw validation, so SRP looks worse there than on the holdout.
- **Scores are from one run on one window.** Retraining on newer data moves them. Read the champion's own run in MLflow before you rely on the numbers here.
- **No personal data.** Inputs are operator-level demand and the weather forecast for a city. The people a bad forecast affects are those who depend on the grid, and this model isn't used to run one.
