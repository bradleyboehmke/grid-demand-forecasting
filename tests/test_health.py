"""Health checks: one verdict per part of the running system, read from a state folder like `live`.

Each prediction log is built by hand: the operators, target days and scores are chosen to
reach each level.
"""

from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from grid_forecast import batch, health, promote
from hand_made import AS_OF, LATEST, OPERATORS, day, every_operator, log


# Forecast: the latest target day

def test_forecast_is_healthy_when_every_operator_has_every_target_hour_of_the_latest_target_day():
    found = health.forecast(log(*every_operator(LATEST)), AS_OF)
    assert found.level == health.HEALTHY
    assert "2027-01-14" in found.detail and "2027-01-13" in found.detail


def test_forecast_needs_a_look_and_names_the_operators_and_target_hours_missing():
    pjm_short = day("PJM", LATEST).query("hour not in (3, 4)")
    rows = [d for d in every_operator(LATEST) if d["operator"].iloc[0] not in ("PJM", "CAISO")]
    found = health.forecast(log(*rows, pjm_short), AS_OF)
    assert found.level == health.NEEDS_A_LOOK
    assert "PJM (target hours 3, 4)" in found.detail and "CAISO (none)" in found.detail
    assert "ERCOT" not in found.detail


def test_forecast_is_broken_with_none_for_the_latest_target_day():
    found = health.forecast(log(*every_operator(AS_OF)), AS_OF)  # only the day before
    assert found.level == health.BROKEN
    assert "2027-01-14" in found.detail


@pytest.mark.parametrize("target_day, hours", [(date(2027, 3, 14), 23), (date(2027, 11, 7), 25)])
def test_forecast_expects_23_or_25_target_hours_on_daylight_saving_days_except_in_phoenix(target_day, hours):
    as_of = target_day - timedelta(days=1)
    rows = [day(o, target_day, hours=24 if o == "SRP" else hours) for o in OPERATORS]
    assert health.forecast(log(*rows), as_of).level == health.HEALTHY
    short = [day(o, target_day, hours=24) for o in OPERATORS]  # 24 is a target hour short on the 25-hour day
    found = health.forecast(log(*short), as_of)
    assert (found.level == health.NEEDS_A_LOOK) == (hours == 25)


# Actuals and scoring: the previous target day, the last one over by the issue time

PREVIOUS = AS_OF - timedelta(days=1)
NOT_OVER = every_operator(AS_OF) + every_operator(LATEST)  # target days not yet over, so not scored


def test_scoring_is_healthy_when_the_previous_target_day_is_scored_for_every_operator():
    found = health.scoring(log(*every_operator(PREVIOUS, actual=100.0), *NOT_OVER), AS_OF)
    assert found.level == health.HEALTHY and "2027-01-12" in found.detail


def test_scoring_needs_a_look_and_names_the_operators_whose_previous_target_day_isnt_scored():
    previous = [day(o, PREVIOUS, actual=None if o in ("PSCO", "SRP") else 100.0) for o in OPERATORS]
    found = health.scoring(log(*previous, *NOT_OVER), AS_OF)
    assert found.level == health.NEEDS_A_LOOK
    assert "2027-01-12" in found.detail and "PSCO, SRP" in found.detail and "ERCOT" not in found.detail


def test_scoring_is_broken_when_no_target_day_has_been_scored_in_3_days():
    scored_4_days_ago = every_operator(AS_OF - timedelta(days=4), actual=100.0)
    unscored = [d for n in (3, 2, 1) for d in every_operator(AS_OF - timedelta(days=n))]
    found = health.scoring(log(*scored_4_days_ago, *unscored, *NOT_OVER), AS_OF)
    assert found.level == health.BROKEN and "3 days" in found.detail


