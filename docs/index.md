# Grid demand forecasting

![Grid demand forecasting: two days of hourly electricity demand, then a day-ahead forecast with its uncertainty band](assets/banner.svg)

Each day at the issue time, this system forecasts every target hour of the next target day's electricity demand for six U.S. grid operators. Once the actuals arrive, it scores each forecast against them and against the operator forecast. It's the reference system for the [Designing ML Systems path](https://github.com/bradleyboehmke/ds-ai-field-guide) and BANA 7075. The code is on [GitHub](https://github.com/bradleyboehmke/grid-demand-forecasting).

## How these docs are organized

| Page | What it holds |
|---|---|
| [Live system](live.md) | The running system as of its latest daily run: a health check for each part, then its forecasts, errors, drift and retraining. Rebuilt after each daily run and approval |
| [Get started](get-started.md) | Running the system in Colab, Codespaces or with uv, and what a maintainer needs to know |
| Levels | The system was built in the order of Google's MLOps maturity levels, which sort ML systems by how much of the work runs without a person. Each level is tagged. [Level 0](levels/level-0.md) is notebooks, and [level 1](levels/level-1.md) is a scheduled pipeline. [Level 2](levels/level-2.md) adds tests, CI, a container, an API and approved promotion |
| [Data](data.md) | The snapshot, why its rows are raw, the operators and their weather points |
| [Architecture](architecture.md) | The master architecture diagram, and a zoomed view for each of the eight stages |
| [Design](design.md) | The decisions that shape the system, and why: the forecast definition, the weather points, the promotion gate, the `live` branch and more |
| [Model card](model-card.md) | The champion LightGBM model: intended use, data, holdout scores, errors by operator, and caveats |
| [Decisions](adr/index.md) | Records of single, narrower decisions |
| [Glossary](glossary.md) | The terms the code, the docs and the lessons use, such as *operator*, *issue time* and *champion* |

The notebooks, the failure scenarios and the precomputed artifacts each have a README in their own folder, linked at the end of the navigation. They stay there because Colab badges and labs point at their paths.

## Repository layout

| Path | Holds |
|---|---|
| `src/grid_forecast/` | The pipeline code |
| `app/` | The Streamlit app: monitoring, the review queue and approvals |
| `notebooks/` | Notebooks, the Colab entry point |
| `scenarios/` | Failure scenarios for labs: what each breaks and where to look |
| `artifacts/` | Precomputed artifacts, so any stage starts cold: validated data, a registered champion, a prediction log, reports and Data Docs |
| `config/` | Operators, validation rules, the promotion gate, model parameters, monitoring and the review queue's threshold. Labs change these |
| `models/` | The level-0 model file, saved by the train notebook |
| `scripts/` | The weather-point check, and `serve_all.sh`, which starts the MLflow UI, the API and the app |
| `data/` | The committed snapshot (`data/snapshot/`) |
| `tests/` | pytest tests |
| `Dockerfile` | The API's container |
| `docs/` | This site's pages. `mkdocs.yml` and `site_hooks.py` build it |
