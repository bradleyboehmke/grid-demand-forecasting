"""The FastAPI service: the champion's model forecast for one operator's target hour, on request."""

from datetime import date

import mlflow
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from grid_forecast import api, batch, data, model, registry, validation


@pytest.fixture(scope="module")
def snapshot_data():
    return data.load()


@pytest.fixture(scope="module")
def state(tmp_path_factory):
    """A registry whose champion is the level-0 model file, so no test has to train one."""
    state = tmp_path_factory.mktemp("state")
    client = registry.connect(state)
    with mlflow.start_run():
        version = registry.register(model.load(model.MODEL_FILE))
    registry.promote(client, version)
    return state


@pytest.fixture(scope="module")
def client(state, snapshot_data):
    with TestClient(api.create_app(state=state, loaded=snapshot_data)) as client:
        yield client


def test_it_forecasts_one_target_hour_as_the_daily_job_does(client, state, snapshot_data):
    response = client.post("/forecast", json={"operator": "ERCOT", "target_day": "2026-11-30", "hour": 18})
    assert response.status_code == 200, response.text
    body = response.json()
    day = batch.daily(date(2026, 11, 29), state=state, loaded=snapshot_data, reports=False).forecast
    expected = day.loc[(day["operator"] == "ERCOT") & (day["hour"] == 18)].iloc[0]
    assert body["operator"] == "ERCOT" and body["target_day"] == "2026-11-30" and body["hour"] == 18
    assert body["model_version"] == "1"
    assert body["model_forecast"] == pytest.approx(expected["model_forecast"])
    assert body["naive_forecast"] == pytest.approx(expected["naive_forecast"])
    assert body["time_utc"] == "2026-12-01T00:00:00Z"  # 18:00 Central ends at midnight UTC


def test_health_names_the_champion_version(client):
    assert client.get("/health").json() == {"status": "ok", "model_version": "1"}


def test_an_unknown_operator_is_refused_by_the_schema(client):
    response = client.post("/forecast", json={"operator": "LADWP", "target_day": "2026-11-30", "hour": 18})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "operator"]


def test_a_request_shaped_like_the_models_features_is_refused(client):
    # The schema takes an operator and a target hour; the service builds the features itself.
    response = client.post("/forecast", json={"operator": "ERCOT", "hour": 18, "temperature_2m": 55.0,
                                              "demand_48h_before": 41000.0})
    assert response.status_code == 422
    problems = {tuple(d["loc"]): d["type"] for d in response.json()["detail"]}
    assert problems[("body", "target_day")] == "missing"
    assert problems[("body", "temperature_2m")] == "extra_forbidden"


@pytest.mark.parametrize("hour", [0, 26])
def test_target_hours_run_from_1_to_25(client, hour):
    response = client.post("/forecast", json={"operator": "PJM", "target_day": "2026-11-30", "hour": hour})
    assert response.status_code == 422


def test_hour_25_exists_only_on_the_day_daylight_saving_time_ends(client):
    ended = client.post("/forecast", json={"operator": "PJM", "target_day": "2026-11-01", "hour": 25})
    assert ended.status_code == 200, ended.text
    ordinary = client.post("/forecast", json={"operator": "PJM", "target_day": "2026-11-30", "hour": 25})
    assert ordinary.status_code == 422
    assert "has 24 target hours" in ordinary.json()["detail"]


def test_a_day_without_a_weather_forecast_says_to_refresh(client):
    response = client.post("/forecast", json={"operator": "CAISO", "target_day": "2027-02-28", "hour": 9})
    assert response.status_code == 404
    assert "grid_forecast.refresh" in response.json()["detail"]


def test_the_service_needs_a_champion(tmp_path, snapshot_data):
    with pytest.raises(RuntimeError, match="grid_forecast.pipeline"):
        with TestClient(api.create_app(state=tmp_path, loaded=snapshot_data)):
            pass


def test_the_docs_list_the_forecast_endpoint(client):
    assert client.get("/docs").status_code == 200
    assert "/forecast" in client.get("/openapi.json").json()["paths"]


def test_a_bad_hour_of_demand_doesnt_change_the_forecast(state, snapshot_data):
    demand, weather = snapshot_data
    lag = (demand["operator"] == "ERCOT") & (demand["time_utc"] == pd.Timestamp("2026-11-29 00:00", tz="UTC"))
    assert lag.sum() == 1  # 48 hours before ERCOT's hour 18 on 2026-11-30
    request = {"operator": "ERCOT", "target_day": "2026-11-30", "hour": 18}
    answers = {}
    for name, loaded in {"bad": (demand.assign(demand=demand["demand"].mask(lag, demand["demand"] * 10)), weather),
                         "dropped": (demand.loc[~lag], weather)}.items():
        with TestClient(api.create_app(state=state, loaded=loaded)) as client:
            answers[name] = client.post("/forecast", json=request).json()
    assert answers["bad"] == answers["dropped"]


def test_the_service_wont_start_on_data_that_fails_a_batch_rule(state, snapshot_data):
    demand, weather = snapshot_data
    twice = pd.concat([demand, demand.loc[demand["target_day"] == date(2026, 11, 28)]], ignore_index=True)
    with pytest.raises(validation.ValidationFailed):
        with TestClient(api.create_app(state=state, loaded=(twice, weather))):
            pass


def test_the_naive_forecast_comes_from_demand_as_reported(state, snapshot_data):
    demand, weather = snapshot_data
    week_before = (demand["operator"] == "ERCOT") & (demand["time_utc"] == pd.Timestamp("2026-11-24 00:00", tz="UTC"))
    spiked = demand.assign(demand=demand["demand"].mask(week_before, demand["demand"] * 10))
    request = {"operator": "ERCOT", "target_day": "2026-11-30", "hour": 18}
    answers = {}
    for name, loaded in {"spiked": (spiked, weather), "dropped": (demand.loc[~week_before], weather)}.items():
        with TestClient(api.create_app(state=state, loaded=loaded)) as client:
            answers[name] = client.post("/forecast", json=request).json()
    assert answers["spiked"]["model_forecast"] == answers["dropped"]["model_forecast"]
    assert answers["spiked"]["naive_forecast"] == spiked.loc[week_before, "demand"].item()
    assert answers["dropped"]["naive_forecast"] is None
