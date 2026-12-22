"""Fixtures more than one test file shares."""

import shutil

import pytest

from grid_forecast import model, pipeline


@pytest.fixture(scope="session")
def retrained(tmp_path_factory):
    """A registry after four rounds of scheduled retraining (pipeline --await-approval) on the snapshot:

    1. a weak model, champion because there was none
    2. the same weak model again: it ties the champion, so it fails the gate
    3. the full model: it beats version 1, so it passes and awaits approval
    4. the full model again, also gated against version 1: it passes and awaits approval
    """
    built = tmp_path_factory.mktemp("built")
    weak = {**model.settings(), "num_boost_round": 3}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(model, "settings", lambda: weak)
        pipeline.run(state=built, await_approval=True)
        pipeline.run(state=built, await_approval=True)
    pipeline.run(state=built, await_approval=True)
    pipeline.run(state=built, await_approval=True)
    # Moved, so the absolute paths MLflow recorded lead nowhere, as on a clone of `live`
    return built.rename(built.with_name(built.name + "-moved"))


@pytest.fixture
def registry_copy(retrained, tmp_path):
    """A copy of the retrained registry, so a test's approvals don't reach the next test."""
    copy = tmp_path / "state"
    shutil.copytree(retrained, copy)
    return copy
