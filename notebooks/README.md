# Notebooks

Level 0 of the system: a person runs these in order. Each one loads the data again, so any of them also runs on its own.

| Notebook | Open in Colab |
|---|---|
| 1. Ingest the snapshot | [01_ingest.ipynb](https://colab.research.google.com/github/bradleyboehmke/grid-demand-forecasting/blob/main/notebooks/01_ingest.ipynb) |
| 2. Explore | [02_explore.ipynb](https://colab.research.google.com/github/bradleyboehmke/grid-demand-forecasting/blob/main/notebooks/02_explore.ipynb) |
| 3. Train | [03_train.ipynb](https://colab.research.google.com/github/bradleyboehmke/grid-demand-forecasting/blob/main/notebooks/03_train.ipynb) |
| 4. Evaluate | [04_evaluate.ipynb](https://colab.research.google.com/github/bradleyboehmke/grid-demand-forecasting/blob/main/notebooks/04_evaluate.ipynb) |

The first cell of each sets up the run. In Colab it clones the repository into `/content/grid-demand-forecasting` and installs `requirements.txt`; elsewhere it uses the checkout you're in. If you made your own copy from the template, change `REPO` in that cell to it. To run the notebooks as they were at a tagged level, set `REF` to the tag, such as `level-0-manual`.

The notebooks import their code from `src/grid_forecast/`, so they stay short and training and serving share one definition of the features. They're committed without outputs; `tests/test_notebooks.py` runs each one top to bottom.
