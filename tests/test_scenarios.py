"""The failure scenarios labs run: each breaks the system the way its README says."""

from datetime import date

import pytest

from grid_forecast import features, scenarios


def test_invalid_data_stops_the_pipeline_at_raw_validation(tmp_path):
    broken = scenarios.invalid_data(tmp_path)
    batch_rules = broken.checks.loc[broken.checks["suite"] != "raw_demand_rows"]  # row rules drop rows, never stop
    failed = batch_rules.loc[~batch_rules["passed"]]
    # The refresh fetched the snapshot's last week again, so its demand and weather hours appear twice.
    assert set(failed["suite"]) == {"raw_demand_batch", "raw_weather_batch"}
    assert set(failed["check"]) == {"expect_compound_columns_to_be_unique"}
    assert "Raw data failed batch rules" in broken.error
    assert broken.data_docs.exists()
    assert not (tmp_path / "mlartifacts").exists()  # nothing trained


def test_gate_failure_wins_overall_but_makes_one_operator_worse(tmp_path):
    result = scenarios.gate_failure(tmp_path)
    checks = result.decision.checks
    assert not result.decision.passed and not result.promoted and result.champion_before == "1"
    assert checks["candidate"].mean() < checks["champion"].mean()  # it wins overall
    assert list(checks.index[~checks["within limit"]]) == ["NEVP"]  # and fails on one operator
    assert result.decision.reason == "more than 10% worse than the champion for NEVP"


def test_the_schema_mismatch_request_carries_the_models_features():
    assert list(scenarios.mismatched_request()) == features.FEATURES


def test_api_schema_mismatch_is_refused_with_every_problem_named(tmp_path):
    refused, accepted = scenarios.api_schema_mismatch(tmp_path)
    assert accepted.status_code == 200
    assert refused.status_code == 422
    problems = {d["loc"][-1]: d["type"] for d in refused.json()["detail"]}
    assert problems.pop("target_day") == "missing"
    assert set(problems) == set(features.FEATURES) - {"operator", "hour"}
    assert set(problems.values()) == {"extra_forbidden"}


@pytest.fixture(scope="module")
def drifted(tmp_path_factory):
    return scenarios.drifted_batch(tmp_path_factory.mktemp("drifted-batch"))


def test_drifted_batch_flags_cloud_cover_and_tips_the_dataset_into_drift(drifted):
    # The usual late-November drift (temperature and humidity), plus cloud cover, which never moves.
    assert drifted.drift.index[drifted.drift["drifted"]].tolist() == [
        "temperature_2m", "relative_humidity_2m", "cloud_cover", "day_max_temperature", "day_min_temperature"]
    assert drifted.drift["drifted"].mean() >= 0.5  # Evidently's share of drifted columns for dataset drift
    assert drifted.reports["drift"].exists()


def test_drifted_batch_barely_moves_the_forecasts(drifted):
    gated = drifted.performance.drop(index="SRP")
    assert (gated["model forecast"] < 6).all()  # the holdout's 3 to 6%: drift, without the damage


@pytest.fixture(scope="module")
def cold_snap(tmp_path_factory):
    return scenarios.cold_snap(tmp_path_factory.mktemp("cold-snap"))


def test_cold_snap_champion_was_trained_before_the_cold(cold_snap):
    assert cold_snap.training.promoted
    assert max(cold_snap.daily.index) == date(2025, 1, 25)  # scored through the day before the last issue date


def test_cold_snap_errors_peak_for_ercot_and_pjm_in_the_arctic_outbreak(cold_snap):
    daily = cold_snap.daily  # the model forecast's MAPE (%), one row per target day, one column per operator
    for operator in ["ERCOT", "PJM"]:
        assert date(2025, 1, 19) <= daily[operator].idxmax() <= date(2025, 1, 22)
        assert daily[operator].max() > 20


def test_cold_snap_scores_far_worse_than_the_champion_was_judged_on(cold_snap):
    judged = cold_snap.training.scores["candidate"]  # holdout MAPE when it became champion
    now = cold_snap.performance["model forecast"]    # the last two weeks
    assert (now[["ERCOT", "PJM"]] > 1.5 * judged[["ERCOT", "PJM"]]).all()
    assert now["CAISO"] < judged["CAISO"]  # California missed the cold
    assert (cold_snap.performance.loc[["ERCOT", "PJM"], "operator forecast"] < 4).all()  # the operators' held up
    assert set(cold_snap.reports) == {"performance"} and cold_snap.reports["performance"].exists()


