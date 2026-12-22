"""Level 2's approved promotion: a person moves the champion alias to a candidate.

    python -m grid_forecast.promote VERSION [--approver NAME]

Scheduled retraining (`pipeline --await-approval`) registers each candidate and tags it
with the promotion gate's decision, but leaves the champion alone. A person reads the
run, then approves a version here; on the live branch, through the promote workflow
(.github/workflows/promote.yml), which the app's Approvals page can dispatch (overview and
dispatch below). Only a version that passed the gate can be approved; approving an
earlier one rolls back. The gate's decision is the one made when the version was trained,
against the champion of that day, so a person approving an older version is choosing it
over the current champion without a fresh comparison. Each approval is a row in
approvals.csv in the state folder: the version, the one it replaced, who approved it and
when.
"""

from __future__ import annotations

import argparse
import io
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from grid_forecast import pipeline, registry

APPROVALS_FILE = Path("approvals.csv")
APPROVAL_COLUMNS = ["version", "replaced", "approver", "approved_at"]
TOKEN_ENV = "GRID_FORECAST_GITHUB_TOKEN"  # set it to approve through promote.yml from the app
REPOSITORY = "bradleyboehmke/grid-demand-forecasting"  # unless GITHUB_REPOSITORY names another


def read_approvals(state: Path) -> pd.DataFrame:
    path = state / APPROVALS_FILE
    if not path.exists():
        return pd.DataFrame(columns=APPROVAL_COLUMNS)
    log = pd.read_csv(path, dtype=str, keep_default_na=False)
    return log.replace({"replaced": {"": None}})


@dataclass(frozen=True)
class Version:
    """A registered version (a candidate when it was trained), as the run that trained it left it."""
    version: str
    registered_at: datetime
    passed: bool               # the promotion gate's decision
    reason: str                # and why
    gated_against: str | None  # the champion it was compared with, or None if there was none
    awaited_approval: bool     # passed, and scheduled retraining left it for a person to approve
    made_champion: bool        # the pipeline made it champion when it was trained, without an approval
    scores: pd.DataFrame       # holdout MAPE by operator: candidate, champion, naive and operator forecasts, in_gate
    checks: pd.DataFrame       # per gated operator: champion, candidate, limit, within limit; empty with no champion

    @property
    def against(self) -> str:
        return f"version {self.gated_against}" if self.gated_against else "no champion"


@dataclass(frozen=True)
class Overview:
    """What a person needs to approve a candidate: the champion, the candidates and the approvals so far."""
    champion: str | None
    champion_approval: dict | None  # its row of approvals.csv; None if it has none
    awaiting: list[Version]         # awaiting approval: passed the gate and never champion, newest first
    failed: list[Version]           # failed the gate, newest first; they can't be approved
    earlier_champions: list[str]    # approving one rolls back, newest first
    history: pd.DataFrame           # approvals.csv, newest first
    versions: dict[str, Version] = field(repr=False)

    def approvable(self) -> list[str]:
        """The versions a person can approve: those awaiting approval, then earlier champions."""
        return [v.version for v in self.awaiting] + self.earlier_champions

    def caution(self, version: str) -> str | None:
        """What to know before approving version, when its gate decision wasn't made against
        the current champion: an older candidate, or a rollback. None when it was."""
        found = self.versions.get(version)
        if found is None or self.champion is None or version == self.champion:
            return None
        if version in self.earlier_champions:
            return (f"Approving version {version} rolls back from version {self.champion}. Its gate decision "
                    f"was made against {found.against}, so it has never been compared with version {self.champion}.")
        if found.gated_against != self.champion:
            return (f"Version {version} was gated against {found.against}, not the current champion, version "
                    f"{self.champion}. Approving it chooses it over version {self.champion} without comparing "
                    "the two; check the runs in MLflow first.")
        return None


def _csv_table(text: str | None) -> pd.DataFrame:
    """A table the run logged as CSV text; empty if it logged none."""
    return pd.DataFrame() if text is None else pd.read_csv(io.StringIO(text), index_col=0)


