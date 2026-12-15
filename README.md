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

*To come with the snapshot: sources, licenses, Open-Meteo's CC BY attribution, and why course use is non-commercial.*

## Dependencies

`pyproject.toml` and `uv.lock` are the source of truth. The versions match free Colab's preinstalled packages where Colab has them. `requirements.txt` is exported from the lock for Colab's install cell. After changing a dependency, regenerate it:

```bash
uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt
```

CI fails if `requirements.txt` and `uv.lock` disagree.

## License

Code is under the [MIT License](LICENSE). The data keeps its own licenses, listed under **Data**.
