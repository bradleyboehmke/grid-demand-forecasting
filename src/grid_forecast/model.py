"""The level-0 model: one LightGBM model across all operators, with fixed settings.

Settings live in config/model.yaml. The model predicts demand in MW for each target hour
from features.FEATURES; a person saves it to a file, and serving loads that file.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import yaml

from grid_forecast import config, features


def settings(path: Path = config.CONFIG_DIR / "model.yaml") -> dict:
    return yaml.safe_load(path.read_text())


def split(rows: pd.DataFrame, holdout_days: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(train, holdout): the holdout is the last holdout_days target days in rows."""
    first_held = max(rows["target_day"]) - timedelta(days=holdout_days - 1)
    held = rows["target_day"] >= first_held
    return rows.loc[~held], rows.loc[held]


def train(rows: pd.DataFrame, s: dict) -> lgb.Booster:
    """Fit on rows with usable demand (present and above zero): features.FEATURES -> demand."""
    usable = rows.loc[rows["demand"] > 0]
    data = lgb.Dataset(usable[features.FEATURES], label=usable["demand"])
    return lgb.train(s["params"], data, num_boost_round=s["num_boost_round"])


def predict(booster: lgb.Booster, rows: pd.DataFrame) -> np.ndarray:
    return booster.predict(rows[features.FEATURES])


def save(booster: lgb.Booster, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    booster.save_model(path)


def load(path: Path) -> lgb.Booster:
    return lgb.Booster(model_file=path)


def forecast(booster: lgb.Booster, day: date, demand: pd.DataFrame, weather: pd.DataFrame,
             operators: list[str] | None = None) -> pd.DataFrame:
    """The model forecast for every target hour of one target day.

    Raises ValueError if the weather forecast or recent demand the features need is missing,
    rather than forecasting from gaps.
    """
    targets = features.target_hours(day)
    if operators is not None:
        targets = targets.loc[targets["operator"].isin(operators)].reset_index(drop=True)
    rows = features.build(targets, demand, weather)
    no_weather = sorted(set(rows.loc[rows[features.FEATURES].filter(like="temperature").isna().any(axis=1), "operator"]))
    if no_weather:
        raise ValueError(f"No weather forecast for {', '.join(no_weather)} on {day}. "
                         "Run `python -m grid_forecast.refresh` first.")
    no_demand = sorted(set(rows.loc[rows["mean_demand_week_to_48h_before"].isna(), "operator"]))
    if no_demand:
        raise ValueError(f"No demand from the week before 48 hours ahead of {day} for {', '.join(no_demand)}. "
                         "Run `python -m grid_forecast.refresh` first.")
    out = rows[features.KEYS].copy()
    out["operator"] = out["operator"].astype(str)
    out["model_forecast"] = predict(booster, rows)
    return out
