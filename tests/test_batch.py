"""Level 1's daily batch job: forecast the next target day with the champion, log it, score earlier days."""

from datetime import date, datetime, timezone

import mlflow
import pandas as pd
import pytest

from grid_forecast import batch, data, model, registry, validation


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
def three_days(state, snapshot_data):
    """The daily job run as of 2026-11-27, 11-28 and 11-29: forecasts for 11-28 to 11-30."""
    results = [batch.daily(date(2026, 11, d), state=state, loaded=snapshot_data, reports=False) for d in (27, 28, 29)]
    return results, batch.read_log(state)


def test_the_issue_time_falls_on_the_eastern_date():
    assert batch.issue_date(datetime(2026, 12, 16, 18, 0, tzinfo=timezone.utc)) == date(2026, 12, 16)
    assert batch.issue_date(datetime(2026, 12, 17, 3, 0, tzinfo=timezone.utc)) == date(2026, 12, 16)  # 22:00 ET


def test_each_run_forecasts_every_target_hour_of_the_next_day(three_days):
    results, log = three_days
    assert [r.target_day for r in results] == [date(2026, 11, 28), date(2026, 11, 29), date(2026, 11, 30)]
    day = log.loc[log["target_day"] == date(2026, 11, 30)]
    assert len(day) == 6 * 24
    assert set(day["model_version"]) == {"1"} and set(day["issued_on"]) == {date(2026, 11, 29)}
    assert day["model_forecast"].gt(0).all() and day["naive_forecast"].notna().all()


def test_the_served_forecast_is_the_model_forecast_until_a_review_overrides_it(three_days):
    _, log = three_days
    assert log["served_forecast"].equals(log["model_forecast"])


def test_yesterdays_forecast_is_scored_against_its_actuals(three_days, snapshot_data):
    _, log = three_days
    demand, _ = snapshot_data
    day = log.loc[log["target_day"] == date(2026, 11, 28)].merge(demand, on=["operator", "time_utc"])
    reported = day["demand"].notna()
    assert reported.mean() > 0.9
    assert day.loc[reported, "actual"].equals(day.loc[reported, "demand"])
    assert day.loc[reported, "operator_forecast_x"].equals(day.loc[reported, "operator_forecast_y"])
    assert set(day.loc[reported, "scored_on"]) == {date(2026, 11, 29)}


def test_a_day_isnt_scored_before_it_is_over(three_days):
    _, log = three_days
    assert log.loc[log["target_day"] == date(2026, 11, 30), "actual"].isna().all()
    assert log.loc[log["target_day"] == date(2026, 11, 30), "scored_on"].isna().all()


def test_a_target_day_is_forecast_once(state, three_days, snapshot_data):
    _, before = three_days
    again = batch.daily(date(2026, 11, 29), state=state, loaded=snapshot_data, reports=False)
    after = batch.read_log(state)
    assert again.already_forecast
    assert len(after) == len(before)
    pd.testing.assert_frame_equal(after, before)


def test_actuals_are_scored_once_and_later_revisions_dont_rescore():
    hour = pd.Timestamp("2026-11-28 07:00", tz="UTC")
    log = pd.DataFrame({"operator": ["PSCO"], "target_day": [date(2026, 11, 28)], "hour": [1], "time_utc": [hour],
                        "issued_on": [date(2026, 11, 27)], "model_version": ["1"], "model_forecast": [5000.0],
                        "served_forecast": [5000.0], "naive_forecast": [4900.0], "actual": [float("nan")],
                        "operator_forecast": [float("nan")], "scored_on": [None]})
    first = pd.DataFrame({"operator": ["PSCO"], "time_utc": [hour], "demand": [5100.0], "operator_forecast": [4000.0]})
    scored = batch.score(log, first, today=date(2026, 11, 29))
    revised = batch.score(scored, first.assign(demand=5300.0), today=date(2026, 11, 30))
    assert revised.loc[0, "actual"] == 5100.0 and revised.loc[0, "scored_on"] == date(2026, 11, 29)


def test_the_job_needs_a_champion(tmp_path, snapshot_data):
    with pytest.raises(RuntimeError, match="grid_forecast.pipeline"):
        batch.daily(date(2026, 11, 29), state=tmp_path, loaded=snapshot_data, reports=False)


def test_the_job_says_to_refresh_when_the_weather_forecast_is_missing(state, snapshot_data):
    with pytest.raises(ValueError, match="grid_forecast.refresh"):
        batch.daily(date(2027, 2, 28), state=state, loaded=snapshot_data, reports=False)


def test_the_command_forecasts_the_snapshots_last_day(tmp_path, state, capsys, monkeypatch):
    monkeypatch.setenv("GRID_FORECAST_STATE", str(state))
    batch.main(["--today", "2026-11-29", "--no-reports"])
    assert "target day 2026-11-30" in capsys.readouterr().out


def test_the_command_replays_each_day_since_a_date(tmp_path, state, capsys, monkeypatch):
    replay = tmp_path / "replay"
    replay.mkdir()
    for name in ("mlflow.db", "mlartifacts"):
        (replay / name).symlink_to(state / name)
    monkeypatch.setenv("GRID_FORECAST_STATE", str(replay))
    batch.main(["--since", "2026-11-27", "--today", "2026-11-29", "--no-reports"])
    log = batch.read_log(replay)
    assert sorted(set(log["target_day"])) == [date(2026, 11, 28), date(2026, 11, 29), date(2026, 11, 30)]
    assert "target day 2026-11-30" in capsys.readouterr().out


