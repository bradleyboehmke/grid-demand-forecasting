"""The docs site's Live system page: the running system's health checks, forecasts, errors, drift and retraining.

    python -m grid_forecast.live_page [--state LIVE] [--docs docs] [--run-url URL]

The docs workflow (.github/workflows/docs.yml) checks out the `live` branch, runs this into
docs/ and builds the site, after each successful daily run and approval and on every push to
`main`. It writes docs/live.md, and copies of the two Evidently reports into docs/live/, all
ignored by git. With no state folder (a copy of the template with no `live` branch yet), the
page says how to start one.

The page is read-only: reviewing forecasts and approving candidates stay in the app and the
promote workflow. Its daily-run check is judged again when the page loads
(docs/javascripts/live.js), so a schedule that stopped shows even though nothing rebuilt it.
"""

from __future__ import annotations

import argparse
import shutil
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from grid_forecast import batch, charts, config, evaluate, health, monitor, promote

PAGE = Path("live.md")       # under docs/
REPORTS = Path("live")       # under docs/: the copied reports
REPORT_NAMES = ("drift", "performance")  # each <name>.html, in the state folder's reports/
RECENT_DAYS = 7              # target days drawn in the forecast chart, through the latest
ICONS = {health.HEALTHY: "✅", health.NEEDS_A_LOOK: "⚠️", health.BROKEN: "❌"}
GLOSSARY = {  # a term's section of the glossary page
    "champion": "glossary.md#models", "candidate": "glossary.md#models", "promotion gate": "glossary.md#models",
    "awaiting approval": "glossary.md#models", "gated operators": "glossary.md#models",
    "served forecast": "glossary.md#forecasts-and-their-yardsticks",
    "model forecast": "glossary.md#forecasts-and-their-yardsticks",
    "naive forecast": "glossary.md#forecasts-and-their-yardsticks",
    "operator forecast": "glossary.md#forecasts-and-their-yardsticks",
    "yardsticks": "glossary.md#forecasts-and-their-yardsticks", "actuals": "glossary.md#forecasts-and-their-yardsticks",
    "target day": "glossary.md#who-and-when", "issue time": "glossary.md#who-and-when",
    "prediction log": "glossary.md#data", "health check": "glossary.md#monitoring",
}

NO_LIVE = """# Live system

This page shows the running system: its health checks, forecasts, errors, drift and retraining, as of
its latest daily run. It's built from the `live` branch, where the daily forecast workflow keeps the
system's state. This repository has no `live` branch yet, so there's nothing to show.

To start one in a copy made from the template:

1. In [`.github/workflows/daily.yml`](../.github/workflows/daily.yml), change the repository name in the
   `if:` line to your copy's. Do the same in [`docs.yml`](../.github/workflows/docs.yml), which builds
   this site, and [`promote.yml`](../.github/workflows/promote.yml).
2. Run the daily workflow by hand: Actions > Daily forecast > Run workflow. Its first run trains the
   first champion, forecasts the next target day and starts the `live` branch.
3. Once it succeeds, the docs workflow rebuilds this page from `live`.

The design document says why the system keeps its state on a branch: [The `live` branch](design.md#the-live-branch).
"""


def term(name: str, shown: str | None = None) -> str:
    """name linked to its glossary section."""
    return f"[{shown or name}]({GLOSSARY[name]})"


def _cell(value) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def table(frame: pd.DataFrame, index: str, digits: int = 2) -> str:
    """frame as a Markdown table, its index the first column, numbers to digits decimals."""
    def shown(v):
        if isinstance(v, (bool, np.bool_)):
            return "yes" if v else "no"
        if isinstance(v, float):
            return "" if pd.isna(v) else f"{v:,.{digits}f}"
        return _cell(v)

    lines = ["| " + " | ".join([index, *map(_cell, frame.columns)]) + " |",
             "|" + "---|" * (len(frame.columns) + 1)]
    for key, *values in frame.itertuples():  # unlike iterrows, keeps each column's type
        lines.append("| " + " | ".join([_cell(key), *map(shown, values)]) + " |")
    return "\n".join(lines)


def _labelled(operators) -> list[str]:
    gated = {o.name: o.in_gate for o in config.operators()}
    return [o if gated.get(o, True) else f"{o} (not gated)" for o in operators]


def _html(figure: go.Figure, first: bool) -> str:
    """The figure as a block of HTML for a Markdown page: Plotly from its CDN, loaded once. No blank
    lines, which would end Markdown's raw HTML block."""
    html = figure.to_html(full_html=False, include_plotlyjs="cdn" if first else False,
                          config={"responsive": True, "displaylogo": False})
    return "\n".join(line for line in html.splitlines() if line.strip())


