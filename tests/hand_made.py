"""Prediction logs built by hand, for the health checks and the Live system page."""

from datetime import date, timedelta

import pandas as pd

from grid_forecast import batch

AS_OF = date(2027, 1, 13)  # the latest issue date: it forecast target day 2027-01-14
OPERATORS = ["ERCOT", "PJM", "PSCO", "NEVP", "CAISO", "SRP"]


def day(operator: str, target_day: date, hours: int = 24, actual: float | None = None,
        served: float = 100.0, naive: float = 110.0, model: float | None = None) -> pd.DataFrame:
    """One operator's target day in the prediction log, issued the day before. A flat forecast in MW,
    scored with a flat actual if one is given."""
    start = pd.Timestamp(target_day, tz="UTC") + pd.Timedelta(hours=6)
    return pd.DataFrame({
        "operator": operator, "target_day": target_day, "hour": range(1, hours + 1),
        "time_utc": pd.date_range(start, periods=hours, freq="h"), "issued_on": target_day - timedelta(days=1),
        "model_version": "1", "model_forecast": served if model is None else model, "served_forecast": served,
        "naive_forecast": naive, "actual": float("nan") if actual is None else actual,
        "operator_forecast": float("nan") if actual is None else 105.0,
        "scored_on": None if actual is None else target_day + timedelta(days=1)})


def log(*days: pd.DataFrame) -> pd.DataFrame:
    return pd.concat(days, ignore_index=True)[batch.LOG_COLUMNS]


def every_operator(target_day: date, **kwargs) -> list[pd.DataFrame]:
    return [day(o, target_day, **kwargs) for o in OPERATORS]


LATEST = AS_OF + timedelta(days=1)
