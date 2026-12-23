"""Health checks: one verdict on each part of the running system, as of its latest daily run.

Each check is healthy, needs a look (a person should read the details) or broken (a part
stopped doing its job), with a one-line detail and a link to the run or report behind it.
The Live system page on the docs site (grid_forecast.live_page) shows them. Nothing
notifies anyone: a person reads the verdicts.

The as-of date is the latest issue date in the prediction log.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path
from zoneinfo import ZoneInfo
from datetime import date, datetime, timedelta

import pandas as pd

from grid_forecast import batch, config, features, monitor, promote

HEALTHY, NEEDS_A_LOOK, BROKEN = "healthy", "needs a look", "broken"

# The limits, in days. docs/javascripts/live.js repeats the daily run's, to judge it when the page loads.
DAILY_RUN_LATE, DAILY_RUN_STOPPED = 2, 3  # how old the as-of date is when the daily run needs a look, and is broken
SCORING_DAYS = 3          # scoring is broken when no target day in this many before the as-of date is scored
RETRAINED_WITHIN = 8      # a pipeline run this recent is healthy: a weekly retrain, with one missed Monday
RETRAINING_STOPPED = 15   # no pipeline run in this many days is broken
AWAITING_TOO_LONG = 7     # a candidate awaiting approval longer than this needs a look


@dataclass(frozen=True)
class Check:
    name: str
    level: str   # HEALTHY, NEEDS_A_LOOK or BROKEN
    detail: str  # one line
    link: str = ""


def _names(items) -> str:
    return ", ".join(str(i) for i in items)


def forecast(log: pd.DataFrame, as_of: date) -> Check:
    """Whether every operator has a model forecast for every target hour of the latest target day:
    24 of them, or 23 or 25 on the days daylight saving time starts and ends."""
    latest = as_of + timedelta(days=1)
    named = f"target day {latest}, issued on {as_of}"
    rows = log.loc[(log["target_day"] == latest) & log["model_forecast"].notna()]
    if rows.empty:
        return Check("Forecast", BROKEN, f"No model forecast for {named}.")
    expected = features.target_hours(latest).groupby("operator")["hour"].apply(set)
    have = rows.groupby("operator")["hour"].apply(set)
    gaps = []
    for operator in [o.name for o in config.operators()]:
        missing = sorted(expected[operator] - have.get(operator, set()))
        if operator not in have:
            gaps.append(f"{operator} (none)")
        elif missing:
            gaps.append(f"{operator} (target hours {_names(missing)})")
    if gaps:
        return Check("Forecast", NEEDS_A_LOOK, f"Missing from {named}: {'; '.join(gaps)}.")
    return Check("Forecast", HEALTHY, f"Every operator has a model forecast for every target hour of {named}.")


def scoring(log: pd.DataFrame, as_of: date) -> Check:
    """Whether the previous target day, the last one over by the as-of date's issue time, has
    actuals for every operator. An operator's day is scored once any of its hours is."""
    previous = as_of - timedelta(days=1)
    if not (log["target_day"] <= previous).any():
        return Check("Actuals and scoring", HEALTHY, "No target day is over yet, so there's nothing to score.")
    scored = log.loc[log["actual"].notna()]
    done = set(scored.loc[scored["target_day"] == previous, "operator"])
    waiting = [o.name for o in config.operators() if o.name not in done]
    if not waiting:
        return Check("Actuals and scoring", HEALTHY, f"Target day {previous} is scored for every operator.")
    recent = scored["target_day"].between(as_of - timedelta(days=SCORING_DAYS), previous)
    if not recent.any():
        return Check("Actuals and scoring", BROKEN,
                     f"No target day has been scored in {SCORING_DAYS} days ({as_of - timedelta(days=SCORING_DAYS)} "
                     f"to {previous}).")
    return Check("Actuals and scoring", NEEDS_A_LOOK,
                 f"Target day {previous} isn't scored for {_names(waiting)}: EIA may be late, or the refresh failed.")


def accuracy(log: pd.DataFrame, as_of: date, window_days: int) -> Check:
    """Whether the served forecast's MAPE beats the naive forecast's for every gated operator, over
    the window_days target days before the as-of date (monitor.performance). Ungated operators are
    named but don't change the level, as in the promotion gate. Never broken."""
    name = f"Accuracy (last {window_days} days)"
    scores = monitor.performance(log, as_of, window_days)
    if scores.empty:
        return Check(name, NEEDS_A_LOOK, f"No forecast for the last {window_days} target days has been scored.")
    worse = scores.index[scores["served forecast"] >= scores["naive forecast"]]
    gated = {o.name: o.in_gate for o in config.operators()}
    counted = [o for o in worse if gated[o]]
    shown = [o for o in worse if not gated[o]]

    def compared(operators: list[str]) -> str:
        return "; ".join(f"{o} {scores.loc[o, 'served forecast']:.1f}% against {scores.loc[o, 'naive forecast']:.1f}%"
                         for o in operators)

    note = f" Worse than the naive forecast but not gated, so not counted: {compared(shown)}." if shown else ""
    if counted:
        return Check(name, NEEDS_A_LOOK,
                     f"The served forecast's MAPE doesn't beat the naive forecast's for {compared(counted)}.{note}")
    return Check(name, HEALTHY, f"The served forecast beats the naive forecast for every gated operator.{note}")