@pytest.fixture(scope="module")
def ci_failure(tmp_path_factory):
    return scenarios.ci_failure(tmp_path_factory.mktemp("ci-failure"))


def test_ci_failure_patch_fails_the_feature_tests_that_guard_the_issue_time(ci_failure):
    broken = ci_failure
    # The week's mean demand now reaches past the issue time; the leakage guard catches it.
    assert broken.failed == [
        "tests/test_features.py::test_lags_are_demand_48_and_72_hours_and_one_week_before",
        "tests/test_features.py::test_one_bad_hour_doesnt_blank_the_weeks_mean",
        "tests/test_features.py::test_nothing_after_48_hours_before_the_target_hour_changes_the_features",
    ]
    assert broken.returncode == 1  # what turns CI's test job red


@pytest.fixture(scope="module")
def observed_weather(tmp_path_factory):
    return scenarios.observed_weather(tmp_path_factory.mktemp("observed-weather"))


def test_observed_weather_variant_looks_better_offline_and_is_worse_in_production(observed_weather):
    mean = observed_weather.gated_means()
    assert mean[scenarios.OFFLINE] < mean[scenarios.CHAMPION_JUDGED] < mean[scenarios.IN_PRODUCTION]


def test_observed_weather_fools_the_promotion_gate(observed_weather):
    # The gate scores both models on observed weather, where the champion, trained on forecasts, does worse.
    variant = observed_weather.variant
    assert observed_weather.champion.promoted and variant.promoted
    assert variant.decision.passed and variant.champion_before == "1"
    mean = observed_weather.gated_means()
    assert mean[scenarios.CHAMPION_FOOLED] > mean[scenarios.CHAMPION_JUDGED]


def test_each_scenario_has_a_readme_saying_what_breaks_and_where_to_look():
    index = (scenarios.FOLDER / "README.md").read_text()
    assert list(scenarios.SCENARIOS) == ["invalid-data", "gate-failure", "api-schema-mismatch", "drifted-batch",
                                         "cold-snap", "ci-failure", "observed-weather"]
    for name in scenarios.SCENARIOS:
        readme = (scenarios.FOLDER / name / "README.md").read_text()
        assert "## What breaks" in readme and "## Where to look" in readme
        assert f"python -m grid_forecast.scenarios {name}" in readme
        assert f"({name}/README.md)" in index


def test_the_command_runs_a_scenario_in_a_fresh_folder_of_its_own(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GRID_FORECAST_STATE", str(tmp_path))
    folder = tmp_path / "scenarios" / "api-schema-mismatch" / "state"
    folder.mkdir(parents=True)
    (folder / "left over").write_text("from an earlier run")
    scenarios.main(["api-schema-mismatch"])
    out = capsys.readouterr().out
    assert "422" in out and "extra_forbidden" in out and str(folder) in out
    assert not (folder / "left over").exists() and (folder / "mlflow.db").exists()
    assert not (tmp_path / "mlflow.db").exists()  # the system's own registry is left alone


@pytest.mark.parametrize("name, fixture, shows", [
    ("drifted-batch", "drifted", ["cloud_cover", "columns drifted", "drift report"]),
    ("cold-snap", "cold_snap", ["2025-01-20", "when judged", "performance report"]),
    ("ci-failure", "ci_failure", ["3 failed", "git am"]),
    ("observed-weather", "observed_weather", ["variant, weather forecasts", "Gate: passed", "mlflow ui"]),
])
def test_the_command_prints_what_broke(name, fixture, shows, request, tmp_path, monkeypatch, capsys):
    ran = request.getfixturevalue(fixture)  # the scenario already run, so the command only prints it
    monkeypatch.setattr(scenarios, name.replace("-", "_"), lambda state: ran)
    monkeypatch.setenv("GRID_FORECAST_STATE", str(tmp_path))
    scenarios.main([name])
    out = capsys.readouterr().out
    assert all(s in out for s in shows)
