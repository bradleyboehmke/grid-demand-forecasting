# Grid demand forecasting

Each day at the issue time, this system forecasts every target hour of the next target day's electricity demand for six U.S. grid operators. Once the actuals arrive, it scores each forecast against them and against the operator forecast. It is the reference system for the [Designing ML Systems path](https://github.com/bradleyboehmke/ds-ai-field-guide) and BANA 7075. Terms like *operator*, *issue time* and *champion* are defined in [`GLOSSARY.md`](GLOSSARY.md).

> **Status: level 1, in progress.** Level 0 is done and tagged `level-0-manual`. Level 1's training pipeline is here; its daily batch prediction, monitoring and schedule arrive next, and level 2 after that ([#1](https://github.com/bradleyboehmke/grid-demand-forecasting/issues/1)).

## Maturity levels

The system is built in the order of Google's MLOps maturity levels, and each level is tagged:

| Tag | What it is |
|---|---|
| `level-0-manual` | Notebooks. A person trains the model and hands the file to a serving script. |
| `level-1-pipeline` | An automated pipeline that runs on a schedule, with validation, a registry and monitoring. |
| `main` (level 2) | Tests and CI/CD, a container, an API and an app. Retraining produces candidates, and a person approves each promotion. |

## Level 0: manual

A person runs four notebooks in order, saves the model file, and runs a script that loads it and forecasts. Nothing is scheduled, validated, tracked or gated. Each later level fixes one of those.

| Step | Where | What it does |
|---|---|---|
| Ingest | [`notebooks/01_ingest.ipynb`](notebooks/01_ingest.ipynb) | Reads the snapshot, shows the raw mess, and builds one tidy table keyed by operator and UTC hour |
| Explore | [`notebooks/02_explore.ipynb`](notebooks/02_explore.ipynb) | Demand over time, temperature against demand, and how good each operator forecast is |
| Train | [`notebooks/03_train.ipynb`](notebooks/03_train.ipynb) | Trains one LightGBM model for all operators with the fixed settings in [`config/model.yaml`](config/model.yaml), explains it with SHAP, and saves `models/level0_lightgbm.txt` |
| Evaluate | [`notebooks/04_evaluate.ipynb`](notebooks/04_evaluate.ipynb) | Scores the saved model on the snapshot's last six weeks against the naive forecast and each operator forecast |
| Serve | [`scripts/serve.py`](scripts/serve.py) | Loads the saved model file and forecasts every target hour of one target day |

**The forecast.** At the issue time, 13:00 US Eastern, forecast every target hour of the next target day in each operator's local time. The features use demand from 48 hours or more before each target hour (including the same local hour a week earlier, the naive forecast), the weather forecast made 48 hours before it, and the calendar ([`src/grid_forecast/features.py`](src/grid_forecast/features.py)). Training and serving build features with the same code.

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

**Forecast a day.** The snapshot's last day works with no download:

```bash
uv run python scripts/serve.py --target-day 2026-11-30
```

For tomorrow, fetch recent demand and the weather forecast first:

```bash
uv run python -m grid_forecast.refresh
```

```bash
uv run python scripts/serve.py
```

The serving script exists only at level 0. It reads `models/level0_lightgbm.txt`, never the level-1 registry's champion. Level 1's daily batch prediction replaces it, and then it survives in the `level-0-manual` tag.

**What level 0 leaves to a person:** checking the data before training, recording which data and settings made the model file, deciding whether it is good enough to replace the last one, and running everything each day.

## Level 1: pipeline (in progress)

One command runs the training pipeline, from the snapshot to a registered, gated model:

```bash
uv run python -m grid_forecast.pipeline
```

In Colab, [`notebooks/05_pipeline.ipynb`](notebooks/05_pipeline.ipynb) runs it and walks through what each step found. Add `--live` to train on the refreshed data in `data/live/` too.

| Step | Code | What it does |
|---|---|---|
| Ingest | [`data.py`](src/grid_forecast/data.py) | Reads the snapshot |
| Validate raw | [`validation.py`](src/grid_forecast/validation.py) | Checks demand and weather with Great Expectations. Drops the demand hours that break a row rule and stops the run if a batch rule fails ([`config/validation.yaml`](config/validation.yaml)) |
| Build features | [`features.py`](src/grid_forecast/features.py) | The same features as level 0 |
| Validate features | [`validation.py`](src/grid_forecast/validation.py) | Checks the feature table, and stops the run if a check fails |
| Train | [`model.py`](src/grid_forecast/model.py) | Trains a candidate on everything before the last six weeks |
| Evaluate | [`evaluate.py`](src/grid_forecast/evaluate.py) | Scores the candidate and the champion on the last six weeks, with the naive and operator forecasts beside them, and applies the promotion gate ([`config/gate.yaml`](config/gate.yaml)) |
| Register | [`registry.py`](src/grid_forecast/registry.py) | Logs the run to MLflow and adds the candidate to the registry. If it passed the gate, the `champion` alias moves to it |