def read_drift_scores(state: Path) -> pd.DataFrame | None:
    """The daily job's drift scores (monitor.write_reports): input, score, threshold, drifted. None if
    it hasn't written any."""
    path = state / batch.REPORTS_DIR / monitor.DRIFT_SCORES_FILE
    return pd.read_csv(path) if path.exists() else None


def drift(state: Path) -> Check:
    """Whether any of the model's inputs drifted from the snapshot's holdout, by the daily job's
    drift scores. Never broken: drift is a reason to look, not a breakage."""
    scores = read_drift_scores(state)
    if scores is None:
        return Check("Data drift", NEEDS_A_LOOK, "The daily job hasn't written drift scores yet.")
    drifted = scores.loc[scores["drifted"].astype(bool), "input"].tolist()
    if drifted:
        return Check("Data drift", NEEDS_A_LOOK,
                     f"{len(drifted)} of {len(scores)} inputs drifted from the holdout: {_names(drifted)}.")
    return Check("Data drift", HEALTHY, f"None of the {len(scores)} inputs drifted from the holdout.")


def issue_day(when: datetime) -> date:
    return when.astimezone(ZoneInfo(features.ISSUE_TIME_ZONE)).date()


def retraining(state: Path, as_of: date) -> Check:
    """Whether scheduled retraining still runs, by when the registry's newest version was registered
    (each pipeline run registers one), and whether a candidate has waited too long for approval."""
    if not (state / "mlflow.db").exists():
        return Check("Retraining", BROKEN, "There's no registry, so the pipeline has never run here.")
    shown = promote.overview(state)
    if not shown.versions:
        return Check("Retraining", BROKEN, "The registry has no versions, so the pipeline has never run here.")
    newest = max(shown.versions.values(), key=lambda v: v.registered_at)
    ran = issue_day(newest.registered_at)
    since = (as_of - ran).days
    last = f"The last pipeline run was on {ran} (version {newest.version})"
    if since >= RETRAINING_STOPPED:
        return Check("Retraining", BROKEN, f"No pipeline run in {RETRAINING_STOPPED} days. {last}.")
    waited = [v for v in shown.awaiting if (as_of - issue_day(v.registered_at)).days > AWAITING_TOO_LONG]
    if waited:
        named = "; ".join(f"Version {v.version} has been awaiting approval since {issue_day(v.registered_at)}"
                          for v in waited)
        return Check("Retraining", NEEDS_A_LOOK,
                     f"{named}, more than {AWAITING_TOO_LONG} days. Version {shown.champion} is still champion.")
    if since > RETRAINED_WITHIN:
        return Check("Retraining", NEEDS_A_LOOK, f"No pipeline run in {RETRAINED_WITHIN} days. {last}.")
    return Check("Retraining", HEALTHY, f"{last}.")


def daily_run(as_of: date | None, today: date) -> Check:
    """Whether the daily job ran lately: healthy if the as-of date is at most a day old, needs a look
    at 2 days and broken after. The Live system page judges it again, by the reader's clock, when it
    loads (docs/javascripts/live.js), since a run that fails never rebuilds the page."""
    if as_of is None:
        return Check("Daily run", BROKEN, "The prediction log has no forecasts: the daily job has never run here.")
    old = (today - as_of).days
    level = HEALTHY if old < DAILY_RUN_LATE else NEEDS_A_LOOK if old < DAILY_RUN_STOPPED else BROKEN
    return Check("Daily run", level, f"The latest daily run was on {as_of}.")


def as_of(log: pd.DataFrame) -> date | None:
    """The latest issue date in the prediction log, or None if it's empty."""
    return None if log.empty else max(log["issued_on"])


def daily_runs() -> str:
    """The daily workflow's runs on GitHub, in the repository this runs in."""
    repository = os.environ.get("GITHUB_REPOSITORY", promote.REPOSITORY)
    return f"https://github.com/{repository}/actions/workflows/daily.yml"


def checks(state: Path, today: date | None = None, run_url: str | None = None,
           reports: str = str(batch.REPORTS_DIR)) -> list[Check]:
    """Every health check of the system whose state folder is state, as of its latest daily run.

    today is the date the daily run is judged against (default: today's issue date). run_url is the
    daily run the state came from; without it, checks link to the daily workflow's runs. reports is
    where the reports are, as a link from wherever the checks are shown.
    """
    log = batch.read_log(state)
    found_as_of = as_of(log)
    today = today or batch.issue_date()
    run = run_url or daily_runs()
    first = daily_run(found_as_of, today)
    if found_as_of is None:
        return [replace(first, link=run)]
    window_days = monitor.settings()["window_days"]
    return [
        replace(first, link=run),
        replace(forecast(log, found_as_of), link=run),
        replace(scoring(log, found_as_of), link=run),
        replace(accuracy(log, found_as_of, window_days), link=f"{reports}/performance.html"),
        replace(drift(state), link=f"{reports}/drift.html"),
        replace(retraining(state, found_as_of), link=daily_runs()),  # retraining runs on Mondays, not each run
    ]
