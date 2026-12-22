# Docs

| Document | What it holds |
|---|---|
| [`architecture.md`](architecture.md) | The master architecture diagram, and a zoomed view for each of the eight stages. Mermaid, drawn by GitHub from the text |
| [`design.md`](design.md) | The decisions that shape the system, and why: the forecast definition, the weather points, the promotion gate, the `live` branch and more |
| [`model-card.md`](model-card.md) | The champion LightGBM model: intended use, data, holdout scores, errors by operator, and caveats |
| [`adr/`](adr/) | Decision records for single, narrower decisions |

`tests/test_docs.py` checks that every stage has a diagram, that the model card's scores and settings match the committed champion and `config/model.yaml`, and that every relative link here resolves. Rebuilding the precomputed artifacts each term means updating the model card's numbers.