def test_scoring_isnt_broken_while_any_operator_was_scored_in_the_last_3_days():
    two_days_ago = [day(o, AS_OF - timedelta(days=2), actual=100.0 if o == "SRP" else None) for o in OPERATORS]
    unscored = [d for n in (3, 1) for d in every_operator(AS_OF - timedelta(days=n))]
    found = health.scoring(log(*two_days_ago, *unscored, *NOT_OVER), AS_OF)
    assert found.level == health.NEEDS_A_LOOK


def test_scoring_is_healthy_on_a_new_log_with_no_target_day_over_yet():
    found = health.scoring(log(*NOT_OVER), AS_OF)
    assert found.level == health.HEALTHY and "No target day is over yet" in found.detail


# Accuracy: the served forecast against the naive forecast, over the last window_days target days

def scored_days(**served_by_operator: float) -> pd.DataFrame:
    """A week of scored target days before the as-of date, actuals 100 MW and the naive forecast 110:
    the served forecast is 100 MW (beating the naive) unless served_by_operator says otherwise."""
    days = [AS_OF - timedelta(days=n) for n in range(1, 8)]
    return log(*[day(o, t, actual=100.0, served=served_by_operator.get(o, 100.0)) for o in OPERATORS for t in days],
               *NOT_OVER)


def test_accuracy_is_healthy_when_the_served_forecast_beats_the_naive_for_every_gated_operator():
    assert health.accuracy(scored_days(), AS_OF, window_days=14).level == health.HEALTHY


def test_accuracy_needs_a_look_and_names_each_gated_operator_worse_than_the_naive_forecast():
    found = health.accuracy(scored_days(PSCO=125.0, NEVP=88.0), AS_OF, window_days=14)  # 25% and 12% off; naive 10%
    assert found.level == health.NEEDS_A_LOOK
    assert "PSCO" in found.detail and "NEVP" in found.detail and "ERCOT" not in found.detail


def test_an_ungated_operator_worse_than_the_naive_forecast_is_shown_but_doesnt_count():
    found = health.accuracy(scored_days(SRP=150.0), AS_OF, window_days=14)
    assert found.level == health.HEALTHY
    assert "SRP" in found.detail and "not gated" in found.detail


def test_accuracy_counts_only_the_window():
    rows = scored_days(PSCO=125.0)
    old = rows["target_day"] < AS_OF - timedelta(days=3)
    rows.loc[~old & (rows["operator"] == "PSCO"), "served_forecast"] = 100.0  # better in the last 3 days
    assert health.accuracy(rows, AS_OF, window_days=3).level == health.HEALTHY
    assert health.accuracy(rows, AS_OF, window_days=14).level == health.NEEDS_A_LOOK


# Data drift: the daily job's drift scores

def write_drift_scores(state, drifted: list[str]):
    inputs = ["demand_48h_before", "temperature_2m", "cloud_cover", "day_max_temperature"]
    scores = pd.DataFrame({"input": inputs, "score": [0.5 if i in drifted else 0.02 for i in inputs],
                           "threshold": 0.1, "drifted": [i in drifted for i in inputs]})
    (state / "reports").mkdir(parents=True)
    scores.to_csv(state / "reports" / "drift_scores.csv", index=False)


def test_drift_is_healthy_when_no_input_drifted(tmp_path):
    write_drift_scores(tmp_path, [])
    assert health.drift(tmp_path).level == health.HEALTHY


def test_drift_needs_a_look_and_lists_the_inputs_that_drifted(tmp_path):
    write_drift_scores(tmp_path, ["temperature_2m", "day_max_temperature"])
    found = health.drift(tmp_path)
    assert found.level == health.NEEDS_A_LOOK
    assert "temperature_2m, day_max_temperature" in found.detail and "cloud_cover" not in found.detail


def test_drift_needs_a_look_before_the_daily_job_has_written_any_scores(tmp_path):
    assert health.drift(tmp_path).level == health.NEEDS_A_LOOK


# Retraining: from the registry after scheduled retraining (conftest.retrained): version 1 champion,
# 2 failed the gate, 3 and 4 awaiting approval, all registered on the day the tests run.