# The sections

def health_checks(found: list[health.Check], as_of: date) -> str:
    rows = []
    for check in found:
        icon, detail = ICONS[check.level], _cell(check.detail)
        if check.name == "Daily run":  # judged again by the reader's clock (docs/javascripts/live.js)
            icon = f'<span class="live-daily-run" data-as-of="{as_of}">{icon}</span>'
            detail = f'<span class="live-daily-run-detail">{detail}</span>'
        rows.append(f"| {icon} | [{check.name}]({check.link}) | {detail} |")
    return "\n".join([
        "## Health checks", "",
        f"Each {term('health check')} gives one part of the running system a verdict: ✅ healthy, ⚠️ needs a look "
        "(read the details), or ❌ broken (that part stopped doing its job). Each links to the run or report "
        "behind it.", "",
        "| | Check | Detail |", "|---|---|---|", *rows])


def forecasts(log: pd.DataFrame, as_of: date) -> str:
    latest = as_of + timedelta(days=1)
    first = latest - timedelta(days=RECENT_DAYS - 1)
    recent = log.loc[log["target_day"].between(first, latest)]
    operators = config.operators()
    figure = make_subplots(rows=3, cols=2, subplot_titles=[o.name for o in operators], vertical_spacing=0.08)
    overridden = (recent["model_forecast"] != recent["served_forecast"]) & recent["served_forecast"].notna()
    lines = {"actuals": ("actual", charts.ACTUALS_COLOR),
             "served forecast": ("served_forecast", charts.FORECAST_COLORS["served forecast"]),
             "naive forecast": ("naive_forecast", charts.FORECAST_COLORS["naive forecast"]),
             "operator forecast": ("operator_forecast", charts.FORECAST_COLORS["operator forecast"])}
    if overridden.any():
        lines["model forecast"] = ("model_forecast", charts.FORECAST_COLORS["model forecast"])
    for n, operator in enumerate(operators):
        rows = recent.loc[recent["operator"] == operator.name].sort_values("time_utc")
        local = rows["time_utc"].dt.tz_convert(ZoneInfo(operator.timezone)).dt.tz_localize(None)
        for name, (column, color) in lines.items():
            values = rows[column].where(overridden.loc[rows.index]) if name == "model forecast" else rows[column]
            figure.add_trace(go.Scatter(
                x=local, y=values, name=name, legendgroup=name, showlegend=n == 0, mode="lines",
                line={"color": color, "width": 2 if name in ("actuals", "served forecast") else 1.3,
                      "dash": "dot" if name in ("naive forecast", "operator forecast") else "solid"},
                hovertemplate="%{y:,.0f} MW"), row=n // 2 + 1, col=n % 2 + 1)
    figure.update_layout(template=charts.TEMPLATE, height=820, hovermode="x unified",
                         legend={"orientation": "h", "y": -0.06}, margin={"t": 40, "l": 50, "r": 10, "b": 40})
    figure.update_yaxes(title_text="MW", col=1)
    model_note = ("The model forecast is drawn too, where an override made it differ from the served forecast."
                  if overridden.any() else
                  f"No review overrode a forecast in these days, so the {term('model forecast')} is the served "
                  "forecast and isn't drawn apart.")
    return "\n".join([
        "## Forecasts", "",
        f"Each day at the {term('issue time')}, the {term('champion')} forecasts every hour of the next "
        f"{term('target day')}. The chart shows the {term('served forecast')} against the {term('yardsticks')} "
        f"(the {term('naive forecast')} and the {term('operator forecast')}) and, once they arrive, the "
        f"{term('actuals')}. {model_note}", "",
        f"The latest target day is **{latest}**, issued on {as_of}. The chart shows the target days from "
        f"{first} to {latest}, each in the operator's local time. Hover over it to read the values.", "",
        _html(figure, first=True)])


def errors(log: pd.DataFrame, as_of: date, window_days: int) -> str:
    scores = monitor.performance(log, as_of, window_days)
    intro = (f"How far off each forecast was, as MAPE (mean absolute percentage error) by operator over the last "
             f"{window_days} target days scored, the same table as the app's Monitoring page. Lower is better.")
    if scores.empty:
        return "\n".join(["## Errors", "", intro, "", f"No forecast in the last {window_days} target days is scored yet."])
    scores.index = _labelled(scores.index)
    scores = scores.astype({"days": int, "hours": int})
    return "\n".join(["## Errors", "", intro, "",
                      table(scores.rename(columns={"days": "target days"}), "Operator")])


def _report_link(name: str, shown: str, copied: set[str]) -> str:
    if name not in copied:
        return "The daily job hasn't written the full report yet."
    return f"Full report: [{shown}]({REPORTS}/{name}.html), a large page."


def data_drift(scores: pd.DataFrame | None, copied: set[str]) -> str:
    intro = ("Whether the model's inputs (the weather forecasts and lagged demand) have moved away from those of "
             "the snapshot's holdout, the six weeks the first champion was judged on. Drift is a reason to look, "
             "not a failure: the seasons move the weather on their own.")
    link = _report_link("drift", "Evidently's drift report", copied)
    if scores is None:
        return "\n".join(["## Data drift", "", intro, "", "The daily job hasn't written drift scores yet.", "", link])
    shown = scores.set_index("input")[["score", "threshold", "drifted"]].astype({"drifted": bool})
    drifted = shown.index[shown["drifted"]].tolist()
    said = (f"{len(drifted)} of {len(shown)} inputs drifted: {', '.join(drifted)}." if drifted
            else f"None of the {len(shown)} inputs drifted.")
    return "\n".join(["## Data drift", "", f"{intro} {said}", "", table(shown, "Input", digits=3), "", link])


def performance(log: pd.DataFrame, as_of: date, window_days: int, copied: set[str]) -> str:
    rows = monitor.scored(log, as_of, window_days).rename(columns=monitor.BY_COLUMN)
    gated = [o.name for o in config.operators() if o.in_gate]
    intro = (f"How the forecasts scored over the last {window_days} target days, on the "
             f"{term('gated operators')}' hours that every forecast could be scored on.")
    link = _report_link("performance", "Evidently's performance report", copied)
    rows = rows.loc[rows["operator"].astype(str).isin(gated)]
    hourly = evaluate.percentage_errors(rows, list(monitor.FORECASTS), actual="actual")
    if hourly.empty:
        return "\n".join(["## Performance", "", intro, "", "Nothing in the window is scored yet.", "", link])
    by_operator = monitor.performance(log, as_of, window_days).loc[lambda s: s.index.isin(gated)]
    beats = {y: int((by_operator["served forecast"] < by_operator[y]).sum())
             for y in ("naive forecast", "operator forecast")}
    summary = pd.DataFrame({"MAPE (%)": hourly.mean()})
    days = rows.loc[hourly.index, "target_day"].nunique()
    said = (f"{len(hourly):,} hours over {days} target days were scored. The served forecast beat the naive "
            f"forecast for {beats['naive forecast']} of {len(by_operator)} gated operators, and the operator "
            f"forecast for {beats['operator forecast']}.")
    return "\n".join(["## Performance", "", f"{intro} {said}", "", table(summary, "Forecast"), "", link])


def retraining(state: Path) -> str:
    intro = (f"Each Monday the pipeline trains a {term('candidate')} and the {term('promotion gate')} compares it "
             f"with the {term('champion')} on the latest six weeks. A candidate that passes is "
             f"{term('awaiting approval')} until a person approves it; until then the champion keeps forecasting.")
    if not (state / "mlflow.db").exists():
        return "\n".join(["## Retraining", "", intro, "", "There's no registry yet."])
    shown = promote.overview(state)
    if not shown.versions:
        return "\n".join(["## Retraining", "", intro, "", "The registry has no versions yet."])
    champion = shown.versions.get(shown.champion)
    if shown.champion_approval:
        a = shown.champion_approval
        since = (f"approved by {a['approver'] or 'no one named'} on {a['approved_at'][:10]}, replacing version "
                 f"{a['replaced']}" if a["replaced"] else f"approved by {a['approver'] or 'no one named'} on "
                 f"{a['approved_at'][:10]}")
    elif champion is not None:
        since = f"the first champion, made without approval when it was trained on {health.issue_day(champion.registered_at)}"
    else:
        since = "with no champion"
    out = ["## Retraining", "", intro, "",
           f"**Champion:** version {shown.champion}, {since}." if shown.champion else "**Champion:** none yet."]

    latest = shown.versions[max(shown.versions, key=int)]
    scores = latest.scores
    if not scores.empty:
        columns = {"candidate": f"version {latest.version}"}
        if "champion" in scores.columns:
            columns["champion"] = f"champion then (version {latest.gated_against})"
        columns |= {"naive forecast": "naive forecast", "operator forecast": "operator forecast"}
        held = scores[list(columns)].rename(columns=columns)
        held.index = _labelled(held.index)
        verdict = "passed" if latest.passed else "failed"
        gate = (f"The gate {verdict} it against version {latest.gated_against}: {latest.reason}." if latest.gated_against
                else f"The gate {verdict} it, as there was no champion yet.")
        out += ["", f"**Latest candidate:** version {latest.version}, trained on {health.issue_day(latest.registered_at)}. {gate} "
                    "Holdout MAPE (%) by operator:", "", table(held, "Operator")]

    if shown.awaiting:
        out += ["", "**Awaiting approval:**", ""] + [
            f"- Version {v.version}, trained on {health.issue_day(v.registered_at)}, gated against {v.against}: {v.reason}."
            for v in shown.awaiting]
        out += ["", "To approve one, run the promote workflow (Actions > Promote a candidate), or use the app's "
                    "Approvals page."]
    else:
        out += ["", "**Awaiting approval:** none."]

    if shown.history.empty:
        out += ["", "**Approval history:** no approvals yet."]
    else:
        history = shown.history.assign(replaced=shown.history["replaced"].fillna("none"),
                                       approved_at=shown.history["approved_at"].str[:10]).set_index("version")
        out += ["", "**Approval history**, newest first:", "",
                table(history.rename(columns={"approved_at": "approved on"}), "Version")]
    return "\n".join(out)


def page(state: Path, run_url: str | None = None, today: date | None = None,
         copied: set[str] = frozenset(REPORT_NAMES)) -> str:
    """The Live system page's Markdown, from the state folder state. copied names the reports copied
    beside it; a check whose report wasn't links to the run instead."""
    log = batch.read_log(state)
    as_of = health.as_of(log)
    run = run_url or health.daily_runs()
    missing = {f"{REPORTS}/{name}.html" for name in REPORT_NAMES if name not in copied}
    found = [replace(c, link=run) if c.link in missing else c
             for c in health.checks(state, today=today, run_url=run_url, reports=str(REPORTS))]
    head = ["# Live system", "",
            '<div class="admonition warning live-stale" hidden><p class="admonition-title">'
            'Out of date</p><p class="live-stale-detail"></p></div>', ""]
    if as_of is None:
        return "\n".join([*head, "The prediction log on `live` has no forecasts yet.", "",
                          health_checks(found, today or batch.issue_date()), ""])
    window_days = monitor.settings()["window_days"]
    about = (f"The running system, as of the [daily run of {as_of}]({run}): it forecasts each operator's demand "
             f"once a day, scores each forecast once the actuals arrive and retrains weekly, all on GitHub Actions. "
             f"This page is rebuilt from the `live` branch after each daily run and each approval. It's read-only: "
             f"reviewing forecasts and approving candidates happen in the app and the promote workflow.")
    return "\n\n".join([
        "\n".join(head) + about,
        health_checks(found, as_of),
        forecasts(log, as_of),
        errors(log, as_of, window_days),
        data_drift(health.read_drift_scores(state), copied),
        performance(log, as_of, window_days, copied),
        retraining(state),
    ]) + "\n"


def write(docs: Path, state: Path | None = None, run_url: str | None = None, today: date | None = None) -> Path:
    """Write the Live system page into docs (docs/live.md and the reports in docs/live/); return its path.

    state is a checkout of `live`, or None when there's no `live` branch. run_url is the daily run (or
    approval) that triggered the build; without it, the page links to the daily workflow's runs.
    today is the date the daily run is judged against when the page is built (default: today's issue date).
    """
    reports = docs / REPORTS
    shutil.rmtree(reports, ignore_errors=True)
    path = docs / PAGE
    path.parent.mkdir(parents=True, exist_ok=True)
    if state is None:
        path.write_text(NO_LIVE)
        return path
    reports.mkdir()
    copied = set()
    for name in REPORT_NAMES:  # the performance report is written once a forecast is scored
        if (state / batch.REPORTS_DIR / f"{name}.html").exists():
            shutil.copyfile(state / batch.REPORTS_DIR / f"{name}.html", reports / f"{name}.html")
            copied.add(name)
    path.write_text(page(state, run_url, today, copied))
    return path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--state", type=Path, default=None, help="a checkout of the live branch; omit if there is none")
    parser.add_argument("--docs", type=Path, default=config.CONFIG_DIR.parent / "docs", help="the site's docs folder")
    parser.add_argument("--run-url", default=None, help="the workflow run that triggered the build")
    args = parser.parse_args(argv)
    print(f"Wrote {write(args.docs, args.state, args.run_url or None)}")


if __name__ == "__main__":
    main()
