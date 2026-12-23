"""The README and the documents in docs/, and the documentation site's link rewrite."""

import importlib.util
import re
from pathlib import Path

import pandas as pd

from grid_forecast import model

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
REPO = "https://github.com/bradleyboehmke/grid-demand-forecasting"
STAGES = ["Framing", "Data", "Model development", "Deployment", "Monitoring", "Testing", "Responsible ML",
          "Whole system"]


def sections(text: str) -> dict[str, str]:
    """Each '## ' heading's text, keyed by the heading."""
    parts = re.split(r"^## (.+)$", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


def mermaid_blocks(text: str) -> list[str]:
    """The source of each ```mermaid fenced block."""
    return re.findall(r"^```mermaid\n(.*?)^```", text, flags=re.MULTILINE | re.DOTALL)


def test_architecture_has_a_master_diagram_and_one_view_per_stage():
    found = sections((DOCS / "architecture.md").read_text())
    assert mermaid_blocks(found["The whole system"]), "no master diagram"
    for n, stage in enumerate(STAGES, start=1):
        heading = f"Stage {n}: {stage}"
        assert heading in found, f"no zoomed view for {heading}"
        assert mermaid_blocks(found[heading]), f"{heading} has no diagram"


def table_rows(text: str) -> dict[str, list[str]]:
    """A Markdown table's body rows, keyed by the first cell with any ** and backticks removed."""
    rows = {}
    for line in text.splitlines():
        if line.startswith("|") and not set(line) <= set("|-: "):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            rows[cells[0].replace("*", "").replace("`", "")] = cells[1:]
    return rows


def test_model_card_scores_are_the_committed_champions():
    """The card's holdout MAPE, to one decimal, is the precomputed champion's: rebuilding the
    artifacts each term without updating the card fails here."""
    committed = pd.read_csv(next((ROOT / "artifacts/state/mlartifacts").rglob("holdout_mape.csv")), index_col=0)
    card = table_rows(sections((DOCS / "model-card.md").read_text())["Holdout scores"])
    for operator, scores in committed.iterrows():
        row = card[operator if scores["in_gate"] else f"{operator} (not gated)"]
        expected = [f"{scores[c]:.1f}" for c in ["candidate", "naive forecast", "operator forecast"]]
        assert row[:3] == expected, operator
        assert row[3] == f"{int(scores['hours']):,}", operator


def test_model_card_settings_are_config_model_yaml():
    settings = model.settings()
    card = table_rows(sections((DOCS / "model-card.md").read_text())["Model details"])
    for key, value in {**settings["params"], "num_boost_round": settings["num_boost_round"],
                       "holdout_days": settings["holdout_days"]}.items():
        as_written = str(value).lower() if isinstance(value, bool) else str(value)  # YAML's true, not True
        assert card[key][0] == f"`{as_written}`", key


def test_design_document_records_each_decision():
    found = sections((DOCS / "design.md").read_text())
    for decision in ["The forecast definition", "The weather points", "The promotion gate", "The `live` branch"]:
        assert decision in found, f"no section for {decision}"
        assert "**Why.**" in found[decision], f"{decision} doesn't say why"


GENERATED = {DOCS / "live.md"}  # written before each build by grid_forecast.live_page, never committed


def test_every_relative_link_in_the_readme_and_docs_resolves():
    broken = []
    for doc in [ROOT / "README.md", *DOCS.rglob("*.md")]:
        for target in re.findall(r"\]\(([^)\s]+)\)", doc.read_text()):
            path = target.split("#")[0]
            resolved = (doc.parent / path).resolve()
            if path and not re.match(r"[a-z]+:", path) and not resolved.exists() and resolved not in GENERATED:
                broken.append(f"{doc.relative_to(ROOT)}: {target}")
    assert not broken, "\n".join(broken)


def test_readme_keeps_the_headings_lessons_and_the_site_link_to():
    """Lessons link to these anchors (#level-0-manual and so on): rename one only together with
    a search of the field guide for it. The site's pages link to the last two."""
    headings = re.findall(r"^#+ (.+)$", (ROOT / "README.md").read_text(), flags=re.MULTILINE)
    for heading in ["Level 0: manual", "Level 1: pipeline", "Sources and licenses", "Your own copy"]:
        assert heading in headings, heading


def site_hooks():
    """The site's build hook, loaded from its file: it imports without MkDocs installed."""
    spec = importlib.util.spec_from_file_location("site_hooks", ROOT / "site_hooks.py")
    hooks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hooks)
    return hooks


def test_site_links_leaving_docs_open_the_file_on_github():
    rewrite = site_hooks().rewrite_links
    assert (rewrite("The [gate](../config/gate.yaml).", "design.md", REPO)
            == f"The [gate]({REPO}/blob/main/config/gate.yaml).")


def test_site_links_from_a_subfolder_keep_their_anchor():
    rewrite = site_hooks().rewrite_links
    assert (rewrite("See [it](../../README.md#sources-and-licenses).", "levels/level-0.md", REPO + "/")
            == f"See [it]({REPO}/blob/main/README.md#sources-and-licenses).")


def test_site_links_within_docs_anchors_and_urls_are_unchanged():
    rewrite = site_hooks().rewrite_links
    for text, page in [("[ADR](adr/0001-x.md)", "design.md"), ("[data](../data.md#the-operators)", "levels/level-1.md"),
                       ("[below](#the-gate)", "design.md"), ("[EIA](https://www.eia.gov/)", "data.md"),
                       ("[Level 0](levels/level-0.md)", "index.md")]:
        assert rewrite(text, page, REPO) == text
