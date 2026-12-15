# Grid demand forecasting

Each day at the issue time, this system forecasts every target hour of the next target day's electricity demand for six U.S. grid operators. Once the actuals arrive, it scores each forecast against them and against the operator forecast. It is the reference system for the [Designing ML Systems path](https://github.com/bradleyboehmke/ds-ai-field-guide) and BANA 7075. Terms like *operator*, *issue time* and *champion* are defined in [`GLOSSARY.md`](GLOSSARY.md).

> **Status:** being built. This branch is the repository scaffold. Data, the level-0 notebooks and the pipeline arrive in later steps ([#1](https://github.com/bradleyboehmke/grid-demand-forecasting/issues/1)).

## Maturity levels

The system is built in the order of Google's MLOps maturity levels, and each level is tagged:

| Tag | What it is |
|---|---|
| `level-0-manual` | Notebooks. A person trains the model and hands the file to a serving script. |
| `level-1-pipeline` | An automated pipeline that runs on a schedule, with validation, a registry and monitoring. |
| `main` (level 2) | Tests and CI/CD, a container, an API and an app. Retraining produces candidates, and a person approves each promotion. |

## Get started

**Colab:** open a notebook from `notebooks/` and run its install cell, which uses `requirements.txt`.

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
| `config/` | Operators, thresholds and model parameters: what labs change |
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
| PSCO | `PSCO` | Denver | yes | Its operator forecast drifted: within about 8% through 2025, then running about 25% low from spring 2026. A simple model may beat it, and it is a real drift example. |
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

`pyproject.toml` and `uv.lock` are the source of truth. The versions match free Colab's preinstalled packages where Colab has them. `requirements.txt` is exported from the lock for Colab's install cell. After changing a dependency, regenerate it:

```bash
uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt
```

CI fails if `requirements.txt` and `uv.lock` disagree.

## License

Code is under the [MIT License](LICENSE). The data keeps its own licenses, listed under **Data**.
