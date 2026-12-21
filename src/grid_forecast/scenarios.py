"""Failure scenarios for stages 2-5: ways to break the system on purpose, for labs.

    python -m grid_forecast.scenarios {invalid-data,gate-failure,api-schema-mismatch,drifted-batch,cold-snap}

| Stage | Scenario | What breaks |
|---|---|---|
| 2 Data | invalid-data | A refresh fetched a week twice; raw validation stops the training pipeline |
| 3 Model development | gate-failure | A candidate wins overall but makes NEVP worse; the promotion gate refuses it |
| 4 Deployment | api-schema-mismatch | A client posts the model's features; the API's schema refuses them |
| 5 Monitoring | drifted-batch | Cloud cover arrives as a fraction; the drift report flags it |
| 5 Monitoring | cold-snap | January 2025's arctic outbreak; the champion's errors about double for ERCOT and PJM |

Each scenario runs in a state folder of its own, scenarios/<name>/state/ in the repository
(or under the folder GRID_FORECAST_STATE names), emptied first, so it never touches the
registry or prediction log the rest of the system uses. What each one breaks, and where
to look, is in scenarios/<name>/README.md.
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import httpx
import mlflow
import pandas as pd
from fastapi.testclient import TestClient

from grid_forecast import api, batch, config, data, model, monitor, open_meteo, pipeline, registry, snapshot, validation

FOLDER = pipeline.ROOT / "scenarios"  # each scenario's README, and anything it reads
REFRESH_DAYS = 7  # invalid-data: the refresh fetched the snapshot's last week again
DRIFT_FROM = date(2026, 11, 16)  # drifted-batch: weather from here on reports cloud cover as a fraction
COLD_SNAP = (date(2025, 1, 6), date(2025, 1, 26))  # cold-snap: the issue dates replayed; the first is a Monday
CANDIDATE_CHANGE = {"objective": "regression_l1"}  # gate-failure: the candidate's one change to config/model.yaml


def level0_champion(state: Path) -> str:
    """Register the level-0 model file as champion of the registry in state, so a scenario needn't
    train one. Returns its version."""
    client = registry.connect(state)
    with mlflow.start_run(run_name="level-0 model as champion"):
        version = registry.register(model.load(model.MODEL_FILE))
    registry.promote(client, version)
    return version


# --- Stage 2: an invalid-data batch, caught by raw validation -------------------------

@dataclass
class InvalidData:
    error: str             # why the pipeline stopped, as it said
    checks: pd.DataFrame   # every raw validation check, and whether it passed
    data_docs: Path        # Great Expectations' report of the checks


def overlapping_refresh(folder: Path) -> Path:
    """Write a refresh into folder that fetched the snapshot's last week again, as data/live would
    hold it if the refresh had started a week early. Returns folder."""
    first = snapshot.END - timedelta(days=REFRESH_DAYS - 1)
    folder.mkdir(parents=True, exist_ok=True)
    demand = pd.read_parquet(snapshot.SNAPSHOT_DIR / snapshot.DEMAND_FILE)
    week = demand.loc[pd.to_datetime(demand["Data Date"], format="%m/%d/%Y").dt.date >= first]
    week.to_parquet(folder / snapshot.DEMAND_FILE, index=False)
    name = snapshot.WEATHER_FILES[open_meteo.FORECAST]
    weather = pd.read_parquet(snapshot.SNAPSHOT_DIR / name)
    weather.loc[weather["time_utc"] >= pd.Timestamp(first, tz="UTC")].to_parquet(folder / name, index=False)
    return folder


def invalid_data(state: Path) -> InvalidData:
    """Run the training pipeline on the snapshot plus an overlapping refresh. Raw validation's batch
    rules find every hour of the week twice and stop the run before anything trains."""
    refresh = overlapping_refresh(state / "refresh")
    try:
        pipeline.run(state=state, loaded=data.load(live=True, live_dir=refresh))
    except validation.ValidationFailed as e:
        return InvalidData(error=str(e), checks=e.checks, data_docs=validation.data_docs(state))
    raise RuntimeError("The pipeline ran to the end: raw validation didn't catch the overlapping refresh.")


# --- Stage 3: a candidate that wins overall but fails the promotion gate --------------

def gate_failure(state: Path) -> pipeline.Result:
    """Make the level-0 model champion, then run the training pipeline with one change to the model's
    settings: absolute error in place of squared error. The candidate's MAPE averaged over the gated
    operators beats the champion's, but NEVP's is more than 10% worse, so the gate refuses it."""
    level0_champion(state)
    settings = model.settings()
    return pipeline.run(state=state, model_settings={**settings, "params": {**settings["params"], **CANDIDATE_CHANGE}})


# --- Stage 4: an API request whose schema doesn't match the model's features ---------

SCHEMA_MISMATCH = "api-schema-mismatch"
MATCHED = {"operator": "ERCOT", "target_day": "2026-11-30", "hour": 18}  # what the API's schema asks for


def mismatched_request() -> dict:
    """The request a client sends when it calls the API as if it were the model: ERCOT's feature
    vector for target hour 18 on 2026-11-30, from scenarios/api-schema-mismatch/request.json."""
    return json.loads((FOLDER / SCHEMA_MISMATCH / "request.json").read_text())


def api_schema_mismatch(state: Path) -> tuple[httpx.Response, httpx.Response]:
    """Post the mismatched request to the API, then the request its schema asks for for the same
    target hour. Returns (refused, accepted): a 422 that names every field it didn't expect and the
    one it missed, then a forecast."""
    level0_champion(state)
    with TestClient(api.create_app(state=state)) as client:
        return client.post("/forecast", json=mismatched_request()), client.post("/forecast", json=MATCHED)


# --- Stage 5: a drifted batch ---------------------------------------------------------

@dataclass
class DriftedBatch:
    drift: pd.DataFrame        # each input's drift score, threshold and whether it drifted (monitor.drift_scores)
    performance: pd.DataFrame  # MAPE by operator over the window (monitor.performance)
    reports: dict[str, Path]   # the HTML reports the daily job wrote


def cloud_cover_as_fraction(weather: pd.DataFrame, since: date = DRIFT_FROM) -> pd.DataFrame:
    """Weather forecasts as a new weather source would send them from `since` (UTC): cloud cover as a
    fraction of the sky, 0 to 1, where Open-Meteo sends a percent. Raw validation's 0-100 range
    lets it through."""
    later = weather["time_utc"] >= pd.Timestamp(since, tz="UTC")
    return weather.assign(cloud_cover=weather["cloud_cover"].where(~later, weather["cloud_cover"] / 100))


def drifted_batch(state: Path) -> DriftedBatch:
    """Replay the daily job over the snapshot's last two weeks with the level-0 model as champion,
    on weather whose cloud cover arrives as a fraction from DRIFT_FROM. The drift report flags
    cloud cover, a column that never moves with the season; the forecasts barely change."""
    level0_champion(state)
    demand, weather = data.load()
    weather = cloud_cover_as_fraction(weather)
    today = snapshot.END - timedelta(days=1)  # the issue date that forecasts the snapshot's last day
    window = monitor.settings()["window_days"]
    days = batch.backfill(today - timedelta(days=window - 1), today, state=state, loaded=(demand, weather))
    log = batch.read_log(state)
    return DriftedBatch(drift=monitor.drift_scores(monitor.drift_report(log, demand, weather, today, window)),
                     performance=monitor.performance(log, today, window), reports=days[-1].reports)


# --- Stage 5: a performance-degradation batch: a cold snap ----------------------------

@dataclass
class ColdSnap:
    training: pipeline.Result  # the training run that made the champion, on the data before the cold snap
    daily: pd.DataFrame        # the model forecast's MAPE (%) by target day (rows) and operator (columns)
    performance: pd.DataFrame  # MAPE by operator over the last window_days scored target days
    reports: dict[str, Path]   # performance.html


def cold_snap(state: Path) -> ColdSnap:
    """Replay January 2025's arctic outbreak. The Monday retrain on COLD_SNAP's first issue date makes
    a champion from the data before it, which has seen no deep cold: the weather forecasts start in
    February 2024. Then the daily job runs each issue date through the second. Around 20-22 January
    the model forecast's error peaks at 26% for ERCOT and 22% for PJM, whose holdout MAPE was 4 and
    5%: a tree model can't forecast beyond the coldest days it trained on.

    It writes only the performance report: the drift report's reference, the snapshot's holdout,
    is almost two years later."""
    first, last = COLD_SNAP
    demand, weather = data.load()
    training = pipeline.run(state=state, loaded=(demand.loc[demand["target_day"] < first], weather))
    batch.backfill(first, last, state=state, loaded=(demand, weather), reports=False)
    log = batch.read_log(state)
    window = monitor.settings()["window_days"]
    reports = {"performance": state / batch.REPORTS_DIR / "performance.html"}
    reports["performance"].parent.mkdir(parents=True, exist_ok=True)
    monitor.performance_report(log, last, window).save_html(str(reports["performance"]))
    errors = monitor.daily_errors(log)
    daily = errors.loc[errors["forecast"] == "model forecast"].pivot(index="target_day", columns="operator", values="mape")
    return ColdSnap(training=training, daily=daily[[o.name for o in config.operators()]],
                    performance=monitor.performance(log, last, window), reports=reports)


# --- The command ----------------------------------------------------------------------

def _invalid_data(state: Path) -> str:
    broken = invalid_data(state)
    return (f"The training pipeline stopped at raw validation, before training:\n{broken.error}\n\n"
            f"Data Docs: {broken.data_docs}\nThe overlapping refresh: {state / 'refresh'}")


def _gate_failure(state: Path) -> str:
    result = gate_failure(state)
    return (f"Gate checks on the gated operators, holdout MAPE (%):\n{result.decision.checks.round(2).to_string()}\n\n"
            f"Gate: failed ({result.decision.reason}); version {result.champion_before} stays champion, "
            f"and candidate version {result.version} is registered but not promoted.\n"
            f"MLflow run {result.run_id}: uv run mlflow ui --backend-store-uri sqlite:///{state / 'mlflow.db'}")


def _api_schema_mismatch(state: Path) -> str:
    refused, accepted = api_schema_mismatch(state)
    problems = "\n".join(f"  {d['type']:>16}: {'.'.join(map(str, d['loc']))}" for d in refused.json()["detail"])
    return (f"POST /forecast with the model's features ({FOLDER / SCHEMA_MISMATCH / 'request.json'}):\n"
            f"{refused.status_code}\n{problems}\n\n"
            f"POST /forecast with {json.dumps(MATCHED)}:\n{accepted.status_code} {json.dumps(accepted.json())}\n\n"
            f"State folder: {state}")


def _drifted_batch(state: Path) -> str:
    drifted = drifted_batch(state)
    drifted = drifted.drift["drifted"]
    return (f"Drift in the model's inputs, last {monitor.settings()['window_days']} target days against the holdout:\n"
            f"{drifted.drift.round(3).to_string()}\n\n{drifted.sum()} of {len(drifted)} columns drifted.\n\n"
            f"Model forecast MAPE (%) over the same days:\n{drifted.performance['model forecast'].round(2).to_string()}"
            "\n\n" + "\n".join(f"{name} report: {path}" for name, path in drifted.reports.items()))


def _cold_snap(state: Path) -> str:
    snap = cold_snap(state)
    scores = pd.DataFrame({"when judged": snap.training.scores["candidate"],
                           "last two weeks": snap.performance["model forecast"],
                           "operator forecast, last two weeks": snap.performance["operator forecast"]})
    return (f"Model forecast MAPE (%) by target day:\n{snap.daily.round(1).to_string()}\n\n"
            f"The champion's MAPE (%) on its holdout, and over the last two weeks:\n{scores.round(1).to_string()}\n\n"
            f"performance report: {snap.reports['performance']}\n"
            f"The prediction log, in the app: GRID_FORECAST_STATE={state} uv run streamlit run app/streamlit_app.py")


SCENARIOS: dict[str, Callable[[Path], str]] = {
    "invalid-data": _invalid_data,
    "gate-failure": _gate_failure,
    SCHEMA_MISMATCH: _api_schema_mismatch,
    "drifted-batch": _drifted_batch,
    "cold-snap": _cold_snap,
}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scenario", choices=list(SCENARIOS))
    args = parser.parse_args(argv)
    state = pipeline.state_dir() / "scenarios" / args.scenario / "state"
    shutil.rmtree(state, ignore_errors=True)
    state.mkdir(parents=True)
    print(SCENARIOS[args.scenario](state))
    print(f"\nWhat this shows, and where to look: {FOLDER / args.scenario / 'README.md'}")


if __name__ == "__main__":
    main()
