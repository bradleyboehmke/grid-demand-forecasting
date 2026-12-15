"""Score forecasts against actuals: MAPE by operator."""

from __future__ import annotations

import pandas as pd


def mape_by_operator(rows: pd.DataFrame, forecasts: list[str], actual: str = "demand") -> pd.DataFrame:
    """MAPE in percent for each forecast column, one row per operator, plus the hours scored.

    Every forecast is scored on the same hours: those with actuals above zero and a value
    from every forecast. Zero or missing actuals can't be scored as a percentage.
    """
    scored = rows.loc[(rows[actual] > 0) & rows[forecasts].notna().all(axis=1)]
    errors = scored[forecasts].sub(scored[actual], axis=0).abs().div(scored[actual], axis=0) * 100
    errors["operator"] = scored["operator"]
    grouped = errors.groupby("operator", observed=True, sort=False)
    out = grouped[forecasts].mean()
    out["hours"] = grouped.size()
    order = rows["operator"].cat.categories if isinstance(rows["operator"].dtype, pd.CategoricalDtype) else pd.unique(rows["operator"])
    return out.reindex([o for o in order if o in out.index])
