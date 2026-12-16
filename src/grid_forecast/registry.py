"""The model registry: MLflow on SQLite, keeping every model the pipeline trains.

Every candidate becomes a new version of the registered model MODEL_NAME. The version
the `champion` alias points to makes the model forecasts; promoting a candidate moves
the alias, and the earlier versions stay. Everything lives under one folder (the
repository, unless GRID_FORECAST_STATE names another): mlflow.db and mlartifacts/.
Browse it with `mlflow ui --backend-store-uri sqlite:///mlflow.db`.
"""

from __future__ import annotations

from pathlib import Path

import lightgbm as lgb
import mlflow
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException

MODEL_NAME = "grid-demand"
CHAMPION = "champion"
EXPERIMENT = "grid-demand-pipeline"


def connect(state_dir: Path) -> MlflowClient:
    """Point MLflow at state_dir/mlflow.db, with artifacts in state_dir/mlartifacts."""
    state_dir.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{state_dir / 'mlflow.db'}")
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        mlflow.create_experiment(EXPERIMENT, artifact_location=(state_dir / "mlartifacts").as_uri())
    mlflow.set_experiment(EXPERIMENT)
    return MlflowClient()


def champion(client: MlflowClient) -> tuple[lgb.Booster, str] | None:
    """(the champion model, its version), or None before the first promotion."""
    try:
        version = client.get_model_version_by_alias(MODEL_NAME, CHAMPION)
    except MlflowException:
        return None
    return mlflow.lightgbm.load_model(f"models:/{MODEL_NAME}@{CHAMPION}"), str(version.version)


def register(booster: lgb.Booster) -> str:
    """Log the model to the active run and register it as a new version; return the version."""
    info = mlflow.lightgbm.log_model(booster, name="model", registered_model_name=MODEL_NAME,
                                     pip_requirements=[f"lightgbm=={lgb.__version__}"])
    return str(info.registered_model_version)


def promote(client: MlflowClient, version: str) -> None:
    client.set_registered_model_alias(MODEL_NAME, CHAMPION, version)