**Raw validation.** Row rules judge one operator's hour: demand must be reported and inside the operator's plausible range, and for SRP alone it must be within 30% of SRP's own forecast. An hour that breaks one is dropped before features are built, so it never trains a model or feeds a lag. On the snapshot they drop missing hours for every operator, NEVP's zeros and ten-times spikes, PSCO's negative hours, and about 740 SRP hours from 2026 where demand and forecast disagree. The forecast check is off for PSCO on purpose: PSCO's forecast is the broken number there, not its demand. Batch rules judge a whole table (columns, one row per operator and hour, hours 1 to 25, weather in range), and a failure stops the run. Every run writes Great Expectations' Data Docs, a small website of the results, to `gx/uncommitted/data_docs/local_site/index.html`.

**The promotion gate.** Over the last six weeks, the candidate's MAPE averaged over the gated operators must be lower than the champion's, and no gated operator's MAPE may be more than 10% worse than the champion's (3.0% may rise to 3.3%, no further). The limit is relative so that it treats ERCOT's 3% and PSCO's 6% alike. At level 1 a candidate that passes becomes champion at once, and the first candidate becomes champion because there is none to beat. Level 2 adds a person's approval.

**Where it keeps its state.** `mlflow.db` (runs and the registry), `mlartifacts/` (models and logged files) and `gx/` (Great Expectations and Data Docs) are written in the repository and not committed. Set `GRID_FORECAST_STATE` to keep them somewhere else. To browse runs and model versions:

```bash
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db
```

## Get started

**Colab:** open a notebook from its badge in [`notebooks/`](notebooks/README.md) and run it top to bottom. Its first cell clones the repository and installs `requirements-colab.txt`.

**Codespaces or a local devcontainer:** open the repository in a Codespace. The devcontainer installs everything from `uv.lock` and forwards ports 5000 (MLflow), 8000 (FastAPI) and 8501 (Streamlit).