def last_run(state) -> date:
    newest = max(v.registered_at for v in promote.overview(state).versions.values())
    return newest.astimezone(ZoneInfo("America/New_York")).date()


def test_retraining_is_healthy_with_a_pipeline_run_in_the_last_8_days(retrained):
    found = health.retraining(retrained, last_run(retrained) + timedelta(days=7))
    assert found.level == health.HEALTHY


def test_retraining_needs_a_look_when_a_candidate_has_awaited_approval_more_than_7_days(retrained):
    found = health.retraining(retrained, last_run(retrained) + timedelta(days=8))
    assert found.level == health.NEEDS_A_LOOK
    assert "Version 4" in found.detail and "awaiting approval" in found.detail


def test_retraining_with_none_awaiting_covers_one_missed_monday_then_needs_a_look_then_is_broken(registry_copy):
    promote.approve(registry_copy, "3")
    promote.approve(registry_copy, "4")
    ran = last_run(registry_copy)
    assert health.retraining(registry_copy, ran + timedelta(days=8)).level == health.HEALTHY
    assert health.retraining(registry_copy, ran + timedelta(days=9)).level == health.NEEDS_A_LOOK
    assert health.retraining(registry_copy, ran + timedelta(days=14)).level == health.NEEDS_A_LOOK
    broken = health.retraining(registry_copy, ran + timedelta(days=15))
    assert broken.level == health.BROKEN and "15 days" in broken.detail and str(ran) in broken.detail


def test_retraining_is_broken_with_no_registry(tmp_path):
    found = health.retraining(tmp_path, AS_OF)
    assert found.level == health.BROKEN
    assert not (tmp_path / "mlflow.db").exists()  # looking doesn't make one


# Daily run: computed again when the page loads, so a schedule that stopped still shows

@pytest.mark.parametrize("days_ago, level", [(0, health.HEALTHY), (1, health.HEALTHY), (2, health.NEEDS_A_LOOK),
                                             (3, health.BROKEN)])
def test_the_daily_run_is_judged_by_how_old_the_as_of_date_is(days_ago, level):
    assert health.daily_run(AS_OF, today=AS_OF + timedelta(days=days_ago)).level == level


# Every check at once, from a state folder

RUN = "https://github.com/o/r/actions/runs/42"


@pytest.fixture
def state(registry_copy):
    batch.write_log(log(*every_operator(PREVIOUS, actual=100.0), *NOT_OVER), registry_copy)
    write_drift_scores(registry_copy, ["temperature_2m"])
    return registry_copy


def test_the_as_of_date_is_the_latest_issue_date_in_the_prediction_log(state):
    assert health.as_of(batch.read_log(state)) == AS_OF
    assert health.as_of(batch.read_log(state / "nowhere")) is None


def test_checks_give_one_verdict_per_part_each_linking_to_the_run_or_report_behind_it(state, monkeypatch):
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    found = {c.name: c for c in health.checks(state, today=AS_OF + timedelta(days=1), run_url=RUN)}
    assert list(found) == ["Daily run", "Forecast", "Actuals and scoring", "Accuracy (last 14 days)", "Data drift",
                           "Retraining"]
    assert found["Daily run"].level == found["Forecast"].level == found["Actuals and scoring"].level == health.HEALTHY
    assert found["Data drift"].level == health.NEEDS_A_LOOK
    assert found["Daily run"].link == found["Forecast"].link == found["Actuals and scoring"].link == RUN
    assert found["Data drift"].link == "reports/drift.html"
    assert found["Accuracy (last 14 days)"].link == "reports/performance.html"
    without = {c.name: c.link for c in health.checks(state, today=AS_OF)}
    assert without["Daily run"] == ("https://github.com/bradleyboehmke/grid-demand-forecasting"
                                    "/actions/workflows/daily.yml")


def test_with_no_forecast_yet_the_daily_run_is_broken(tmp_path):
    found = health.checks(tmp_path, today=AS_OF)
    assert found[0].name == "Daily run" and found[0].level == health.BROKEN
