"""Fetch the data that arrived after the snapshot, with no key.

    python -m grid_forecast.refresh [--out data/live] [--through YYYY-MM-DD]

Writes the same three files as the snapshot, covering the day after the snapshot's END
through --through (default: today). The snapshot itself never changes.
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path

from grid_forecast import snapshot

LIVE_DIR = snapshot.SNAPSHOT_DIR.parent / "live"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=LIVE_DIR)
    parser.add_argument("--through", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    start = snapshot.END + timedelta(days=1)
    args.out.mkdir(parents=True, exist_ok=True)
    demand = snapshot.demand(start, args.through)
    demand.to_parquet(args.out / snapshot.DEMAND_FILE, index=False)
    print(f"demand: {len(demand)} rows through {demand['Data Date'].iloc[-1] if len(demand) else 'none'}")
    for kind, name in snapshot.WEATHER_FILES.items():
        df = snapshot.weather(kind, start, args.through)
        df.to_parquet(args.out / name, index=False)
        print(f"weather {kind}: {len(df)} rows")


if __name__ == "__main__":
    main()