**Locally with [uv](https://docs.astral.sh/uv/):**

```bash
uv sync
```

```bash
uv run pytest
```

## Layout

| Path | Holds |
|---|---|
| `src/grid_forecast/` | The pipeline code |
| `notebooks/` | Notebooks, the Colab entry point |
| `config/` | Operators, validation rules, the promotion gate and model parameters: what labs change |
| `models/` | The level-0 model file, saved by the train notebook |
| `scripts/` | The level-0 serving script and the weather-point check |
| `data/` | The committed snapshot (`data/snapshot/`) |
| `tests/` | pytest tests |
| `docs/` | Model card, design document, architecture diagrams and ADRs |

## Data

Two sources, both fetched with no account and no key. `data/snapshot/` holds a fixed copy, committed so that lessons and labs reproduce. It is re-cut between terms. `python -m grid_forecast.refresh` fetches what has arrived since, into `data/live/`, which is not committed. The refresh holds only the new days, and its observed weather stops at yesterday.

| File | What it holds | Window |
|---|---|---|
| `eia930_demand.parquet` | EIA-930 rows for the six operators, with EIA's own column names and values: demand and the operator forecast, hourly | Data Date 2023-12-01 to 2026-11-30 |
| `weather_forecast.parquet` | Hourly weather forecasts made 48 hours before each hour, at each weather point. The model uses these | 2024-02-01 to 2026-12-01, UTC |
| `weather_observed.parquet` | Hourly observed weather at the same points. The model never uses it; stage 8's flawed variant and the weather-point check below do | 2024-02-01 to 2026-12-01, UTC |

The demand rows are **raw**. Missing hours, repeated local times when daylight saving time ends, and zero or negative demand are left in, because validation is supposed to find them. Weather starts later than demand because Open-Meteo's archive of 48-hour-old forecasts is patchy before February 2024 ([ADR 0001](docs/adr/0001-weather-from-previous-runs-archive.md)). The earlier demand months give lagged features from the first training day. Weather runs through 2026-12-01 UTC so that it covers the last local hours of 2026-11-30. Temperatures are in °F, humidity and cloud cover in %.

### Sources and licenses

- **Demand and operator forecasts:** U.S. Energy Information Administration, [Form EIA-930](https://www.eia.gov/electricity/gridmonitor/), the six-month balance files. U.S. government data, in the public domain. EIA asks for a source line ([copyrights and reuse](https://www.eia.gov/about/copyrights_reuse.php)): *Source: U.S. Energy Information Administration, Form EIA-930, Hourly Electric Grid Monitor, accessed December 2026.*
- **Weather:** [Weather data by Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Forecasts come from the [Previous Runs API](https://open-meteo.com/en/docs/previous-runs-api) and observations from the [Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api). Open-Meteo's free API is for non-commercial use only ([terms](https://open-meteo.com/en/terms)). This repository uses it for teaching: a university course and a free online guide. Nothing here is sold or carries ads, and no one pays for access to the data. If you reuse this template for commercial work, you need Open-Meteo's paid API.

### The operators

One weather point per operator is a deliberate simplification. It is crudest for PJM, which spans 13 states and the District of Columbia. Each point is a city at the operator's load center, not simply its largest city. The list and the reasons are also in [`config/operators.yaml`](config/operators.yaml).

| Operator | EIA code | Weather point | In the promotion gate | Why it's here |
|---|---|---|---|---|
| ERCOT | `ERCO` | Dallas-Fort Worth | yes | Strong operator forecast, about 2% MAPE over the snapshot. Shows how good an operator forecast can be, and that the model may not beat it. |
| PJM | `PJM` | Philadelphia | yes | Strong operator forecast (about 3.5% MAPE) and the largest operator. It spans many states, so one weather point fits it worst. |
| PSCO | `PSCO` | Denver | yes | Its operator forecast drifted: off by 4 to 10% through 2025, then running 20 to 29% low from spring 2026. A simple model may beat it, and it is a real drift example. |
| NEVP | `NEVP` | Las Vegas | yes | Middling operator forecast (about 8% MAPE, worse in late 2026) that runs low, a desert summer peak, and some zero-demand hours for validation to catch. |
| CAISO | `CISO` | Sacramento | yes | Middling operator forecast (about 8% MAPE, rising each year), with solar shaping its daytime demand. |
| SRP | `SRP` | Phoenix | **no** | Demand and operator forecast agree until March 2026, then disagree by 20-35% in some months, and nobody can tell which is wrong. Forecast and monitored, but kept out of the promotion gate. |

### Weather-point check

How much of each operator's day-to-day demand does its weather point's temperature explain? `scripts/weather_point_check.py` fits daily mean demand to heating and cooling degree-days (base 65 °F), computed from the point's observed daily mean temperature, plus a weekend term. It covers whole local days from 2024-02-01 to 2026-11-30. Run on 2026-12-15:

| Operator | Weather point | R² |
|---|---|---|
| ERCOT | Dallas-Fort Worth | 0.86 |
| PJM | Philadelphia | 0.79 |
| PSCO | Denver | 0.83 |
| NEVP | Las Vegas | 0.90 |
| CAISO | Sacramento | 0.71 |
| SRP | Phoenix | 0.89 |

No point is clearly weak, so every city stayed. CAISO fits worst, as expected for a territory that runs from the Bay Area to the Los Angeles basin and spans several climates. PJM fits better than its size suggests. San Jose, the other candidate for CAISO, couldn't be compared that day because Open-Meteo's rate limit refused the download. To compare it:

```bash
uv run python scripts/weather_point_check.py --try "CAISO=San Jose:37.34,-121.89"
```

## Dependencies

`pyproject.toml` and `uv.lock` are the source of truth. The direct dependencies' versions match free Colab's preinstalled packages where Colab has them. Two files serve installs without uv:

- `requirements.txt` is the whole lock, exported, for `pip install` anywhere outside Colab.
- `requirements-colab.txt` holds only the direct dependencies, pinned as in `pyproject.toml`, for Colab's install cell. Installing the whole lock in Colab replaced Colab's own versions of packages it depends on and printed pages of conflict warnings ([ADR 0002](docs/adr/0002-colab-installs-direct-pins-only.md)).

After changing a dependency, update `requirements-colab.txt` to match `pyproject.toml`, and regenerate `requirements.txt`:

```bash
uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt
```

CI fails if `requirements.txt` and `uv.lock` disagree, or if `requirements-colab.txt` and `pyproject.toml` do.

## License

Code is under the [MIT License](LICENSE). The data keeps its own licenses, listed under **Data**.