def _version(client, found) -> Version:
    run = client.get_run(found.run_id)
    before = run.data.params.get("champion_before")  # MLflow keeps the param None as "None"
    return Version(
        version=str(found.version),
        registered_at=datetime.fromtimestamp(found.creation_timestamp / 1000, timezone.utc),
        passed=found.tags.get(registry.GATE_TAG) == "passed",
        reason=run.data.tags.get("gate.reason", ""),
        gated_against=None if before in (None, "None", "") else before,
        awaited_approval=run.data.tags.get("awaiting_approval") == "True",
        made_champion=run.data.tags.get("promoted") == "True",
        scores=_csv_table(registry.run_text(client, found.run_id, "evaluation/holdout_mape.csv")),
        checks=_csv_table(registry.run_text(client, found.run_id, "evaluation/gate_checks.csv")),
    )


def overview(state: Path) -> Overview:
    """The registry in state as the approvals page shows it: every version, sorted into the
    champion, candidates awaiting approval, candidates that failed the gate and earlier champions."""
    client = registry.connect(state)
    found = client.search_model_versions(f"name='{registry.MODEL_NAME}'")
    versions = {v.version: v for v in sorted((_version(client, f) for f in found), key=lambda v: -int(v.version))}
    history = read_approvals(state)
    current = registry.champion_version(client)
    ever = ({v.version for v in versions.values() if v.made_champion} | set(history["version"])
            | set(history["replaced"].dropna()) | {current})
    approvals = history.loc[history["version"] == current]
    return Overview(
        champion=current,
        champion_approval=approvals.iloc[-1].to_dict() if not approvals.empty else None,
        awaiting=[v for v in versions.values() if v.passed and v.awaited_approval and v.version not in ever],
        failed=[v for v in versions.values() if not v.passed],
        earlier_champions=[v for v in versions if v in ever and v != current],
        history=history.iloc[::-1].reset_index(drop=True),
        versions=versions,
    )


def _approvable(client, version: str) -> tuple[str, str | None]:
    """(version as the registry names it, the current champion); raises ValueError if it can't be approved."""
    if not str(version).strip().isdigit():
        raise ValueError(f"{version!r} is not a registry version number.")
    version = str(int(version))  # "07" names version 7
    try:
        passed = registry.passed_gate(client, version)
    except LookupError as e:
        raise ValueError(str(e)) from None
    if not passed:
        raise ValueError(f"Version {version} failed the promotion gate, so it can't be approved.")
    current = registry.champion_version(client)
    if current == version:
        raise ValueError(f"Version {version} is already champion.")
    return version, current


def dispatch(state: Path, version: str, token: str) -> str | None:
    """Ask GitHub to run promote.yml with version, which approves it on the live branch in
    the token owner's name. Returns the workflow run's page, if GitHub says.

    Checks version against the registry in state first, raising ValueError as approve does.
    Raises RuntimeError if GitHub can't be reached or refuses. The workflow checks the version
    again against `live`'s registry, and may still refuse it there. state isn't changed: pull `live` to see the approval.
    """
    version, _ = _approvable(registry.connect(state), version)
    repository = os.environ.get("GITHUB_REPOSITORY", REPOSITORY)
    try:
        response = requests.post(
            f"https://api.github.com/repos/{repository}/actions/workflows/promote.yml/dispatches",
            json={"ref": "main", "inputs": {"version": version}}, timeout=30,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"})
    except requests.RequestException as e:
        raise RuntimeError(f"Couldn't reach GitHub to run promote.yml: {e}") from None
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code not in (200, 204):
        raise RuntimeError(f"GitHub refused to run promote.yml ({response.status_code}): "
                           f"{body.get('message', 'no reason given')}")
    return body.get("html_url")


def approve(state: Path, version: str, approver: str = "", now: datetime | None = None) -> dict:
    """Make version champion and add it to approvals.csv; return that row.

    Raises ValueError if the version isn't a version number, isn't in the registry, failed
    the gate, or is champion already.
    """
    client = registry.connect(state)
    version, current = _approvable(client, version)
    registry.promote(client, version)
    entry = {"version": version, "replaced": current, "approver": approver,
             "approved_at": (now or datetime.now(timezone.utc)).isoformat()}
    log = pd.concat([read_approvals(state), pd.DataFrame([entry])], ignore_index=True)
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
