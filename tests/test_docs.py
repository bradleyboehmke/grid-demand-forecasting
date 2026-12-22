"""The documents in docs/: the architecture diagrams, the model card and the design document."""

import re
from pathlib import Path

import pandas as pd

from grid_forecast import model

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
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


def test_every_relative_link_in_docs_resolves():
    broken = []
    for doc in DOCS.rglob("*.md"):
        for target in re.findall(r"\]\(([^)\s]+)\)", doc.read_text()):
            path = target.split("#")[0]
            if path and not re.match(r"[a-z]+:", path) and not (doc.parent / path).exists():
                broken.append(f"{doc.relative_to(ROOT)}: {target}")
    assert not broken, "\n".join(broken)
