"""The model registry: MLflow on SQLite, keeping every model the pipeline trains.

Every candidate becomes a new version of the registered model MODEL_NAME. The version
the `champion` alias points to makes the model forecasts; promoting a candidate moves
the alias, and the earlier versions stay. Everything lives under one folder (the
repository, unless GRID_FORECAST_STATE names another): mlflow.db and mlartifacts/.
Browse it with `mlflow ui --backend-store-uri sqlite:///mlflow.db`.

MLflow records where each model's files are as an absolute path, so a state folder
written in one place (the daily workflow's runner, which commits it to the `live`
branch) and read in another (a clone of `live`, or the container's /state mount) would
point at files that aren't there. The champion is loaded from the state folder the
client is connected to instead, wherever that is now.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

import lightgbm as lgb
import mlflow
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException

MODEL_NAME = "grid-demand"
CHAMPION = "champion"
EXPERIMENT = "grid-demand-pipeline"
GATE_TAG = "gate"  # on each version: "passed" or "failed"


def connect(state_dir: Path) -> MlflowClient:
    """Point MLflow at state_dir/mlflow.db, with artifacts in state_dir/mlartifacts."""
    state_dir.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{state_dir / 'mlflow.db'}")
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        mlflow.create_experiment(EXPERIMENT, artifact_location=(state_dir / "mlartifacts").as_uri())
    mlflow.set_experiment(EXPERIMENT)
    return MlflowClient()


def last_registered(state_dir: Path) -> datetime | None:
    """When the newest version was registered (each pipeline run registers one), in UTC; None if
    there's no registry or no version yet. Looking doesn't make a registry where there's none."""
    if not (state_dir / "mlflow.db").exists():
        return None
    found = connect(state_dir).search_model_versions(f"name='{MODEL_NAME}'")
    if not found:
        return None
    return datetime.fromtimestamp(max(v.creation_timestamp for v in found) / 1000, timezone.utc)


def champion_version(client: MlflowClient) -> str | None:
    """The champion's version, or None before the first promotion."""
    try:
        return str(client.get_model_version_by_alias(MODEL_NAME, CHAMPION).version)
    except MlflowException:
        return None


def champion(client: MlflowClient) -> tuple[lgb.Booster, str] | None:
    """(the champion model, its version), or None before the first promotion."""
    version = champion_version(client)
    return None if version is None else (load_version(client, version), version)


def load_version(client: MlflowClient, version: str) -> lgb.Booster:
    """Any registered version's model, champion or not."""
    found = client.get_model_version(MODEL_NAME, version)
    return mlflow.lightgbm.load_model(_artifacts_under_current_state(client, found.source))


def _local_path(uri: str) -> Path:
    return Path(unquote(urlparse(uri).path))


def _under_current_state(client: MlflowClient, experiment_id: str, written: str) -> Path:
    """Where a folder MLflow wrote (written, its absolute URI) is under the state folder the
    client is connected to now. Its files sit at the same place under mlartifacts/ wherever
    the state folder is, but MLflow keeps the absolute path from where it was written."""
    written_root = _local_path(client.get_experiment(experiment_id).artifact_location)
    inside = _local_path(written).relative_to(written_root)
    state = Path(client.tracking_uri.removeprefix("sqlite:///")).parent  # as connect() set it
    return state / "mlartifacts" / inside


def _artifacts_under_current_state(client: MlflowClient, source: str) -> str:
    """The model's folder; source is the version's `models:/<model id>`."""
    logged = client.get_logged_model(source.removeprefix("models:/"))
    return str(_under_current_state(client, logged.experiment_id, logged.artifact_location))


def run_text(client: MlflowClient, run_id: str, path: str) -> str | None:
    """A text file the run logged (mlflow.log_text), such as evaluation/holdout_mape.csv, or None if it didn't."""
    run = client.get_run(run_id)
    found = _under_current_state(client, run.info.experiment_id, run.info.artifact_uri) / path
    return found.read_text() if found.exists() else None


def require_champion(state_dir: Path) -> tuple[lgb.Booster, str]:
    """The champion of the registry in state_dir; raises RuntimeError if there is none yet."""
    current = champion(connect(state_dir))
    if current is None:
        raise RuntimeError("The registry has no champion yet. Run `python -m grid_forecast.pipeline` first.")
    return current


def register(booster: lgb.Booster) -> str:
    """Log the model to the active run and register it as a new version; return the version."""
    info = mlflow.lightgbm.log_model(booster, name="model", registered_model_name=MODEL_NAME,
                                     pip_requirements=[f"lightgbm=={lgb.__version__}"])
    return str(info.registered_model_version)


def record_gate(client: MlflowClient, version: str, passed: bool) -> None:
    """Tag the version with the promotion gate's decision on it."""
    client.set_model_version_tag(MODEL_NAME, version, GATE_TAG, "passed" if passed else "failed")


def passed_gate(client: MlflowClient, version: str) -> bool:
    """Whether the version passed the promotion gate when it was trained. Raises LookupError if it isn't registered."""
    try:
        found = client.get_model_version(MODEL_NAME, version)
    except MlflowException:
        raise LookupError(f"Version {version} is not in the registry.") from None
    return found.tags.get(GATE_TAG) == "passed"


def promote(client: MlflowClient, version: str) -> None:
    client.set_registered_model_alias(MODEL_NAME, CHAMPION, version)