# ERCOT's hour 18 on 2026-11-28 (Central time ends it at 00:00 UTC): an actual for that target day,
# and the 48-hours-before lag of hour 18 on 2026-11-30.
BAD_HOUR = pd.Timestamp("2026-11-29 00:00", tz="UTC")


def with_bad_hour(loaded, when=BAD_HOUR):
    """(demand with one ERCOT hour given an extra digit, demand with that hour dropped), each with the weather."""
    demand, weather = loaded
    at = (demand["operator"] == "ERCOT") & (demand["time_utc"] == when)
    assert at.sum() == 1
    return (demand.assign(demand=demand["demand"].mask(at, demand["demand"] * 10)), weather), (demand.loc[~at], weather)


def sharing_registry(folder, state):
    """A state folder with state's registry and a prediction log of its own."""
    folder.mkdir()
    for name in ("mlflow.db", "mlartifacts"):
        (folder / name).symlink_to(state / name)
    return folder


def test_a_bad_hour_of_demand_doesnt_feed_the_forecast_but_is_scored_as_reported(tmp_path, state, snapshot_data):
    bad, dropped = with_bad_hour(snapshot_data)
    logs = {}
    for name, loaded in {"bad": bad, "dropped": dropped}.items():
        folder = sharing_registry(tmp_path / name, state)
        for today in (date(2026, 11, 27), date(2026, 11, 29)):
            batch.daily(today, state=folder, loaded=loaded, reports=False)
        logs[name] = batch.read_log(folder)
    forecasts = [c for c in batch.LOG_COLUMNS if c not in ("actual", "operator_forecast", "scored_on")]
    pd.testing.assert_frame_equal(logs["bad"][forecasts], logs["dropped"][forecasts])
    at = (logs["bad"]["operator"] == "ERCOT") & (logs["bad"]["time_utc"] == BAD_HOUR)
    reported = bad[0].loc[(bad[0]["operator"] == "ERCOT") & (bad[0]["time_utc"] == BAD_HOUR), "demand"].item()
    assert logs["bad"].loc[at, "actual"].item() == reported  # monitoring sees the bad hour
    assert logs["dropped"].loc[at, "actual"].isna().all()


def fetched_twice(loaded, day=date(2026, 11, 28)):
    """demand with one target day's rows appearing twice, as a refresh that fetched it twice leaves it."""
    demand, weather = loaded
    return pd.concat([demand, demand.loc[demand["target_day"] == day]], ignore_index=True), weather


def test_a_day_fetched_twice_stops_the_run_before_anything_is_logged(tmp_path, state, snapshot_data):
    folder = sharing_registry(tmp_path / "twice", state)
    with pytest.raises(validation.ValidationFailed, match="compound_columns_to_be_unique"):
        batch.daily(date(2026, 11, 29), state=folder, loaded=fetched_twice(snapshot_data), reports=False)
    assert batch.read_log(folder).empty
    assert validation.data_docs(folder).exists()


def test_the_command_fails_when_a_batch_rule_does(tmp_path, state, snapshot_data, capsys, monkeypatch):
    monkeypatch.setenv("GRID_FORECAST_STATE", str(sharing_registry(tmp_path / "twice", state)))
    monkeypatch.setattr(batch.data, "load", lambda live=False: fetched_twice(snapshot_data))
    with pytest.raises(SystemExit) as stopped:
        batch.main(["--today", "2026-11-29", "--no-reports"])
    assert stopped.value.code == 1
    assert "Nothing was forecast or scored" in capsys.readouterr().err


def test_the_run_reports_the_hours_raw_validation_kept_out_of_the_features(three_days):
    results, _ = three_days
    dropped = results[-1].dropped
    assert dropped.loc["SRP", "demand_off_operator_forecast"] > 0
    assert dropped.loc["NEVP", "demand_implausible"] > 0
    assert results[-1].data_docs.exists()


def test_the_naive_forecast_is_logged_from_demand_as_reported(tmp_path, state, snapshot_data):
    week_before = pd.Timestamp("2026-11-24 00:00", tz="UTC")  # ERCOT's hour 18, a week before 2026-11-30's
    bad, dropped = with_bad_hour(snapshot_data, week_before)
    logs = {}
    for name, loaded in {"bad": bad, "dropped": dropped}.items():
        folder = sharing_registry(tmp_path / name, state)
        batch.daily(date(2026, 11, 29), state=folder, loaded=loaded, reports=False)
        logs[name] = batch.read_log(folder)
    pd.testing.assert_series_equal(logs["bad"]["model_forecast"], logs["dropped"]["model_forecast"])
    at = (logs["bad"]["operator"] == "ERCOT") & (logs["bad"]["hour"] == 18)
    reported = bad[0].loc[(bad[0]["operator"] == "ERCOT") & (bad[0]["time_utc"] == week_before), "demand"].item()
    assert logs["bad"].loc[at, "naive_forecast"].item() == reported  # a yardstick, so not filtered
    assert logs["dropped"].loc[at, "naive_forecast"].isna().all()
