"""Precomputed artifacts: what each stage would otherwise produce first, committed so any lesson or lab starts cold."""

import sqlite3
from datetime import timedelta
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from grid_forecast import api, artifacts, batch, data, features, monitor, pipeline, registry, review, validation

DAY = timedelta(days=1)


def assert_no_trace_of_whose_machine_built(folder: Path) -> None:
    """No user but BUILT_BY in the registry, and no path of this machine in any file."""
    db = folder / artifacts.STATE / "mlflow.db"
    assert users(db) == {artifacts.BUILT_BY}
    with sqlite3.connect(db) as con:  # the state folder is named by a placeholder, not the build's temporary folder
        locations = {row[0] for row in con.execute("select artifact_location from experiments where name != 'Default'")}
    assert locations == {f"file://{artifacts.STATE_PLACEHOLDER}/mlartifacts"}
    paths = [str(pipeline.ROOT).encode(), str(Path.home()).encode(), artifacts.BUILD_PREFIX.encode()]
    for path in folder.rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            assert not any(p in content for p in paths), path


def users(db: Path) -> set[str]:
    with sqlite3.connect(db) as con:
        found = {row[0] for row in con.execute("select user_id from runs")}
        found |= {row[0] for row in con.execute("select value from tags where key = 'mlflow.user'")}
        found |= {row[0] for row in con.execute("select tag_value from logged_model_tags where tag_key = 'mlflow.user'")}
    return found


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("artifacts")
    artifacts.build(folder)
    return folder


def test_build_writes_a_state_folder_and_the_validated_data(built):
    state = built / "state"
    assert (state / "mlflow.db").exists() and (state / "mlartifacts").is_dir()
    assert (state / "gx" / "uncommitted" / "data_docs" / "local_site" / "index.html").exists()
    assert (state / "predictions" / "prediction_log.parquet").exists()
    assert {p.name for p in (state / "reports").iterdir()} == {"drift.html", "drift_scores.csv", "performance.html"}
    assert (built / artifacts.VALIDATED_DEMAND).exists() and (built / artifacts.FEATURE_TABLE).exists()


def test_build_leaves_no_trace_of_whose_machine_built_it(built):
    assert_no_trace_of_whose_machine_built(built)


def test_build_keeps_data_docs_committable(built):
    # Great Expectations writes gx/.gitignore, which ignores uncommitted/, where Data Docs live.
    assert not list(built.rglob(".gitignore"))


# --- The committed artifacts: each stage starts from them ------------------------------

@pytest.fixture(scope="module")
def restored(tmp_path_factory):
    state = tmp_path_factory.mktemp("restored")
    artifacts.restore(state)
    return state


def test_restore_copies_the_committed_state_and_wont_replace_one_in_use(restored):
    assert sorted(p.name for p in restored.iterdir()) == ["gx", "mlartifacts", "mlflow.db", "predictions", "reports"]
    with pytest.raises(FileExistsError):
        artifacts.restore(restored)


def test_stage_2_validated_demand_is_what_raw_validation_keeps_today(tmp_path):
    demand, weather = data.load()
    kept = validation.raw(demand, weather, validation.Validator(tmp_path)).kept
    pd.testing.assert_frame_equal(pd.read_parquet(artifacts.FOLDER / artifacts.VALIDATED_DEMAND), kept)
    assert (artifacts.FOLDER / "state" / "gx" / "uncommitted" / "data_docs" / "local_site" / "index.html").exists()


def test_stage_3_feature_table_is_what_the_features_build_today():
    _, weather = data.load()
    kept = pd.read_parquet(artifacts.FOLDER / artifacts.VALIDATED_DEMAND)
    committed = pd.read_parquet(artifacts.FOLDER / artifacts.FEATURE_TABLE)
    pd.testing.assert_frame_equal(committed, features.table(kept, weather))


def test_stage_3_and_4_the_registry_has_a_champion_that_passed_the_gate(restored):
    client = registry.connect(restored)
    booster, version = registry.require_champion(restored)
    assert version == "1" and registry.passed_gate(client, version)
    assert booster.feature_name() == features.FEATURES


def test_stage_4_the_api_serves_the_champion(restored):
    with TestClient(api.create_app(state=restored)) as client:
        answer = client.post("/forecast", json={"operator": "ERCOT", "target_day": "2026-11-30", "hour": 18})
    assert answer.status_code == 200 and answer.json()["model_forecast"] > 0


def test_stage_5_the_prediction_log_is_scored_and_the_reports_are_written(restored):
    log = batch.read_log(restored)
    first, last = artifacts.REPLAY  # issue dates; each forecasts the next day
    assert sorted(log["target_day"].unique()) == list(pd.date_range(first + DAY, last + DAY).date)
    assert log.loc[log["target_day"] < last, "actual"].notna().any()  # scored
    performance = monitor.performance(log, last, monitor.settings()["window_days"])
    assert len(performance) == 6
    assert {p.name for p in (restored / "reports").iterdir()} == {"drift.html", "drift_scores.csv", "performance.html"}


def test_stage_7_the_review_queue_has_days_waiting(restored):
    log = batch.read_log(restored)
    demand, _ = data.load()
    waiting = review.queue(log, demand, review.read_reviews(restored), review.settings()["threshold"])
    assert "PSCO" in set(waiting["operator"])  # its operator forecast has run 20 to 29% low since spring 2026


def test_the_training_pipeline_carries_on_in_a_restored_state_folder(tmp_path):
    state = tmp_path / "state"
    artifacts.restore(state)
    result = pipeline.run(state=state)
    assert result.champion_before == "1" and result.version == "2"
    client = registry.connect(state)
    run = client.get_run(result.run_id).info
    new_files = Path(run.artifact_uri.removeprefix("file://")).resolve()
    assert new_files.is_relative_to(state.resolve()) and (new_files / "evaluation" / "holdout_mape.csv").exists()
    committed = [r for r in client.search_runs([run.experiment_id]) if r.info.run_id != result.run_id]
    assert client.list_artifacts(committed[0].info.run_id)  # MLflow finds the committed run's files too


def test_the_committed_artifacts_leave_no_trace_of_whose_machine_built_them():
    assert_no_trace_of_whose_machine_built(artifacts.FOLDER)


def test_the_index_says_which_stage_uses_which_artifact():
    index = (artifacts.FOLDER / "README.md").read_text()
    for stage in range(1, 9):
        assert f"| {stage} " in index
    for path in ["state/mlflow.db", "state/mlartifacts/", "state/gx/", "state/predictions/prediction_log.parquet",
                 "state/reports/drift.html", "state/reports/drift_scores.csv", "state/reports/performance.html",
                 "data/validated_demand.parquet", "data/feature_table.parquet"]:
        assert path in index, path
    assert "python -m grid_forecast.artifacts restore" in index
