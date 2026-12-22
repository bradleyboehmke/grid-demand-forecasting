# Get started

**Colab:** open a notebook from its badge in [`notebooks/`](../notebooks/README.md) and run it top to bottom. Its first cell clones the repository and installs `requirements-colab.txt`.

**Codespaces or a local devcontainer:** open the repository in a Codespace. The devcontainer installs everything from `uv.lock` and forwards ports 5000 (MLflow), 8000 (FastAPI) and 8501 (Streamlit). To serve all three on the snapshot, starting from the [precomputed artifacts](../artifacts/README.md) if the state folder is empty:

```bash
bash scripts/serve_all.sh
```

**Start any stage cold:** `uv run python -m grid_forecast.artifacts restore` copies the precomputed artifacts into the state folder, as if the training pipeline and four weeks of the daily batch job had run. [`artifacts/README.md`](../artifacts/README.md) says which stage uses which.

**Locally with [uv](https://docs.astral.sh/uv/):**

```bash
uv sync
```

```bash
uv run pytest
```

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

The site is built from `docs/` by [`mkdocs.yml`](../mkdocs.yml), and [`.github/workflows/docs.yml`](../.github/workflows/docs.yml) publishes it to GitHub Pages on every push to `main`. To preview it while you edit:

```bash
uv run --group docs mkdocs serve
```

A page links to a config file, a module or a folder's README with a relative link, so it reads correctly on GitHub too. The site holds only `docs/`, so the build hook, [`site_hooks.py`](../site_hooks.py), points each link that leaves `docs/` at the file on GitHub. The Glossary page includes the root [`GLOSSARY.md`](../GLOSSARY.md) when the site is built; edit the root file, not a copy. A new page needs an entry in `mkdocs.yml`'s `nav`, or the strict build fails.

### What the docs tests check

`tests/test_docs.py` checks that every architecture stage has a diagram, that the model card's scores and settings match the committed champion and `config/model.yaml`, that every relative link in the README and `docs/` resolves, that the README keeps the headings lessons link to, and that the build hook rewrites links as above. CI's `docs` job builds the site with `--strict`, which fails on a broken link or anchor within the site and on a page missing from the navigation.

### After rebuilding the precomputed artifacts

Rebuilding the [precomputed artifacts](../artifacts/README.md) each term means updating the [model card](model-card.md)'s numbers. Its test fails until you do.

### Headings are link targets

Lessons in the [field guide](https://github.com/bradleyboehmke/ds-ai-field-guide) link to pages and to the anchors their headings make, such as the README's `#level-0-manual`. Renaming a heading breaks those links. Rename one only together with a search of the field guide for its anchor, and update what you find.
