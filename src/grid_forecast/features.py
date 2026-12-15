"""The model's inputs for each target hour, using only what was available at the issue time.

Training and serving both build features here, so they can't drift apart. Demand
enters only from 48 hours or more before each target hour, which is always before the
issue time (13:00 US Eastern the day before the target day). Weather is the forecast
made 48 hours before each hour (docs/adr/0001), never observed weather.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

from grid_forecast import config, open_meteo, snapshot

KEYS = ["operator", "target_day", "hour", "time_utc"]
LAGS = [48, 72, 168]  # hours before the target hour; 168 is also the naive forecast
FEATURES = [
    "operator",
    "hour",
    "day_of_week",
    "day_of_year",
    "holiday",
    *[f"demand_{k}h_before" for k in LAGS],
    "mean_demand_week_to_48h_before",
    *open_meteo.VARIABLES,
    "day_max_temperature",
    "day_min_temperature",
]
NAIVE = "demand_168h_before"

_H = pd.Timedelta(hours=1)


def target_hours(day: date) -> pd.DataFrame:
    """Every operator's target hours for one target day, numbered 1..n in local time.

    n is 24, or 23 and 25 on the days daylight saving time starts and ends (not in Phoenix).
    time_utc is the end of each hour, as EIA keys it.
    """
    frames = []
    for o in config.operators():
        tz = ZoneInfo(o.timezone)
        start = pd.Timestamp(datetime.combine(day, time(), tz)).tz_convert("UTC")
        end = pd.Timestamp(datetime.combine(day + timedelta(days=1), time(), tz)).tz_convert("UTC")
        times = pd.date_range(start + _H, end, freq="h")
        frames.append(pd.DataFrame({"operator": o.name, "target_day": day, "hour": range(1, len(times) + 1), "time_utc": times}))
    return pd.concat(frames, ignore_index=True)


def _shifted(series: pd.Series, targets: pd.DataFrame, hours: int) -> pd.Series:
    """series (indexed by operator, time_utc) read at each target hour minus `hours`."""
    at = pd.MultiIndex.from_arrays([targets["operator"], targets["time_utc"] - hours * _H])
    return pd.Series(series.reindex(at).to_numpy(), index=targets.index)


def build(targets: pd.DataFrame, demand: pd.DataFrame, weather: pd.DataFrame) -> pd.DataFrame:
    """Features for each row of targets (operator, target_day, hour, time_utc).

    demand: operator, time_utc, demand. Zero, negative and missing demand are never used.
    weather: operator, time_utc and the weather forecast variables.
    Returns KEYS then the remaining FEATURES, in the order of targets.
    """
    out = targets[KEYS].copy()
    day = pd.to_datetime(out["target_day"])
    out["day_of_week"] = day.dt.dayofweek
    out["day_of_year"] = day.dt.dayofyear
    holidays = USFederalHolidayCalendar().holidays(day.min(), day.max())
    out["holiday"] = day.isin(holidays).astype(int)

    usable = demand.loc[demand["demand"] > 0].set_index(["operator", "time_utc"])["demand"].sort_index()
    for k in LAGS:
        out[f"demand_{k}h_before"] = _shifted(usable, out, k)
    week_mean = usable.groupby(level="operator", group_keys=False).apply(
        lambda s: s.droplevel("operator").rolling("168h").mean().set_axis(s.index)
    )
    out["mean_demand_week_to_48h_before"] = _shifted(week_mean, out, 48)

    wx = weather.set_index(["operator", "time_utc"])
    at = pd.MultiIndex.from_arrays([out["operator"], out["time_utc"]])
    for v in open_meteo.VARIABLES:
        out[v] = wx[v].reindex(at).to_numpy(dtype=float)
    by_day = out.groupby(["operator", "target_day"])["temperature_2m"]
    out["day_max_temperature"] = by_day.transform("max")
    out["day_min_temperature"] = by_day.transform("min")

    out["operator"] = pd.Categorical(out["operator"], categories=[o.name for o in config.operators()])
    return out[KEYS + [f for f in FEATURES if f not in KEYS]]


def table(hourly: pd.DataFrame, weather: pd.DataFrame, start: date = snapshot.WEATHER_START) -> pd.DataFrame:
    """Features for every hour in hourly from start, with its actuals and operator forecast.

    Starts where weather forecasts start; earlier demand still feeds the lags.
    """
    targets = hourly.loc[hourly["target_day"] >= start].reset_index(drop=True)
    out = build(targets, hourly, weather)
    out["demand"] = targets["demand"]
    out["operator_forecast"] = targets["operator_forecast"]
    return out
