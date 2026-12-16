"""Level 0's serving script: load the model file a person saved and forecast one target day.

    python scripts/serve.py [--target-day YYYY-MM-DD] [--model models/level0_lightgbm.txt] [--out FILE.csv]

The default target day is tomorrow, as the issue time (13:00 US Eastern) sees it. For a
day after the snapshot, run `python -m grid_forecast.refresh` first, so data/live holds
recent demand and the weather forecast. This script exists only at level 0: level 1
replaces it with a scheduled pipeline. It reads the level-0 model file, never the
registry's champion, which `python -m grid_forecast.pipeline` trains and promotes.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))  # so it runs in Colab, where the package isn't installed

from grid_forecast import data, features, model  # noqa: E402


def tomorrow_eastern() -> date:
    return datetime.now(ZoneInfo(features.ISSUE_TIME_ZONE)).date() + timedelta(days=1)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target-day", type=date.fromisoformat, default=tomorrow_eastern())
    parser.add_argument("--model", type=Path, default=model.MODEL_FILE)
    parser.add_argument("--out", type=Path, help="CSV to write; by default the forecast is only printed")
    args = parser.parse_args(argv)

    booster = model.load(args.model)
    demand, weather = data.load(live=True)
    try:
        out = model.forecast(booster, args.target_day, demand, weather)
    except ValueError as e:
        parser.exit(1, f"{e}\n")
    print(f"Model forecast (MW) for target day {args.target_day}, by target hour:")
    print(out.pivot(index="hour", columns="operator", values="model_forecast").round(0).to_string())
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(args.out, index=False)
        print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
