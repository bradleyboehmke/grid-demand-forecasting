# Grid demand forecasting

![Grid demand forecasting: two days of hourly electricity demand, then a day-ahead forecast with its uncertainty band](docs/assets/banner.svg)

Each day at the issue time, this system forecasts every target hour of the next target day's electricity demand for six U.S. grid operators. Once the actuals arrive, it scores each forecast against them and against the operator forecast. It's the reference system for the [Designing ML Systems path](https://github.com/bradleyboehmke/ds-ai-field-guide) and BANA 7075. Terms like *operator*, *issue time* and *champion* are defined in [`GLOSSARY.md`](GLOSSARY.md). The full documentation is at [bradleyboehmke.github.io/grid-demand-forecasting](https://bradleyboehmke.github.io/grid-demand-forecasting/).

> **Status: level 1.** Level 0 is tagged `level-0-manual` and level 1 `level-1-pipeline`. Level 2 is under way: tests, CI, the API and its container, the monitoring and review app, and approved promotion are in ([#1](https://github.com/bradleyboehmke/grid-demand-forecasting/issues/1)).

The system was built in the order of Google's [MLOps maturity levels](https://cloud.google.com/architecture/mlops-continuous-delivery-and-automation-pipelines-in-machine-learning), which sort ML systems by how much of the work runs without a person. Each level takes more of that work away:

```mermaid
flowchart LR
    L0["<b>Level 0: manual</b><br/>A person runs the notebooks,<br/>judges the model and<br/>hands its file to serving"]
    L1["<b>Level 1: pipeline</b><br/>A schedule validates, trains,<br/>gates and forecasts every day.<br/>A person reads the reports"]
    L2["<b>Level 2: tests, CI, a container and an API</b><br/>CI tests every change; an API serves on request.<br/>A person reviews forecasts<br/>and approves each promotion"]
    L0 -- "no longer by hand:<br/>checking data, recording runs,<br/>promoting, running daily" --> L1
    L1 -- "no longer by hand:<br/>testing changes, serving requests" --> L2
```

## Level 0: manual

Tagged `level-0-manual`. A person runs four notebooks in order, saves a LightGBM model file and hands it to serving. Nothing is scheduled, validated, tracked or gated, so checking the data, judging the model and running it each day are all left to a person. Read [Level 0 in full](https://bradleyboehmke.github.io/grid-demand-forecasting/levels/level-0/).

## Level 1: pipeline

Tagged `level-1-pipeline`. One command validates the data, trains a candidate, scores it against the champion and registers it behind a promotion gate. A daily batch job forecasts with the champion and writes monitoring reports. A schedule runs both and commits the results to the `live` branch. Reading the reports and acting on them is still a person's job. Read [Level 1 in full](https://bradleyboehmke.github.io/grid-demand-forecasting/levels/level-1/).

## Level 2: tests, CI, a container and an API

Level 2 is being built on `main` ([#1](https://github.com/bradleyboehmke/grid-demand-forecasting/issues/1)). CI runs the tests on every change, an API in a container forecasts on request, and an app shows monitoring and a review queue. Retraining still makes candidates, but a person approves each promotion. Read [Level 2 in full](https://bradleyboehmke.github.io/grid-demand-forecasting/levels/level-2/).

## Get started

- **Colab:** open a notebook from its badge in [`notebooks/`](notebooks/README.md) and run it top to bottom.
- **Codespaces:** open the repository in a Codespace, then run `bash scripts/serve_all.sh` to serve MLflow, the API and the app on the snapshot.
- **Locally with [uv](https://docs.astral.sh/uv/):** run `uv sync`, then `uv run pytest`.

[Get started](https://bradleyboehmke.github.io/grid-demand-forecasting/get-started/) has the details, including how to start any stage cold from the [precomputed artifacts](artifacts/README.md).

## Documentation

The [documentation site](https://bradleyboehmke.github.io/grid-demand-forecasting/) holds each level's walkthrough, the data and its operators, the [architecture diagrams](docs/architecture.md), the [design document](docs/design.md), the [model card](docs/model-card.md), the decision records and the glossary. It's built from [`docs/`](docs/index.md) on every push to `main`, so the files there read the same on GitHub.

## Your own copy

This repository is a template. A copy runs everything above, but two things are switched off until you turn them on:

- **The daily schedule.** Only this repository runs [`.github/workflows/daily.yml`](.github/workflows/daily.yml): its job is guarded by `if: github.repository == 'bradleyboehmke/grid-demand-forecasting'`. Change that line to your copy's name to run it.
- **Your own documentation site.** [`.github/workflows/docs.yml`](.github/workflows/docs.yml) has the same guard: change it to your copy's name. In [`mkdocs.yml`](mkdocs.yml), replace `bradleyboehmke/grid-demand-forecasting` and `bradleyboehmke.github.io` with your copy's, so the site's links open your files. Then, in your copy's Settings > Pages, choose "GitHub Actions" as the source.

## Sources and licenses

- **Demand and operator forecasts:** U.S. Energy Information Administration, [Form EIA-930](https://www.eia.gov/electricity/gridmonitor/), the six-month balance files. It's U.S. government data, so it's in the public domain. EIA asks for a source line ([copyrights and reuse](https://www.eia.gov/about/copyrights_reuse.php)): *Source: U.S. Energy Information Administration, Form EIA-930, Hourly Electric Grid Monitor, accessed December 2026.*
- **Weather:** [Weather data by Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Forecasts come from the [Previous Runs API](https://open-meteo.com/en/docs/previous-runs-api) and observations from the [Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api). Open-Meteo's free API is for non-commercial use only ([terms](https://open-meteo.com/en/terms)). This repository uses it for teaching, in a university course and a free online guide. Nothing here is sold or carries ads, and no one pays for access to the data. If you reuse this template for commercial work, you need Open-Meteo's paid API.

## License

Code is under the [MIT License](LICENSE). The data keeps its own licenses, listed under [Sources and licenses](#sources-and-licenses).
