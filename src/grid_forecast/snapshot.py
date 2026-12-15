"""Build the committed snapshot in data/snapshot/, re-cut between terms.

    python -m grid_forecast.snapshot [--eia-cache DIR] [--only demand|weather]

Demand covers DEMAND_START..END by EIA's Data Date. Weather starts later, at
WEATHER_START, because Open-Meteo's archive of 48-hour-old forecasts is patchy before
February 2024 (docs/adr/0001); demand starts earlier so lags exist from the first
training row.
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from grid_forecast import config, eia930, open_meteo

DEMAND_START = date(2023, 12, 1)
WEATHER_START = date(2024, 2, 1)
END = date(2026, 11, 30)

SNAPSHOT_DIR = Path(__file__).resolve().parents[2] / "data" / "snapshot"
DEMAND_FILE = "eia930_demand.parquet"
WEATHER_FILES = {open_meteo.FORECAST: "weather_forecast.parquet", open_meteo.OBSERVED: "weather_observed.parquet"}


def demand(start: date, end: date, cache_dir: Path | None = None) -> pd.DataFrame:
    codes = [o.eia_code for o in config.operators()]
    frames = [eia930.fetch(name, codes, cache_dir) for name in eia930.six_month_files(start, end)]
    return eia930.within(pd.concat(frames, ignore_index=True), start, end)


def weather(kind: str, start: date, end: date) -> pd.DataFrame:
    """Hourly weather in UTC. Runs a day past end, so it covers end's last local hours."""
    end = end + timedelta(days=1)
    frames = [open_meteo.fetch(kind, o.name, o.weather_point, start, end) for o in config.operators()]
    return pd.concat(frames, ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--eia-cache", type=Path, help="folder holding already-downloaded EIA-930 files")
    parser.add_argument("--only", choices=["demand", "weather"])
    args = parser.parse_args()
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    if args.only in (None, "demand"):
        demand(DEMAND_START, END, args.eia_cache).to_parquet(SNAPSHOT_DIR / DEMAND_FILE, index=False)
    if args.only in (None, "weather"):
        for kind, name in WEATHER_FILES.items():
            weather(kind, WEATHER_START, END).to_parquet(SNAPSHOT_DIR / name, index=False)


if __name__ == "__main__":
    main()
