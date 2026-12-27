"""The level-1 pipeline, end to end on the snapshot, run twice against one registry."""

from datetime import date, timedelta

import mlflow
import pandas as pd
import pytest

from grid_forecast import model, pipeline, promote, registry, validation


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    state = tmp_path_factory.mktemp("state")
    trained_on = []
    real_train = model.train

    def spy(rows, settings):
        trained_on.append(rows)
        return real_train(rows, settings)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(model, "train", spy)
        first = pipeline.run(state=state)
        second = pipeline.run(state=state)
    return state, first, second, trained_on[0]


def test_the_first_run_becomes_champion(runs):
    _, first, _, _ = runs
    assert first.promoted and first.decision.reason == "no champion yet" and first.version == "1"


def test_an_identical_candidate_doesnt_replace_the_champion(runs):
    state, _, second, _ = runs
    assert not second.promoted and second.champion_before == "1" and second.version == "2"
    client = registry.connect(state)
    assert str(client.get_model_version_by_alias(registry.MODEL_NAME, registry.CHAMPION).version) == "1"


def test_the_gate_decision_and_yardsticks_are_logged(runs):
    state, _, second, _ = runs
    registry.connect(state)
    run = mlflow.get_run(second.run_id)
    assert run.data.tags["gate.passed"] == "False" and "doesn't beat" in run.data.tags["gate.reason"]
    for name in ["candidate", "champion", "naive_forecast", "operator_forecast"]:
        assert f"mape.{name}.PSCO" in run.data.metrics
    assert run.data.metrics["rows_dropped.SRP.demand_off_operator_forecast"] > 500
    assert run.data.params["train_start"] == "2024-02-01"


def test_srp_rows_reach_training_only_through_raw_validation(runs):
    _, first, _, trained = runs
    srp = trained.loc[trained["operator"] == "SRP"]
    ratio = srp["demand"] / srp["operator_forecast"]
    assert ratio.dropna().between(0.7, 1.3).all()
    assert first.dropped.loc["SRP", "dropped"] > 0


def test_training_rows_start_with_the_weather_and_end_before_the_holdout(runs):
    _, first, _, trained = runs
    assert str(trained["target_day"].min()) == "2024-02-01"
    assert first.scores.index.tolist() == ["ERCOT", "PJM", "PSCO", "NEVP", "CAISO", "SRP"]
    assert not first.scores.loc["SRP", "in_gate"]


@pytest.fixture(scope="module")
def scheduled(tmp_path_factory):
    """Scheduled retraining, which waits for approval: a weak first model, then a better candidate."""
    state = tmp_path_factory.mktemp("scheduled")
    weak = {**model.settings(), "num_boost_round": 3}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(model, "settings", lambda: weak)
        first = pipeline.run(state=state, await_approval=True)
    better = pipeline.run(state=state, await_approval=True)
    return state, first, better


def test_scheduled_retraining_makes_its_first_model_champion_when_there_is_none(scheduled):
    _, first, _ = scheduled
    assert first.promoted and first.decision.reason == "no champion yet"


def test_scheduled_retraining_leaves_a_candidate_that_passes_the_gate_for_a_person_to_approve(scheduled):
    state, first, better = scheduled
    assert better.decision.passed and not better.promoted and better.champion_before == first.version
    client = registry.connect(state)
    assert registry.champion_version(client) == first.version
    promote.approve(state, better.version, approver="Brad")
    assert registry.champion_version(client) == better.version


# Whether the schedule retrains: weekly, from the registry rather than the clock, so a Monday run
# that starts late (after midnight UTC) or fails is caught up by the next daily run (#42).

def test_retraining_is_due_when_there_is_no_registry(tmp_path):
    due, reason = pipeline.retrain_due(tmp_path, date(2026, 12, 22))
    assert due and "no registry" in reason
    assert not (tmp_path / "mlflow.db").exists()  # looking doesn't make one


def test_retraining_is_due_from_the_first_monday_after_the_last_pipeline_run(retrained):
    ran = registry.last_registered(retrained).date()
    monday = ran - timedelta(days=ran.weekday())
    assert not pipeline.retrain_due(retrained, ran)[0]
    assert not pipeline.retrain_due(retrained, monday + timedelta(days=6))[0]  # the Sunday after
    due, reason = pipeline.retrain_due(retrained, monday + timedelta(days=7))
    assert due and str(ran) in reason
    assert pipeline.retrain_due(retrained, monday + timedelta(days=8))[0]  # Monday's run started on Tuesday


def test_if_due_skips_the_run_when_retraining_isnt_due(retrained, monkeypatch, capsys):
    monkeypatch.setenv("GRID_FORECAST_STATE", str(retrained))
    monkeypatch.setattr(pipeline, "run", lambda **_: pytest.fail("ran although retraining wasn't due"))
    pipeline.main(["--if-due"])
    assert "Not due" in capsys.readouterr().out
