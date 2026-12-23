# Get started

You can run this system in Colab, in a GitHub Codespace, or on your own machine. Which one to open depends on what you're running: Colab runs the notebooks, and a Codespace or your own machine runs everything.

| You want to | Open |
|---|---|
| Run notebooks 1 to 6: levels 0 and 1, from ingesting the data to the daily batch job | Colab |
| Start the API, the monitoring app or the MLflow UI, or run the tests | A Codespace |
| Build and run the API's container | Your own machine, with Docker |
| Change the code and keep your changes | A Codespace, or your own machine |

## Colab

Colab is the quickest start: it needs only a Google account, and nothing is installed on your computer. Open a notebook from its badge in [`notebooks/`](../notebooks/README.md) and run it top to bottom. Its first cell clones the repository and installs `requirements-colab.txt`.

The notebooks don't start the API, the app or the MLflow UI. Those are servers you open in their own browser tab, which a Codespace forwards for you and Colab doesn't. Colab also forgets everything when its runtime stops, including a trained model and the prediction log. Each notebook loads the data again, so you can open any of them on its own.

## Codespaces

A Codespace is a Linux machine in the cloud with VS Code in your browser, built from the repository's devcontainer (`.devcontainer/devcontainer.json`, the file that says what to install). Open one from the repository's "Code" button, on the "Codespaces" tab. It installs everything from `uv.lock` and forwards ports 5000 (MLflow), 8000 (FastAPI) and 8501 (Streamlit), so each server opens in a tab of your browser. The notebooks run there too, in VS Code.

This command serves all three on the snapshot. If the state folder is empty, it starts from the [precomputed artifacts](../artifacts/README.md):

```bash
bash scripts/serve_all.sh
```

Codespaces is free up to a monthly limit. A personal GitHub account gets 120 core hours a month, and a verified student gets 180. The smallest machine has 2 cores, so 120 core hours is about 60 hours of use. Stop the Codespace when you're done, because an idle one still counts until it times out. These limits are from [GitHub's billing docs](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces) and the [GitHub Education docs](https://docs.github.com/en/education/about-github-education/github-education-for-students/about-github-education-for-students), read 2026-12-22.

The Codespace doesn't have Docker, so build the container on your own machine.

## Your own machine

Install [uv](https://docs.astral.sh/uv/), clone the repository, and install everything from the lock:

```bash
uv sync
```

Then check that it works by running the tests:

```bash
uv run pytest
```

Every command in these docs then runs as written. Building the container needs [Docker](https://docs.docker.com/get-started/get-docker/) as well.

## Start any stage cold

A lesson or lab can start partway through the system, without running the stages before it. `uv run python -m grid_forecast.artifacts restore` copies the precomputed artifacts into the state folder, as if the training pipeline and four weeks of the daily batch job had run. [`artifacts/README.md`](../artifacts/README.md) says which stage uses which.

## For maintainers

### Dependencies

`pyproject.toml` and `uv.lock` are the source of truth. The direct dependencies' versions match free Colab's preinstalled packages where Colab has them. Two files serve installs without uv:

- `requirements.txt` is the whole lock, exported, for `pip install` anywhere outside Colab.
- `requirements-colab.txt` holds only the direct dependencies, pinned as in `pyproject.toml`, for Colab's install cell. Installing the whole lock in Colab replaced Colab's own versions of packages it depends on and printed pages of conflict warnings ([ADR 0002](adr/0002-colab-installs-direct-pins-only.md)).

After changing a dependency, update `requirements-colab.txt` to match `pyproject.toml`, and regenerate `requirements.txt`:

```bash
uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt
```

CI fails if `requirements.txt` and `uv.lock` disagree, or if `requirements-colab.txt` and `pyproject.toml` do.

The `docs` dependency group holds this site's tool, Material for MkDocs, pinned in the lock. Neither Colab, nor the devcontainer, nor `requirements.txt` installs it.

### The documentation site

The site is built from `docs/` by [`mkdocs.yml`](../mkdocs.yml), and [`.github/workflows/docs.yml`](../.github/workflows/docs.yml) publishes it to GitHub Pages on every push to `main`, by hand, and after each successful daily run and approval. Before building, the workflow writes the Live system page, `docs/live.md`, from a checkout of the `live` branch with [`live_page.py`](../src/grid_forecast/live_page.py), and copies the two Evidently reports into `docs/live/`. Neither is committed. The page's health checks come from [`health.py`](../src/grid_forecast/health.py). Its daily-run check is judged again when the page loads, by [`docs/javascripts/live.js`](javascripts/live.js), because a daily run that fails never rebuilds the page.

The navigation lists the Live system page, so write it before you preview the site. Without `--state` it writes the page a copy with no `live` branch shows; pass a checkout of `live` (or any state folder, such as `artifacts/state`) to see the real one:

```bash
uv run python -m grid_forecast.live_page          # or: --state path/to/live
uv run --group docs mkdocs serve
```

A page links to a config file, a module or a folder's README with a relative link, so it reads correctly on GitHub too. The site holds only `docs/`, so the build hook, [`site_hooks.py`](../site_hooks.py), points each link that leaves `docs/` at the file on GitHub. The Glossary page includes the root [`GLOSSARY.md`](../GLOSSARY.md) when the site is built; edit the root file, not a copy. A new page needs an entry in `mkdocs.yml`'s `nav`, or the strict build fails.

### What the docs tests check

`tests/test_docs.py` checks that:

- every architecture stage has a diagram
- the model card's scores and settings match the committed champion and `config/model.yaml`
- the design document gives each of its main decisions a section that says why
- every relative link in the README and `docs/` resolves
- the README keeps the headings that lessons and this site link to
- the build hook rewrites links as above

CI's `docs` job writes the Live system page without `live`, then builds the site with `--strict`, which fails on a broken link or anchor within the site and on a page missing from the navigation.

### After rebuilding the precomputed artifacts

Rebuilding the [precomputed artifacts](../artifacts/README.md) each term means updating the [model card](model-card.md)'s numbers. Its test fails until you do.

### Headings are link targets

Lessons in the [field guide](https://github.com/bradleyboehmke/ds-ai-field-guide) link to pages and to the anchors their headings make, such as the README's `#level-0-manual`. Renaming a heading breaks those links. Rename one only together with a search of the field guide for its anchor, and update what you find.
