"""Level 2's approved promotion: a person moves the champion alias to a candidate.

    python -m grid_forecast.promote VERSION [--approver NAME]

Scheduled retraining (`pipeline --await-approval`) registers each candidate and tags it
with the promotion gate's decision, but leaves the champion alone. A person reads the
run, then approves a version here; on the live branch, through the promote workflow
(.github/workflows/promote.yml). Only a version that passed the gate can be approved;
approving an earlier one rolls back. Each approval is a row in approvals.csv in the
state folder: the version, the one it replaced, who approved it and when.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from mlflow.exceptions import MlflowException

from grid_forecast import pipeline, registry

APPROVALS_FILE = Path("approvals.csv")
APPROVAL_COLUMNS = ["version", "replaced", "approver", "approved_at"]


def approvals(state: Path) -> pd.DataFrame:
    path = state / APPROVALS_FILE
    if not path.exists():
        return pd.DataFrame(columns=APPROVAL_COLUMNS)
    log = pd.read_csv(path, dtype=str, keep_default_na=False)
    return log.replace({"replaced": {"": None}})


def approve(state: Path, version: str, approver: str = "", now: datetime | None = None) -> dict:
    """Make version champion and add it to approvals.csv; return that row.

    Raises ValueError if the version isn't in the registry, failed the gate, or is champion already.
    """
    client = registry.connect(state)
    try:
        found = client.get_model_version(registry.MODEL_NAME, version)
    except MlflowException:
        raise ValueError(f"Version {version} is not in the registry.") from None
    if found.tags.get(registry.GATE_TAG) != "passed":
        raise ValueError(f"Version {version} failed the promotion gate, so it can't be approved.")
    current = registry.champion_version(client)
    if current == str(version):
        raise ValueError(f"Version {version} is already champion.")
    registry.promote(client, version)
    entry = {"version": str(version), "replaced": current, "approver": approver,
             "approved_at": (now or datetime.now(timezone.utc)).isoformat()}
    log = pd.concat([approvals(state), pd.DataFrame([entry])], ignore_index=True)
    log.to_csv(state / APPROVALS_FILE, index=False)
    return entry


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version", help="the registry version to make champion; it must have passed the gate")
    parser.add_argument("--approver", default="", help="who approved it, for approvals.csv")
    args = parser.parse_args(argv)
    state = pipeline.state_dir()
    try:
        entry = approve(state, args.version, approver=args.approver)
    except ValueError as e:
        raise SystemExit(str(e)) from None
    before = f"replacing version {entry['replaced']}" if entry["replaced"] else "the first champion"
    print(f"Version {entry['version']} is now champion, {before}. Approved by {entry['approver'] or 'no one named'}.")


if __name__ == "__main__":
    main()
