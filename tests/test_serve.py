"""Level 0's serving script loads the saved model file and forecasts a target day."""

import importlib.util
from datetime import date

import pandas as pd
import pytest

from grid_forecast import features, model

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("serve", ROOT / "scripts" / "serve.py")
serve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serve)


def test_the_saved_model_file_takes_todays_features():
    booster = model.load(model.MODEL_FILE)
    assert booster.feature_name() == features.FEATURES


def test_serve_forecasts_the_snapshots_last_day(tmp_path, capsys):
    out = tmp_path / "forecast.csv"
    serve.main(["--target-day", "2026-11-30", "--out", str(out)])
    got = pd.read_csv(out)
    assert len(got) == 6 * 24 and got.model_forecast.gt(0).all()
    assert "target day 2026-11-30" in capsys.readouterr().out


def test_serve_says_to_refresh_when_the_weather_forecast_is_missing(capsys):
    with pytest.raises(SystemExit) as stopped:
        serve.main(["--target-day", "2027-03-01"])
    assert stopped.value.code == 1
    assert "grid_forecast.refresh" in capsys.readouterr().err
