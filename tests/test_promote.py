"""From level 2, a person approves each promotion: only an approved candidate that passed the gate becomes champion."""

from datetime import datetime, timezone

import mlflow
import pytest

from grid_forecast import model, promote, registry


def register(state, gate_passed: bool) -> str:
    """A candidate in state's registry, with the promotion gate's decision on it."""
    client = registry.connect(state)
    with mlflow.start_run():
        version = registry.register(model.load(model.MODEL_FILE))
    registry.record_gate(client, version, gate_passed)
    return version


def champion_version(state) -> str | None:
    return registry.champion_version(registry.connect(state))


def test_an_approved_candidate_that_passed_the_gate_becomes_champion(tmp_path):
    first, second = register(tmp_path, gate_passed=True), register(tmp_path, gate_passed=True)
    promote.approve(tmp_path, first, approver="someone")
    promote.approve(tmp_path, second, approver="Brad")
    assert champion_version(tmp_path) == second


def test_a_candidate_that_failed_the_gate_cant_be_approved(tmp_path):
    passed, failed = register(tmp_path, gate_passed=True), register(tmp_path, gate_passed=False)
    promote.approve(tmp_path, passed)
    with pytest.raises(ValueError, match="failed the promotion gate"):
        promote.approve(tmp_path, failed)
    assert champion_version(tmp_path) == passed


def test_a_version_that_isnt_in_the_registry_cant_be_approved(tmp_path):
    register(tmp_path, gate_passed=True)
    with pytest.raises(ValueError, match="Version 7 is not in the registry"):
        promote.approve(tmp_path, "7")
    assert champion_version(tmp_path) is None


def test_each_approval_records_who_approved_it_when_and_what_it_replaced(tmp_path):
    first, second = register(tmp_path, gate_passed=True), register(tmp_path, gate_passed=True)
    promote.approve(tmp_path, first, approver="someone", now=datetime(2027, 1, 4, 19, tzinfo=timezone.utc))
    promote.approve(tmp_path, second, approver="Brad", now=datetime(2027, 1, 11, 19, tzinfo=timezone.utc))
    log = promote.read_approvals(tmp_path)
    assert log.to_dict("records") == [
        {"version": "1", "replaced": None, "approver": "someone", "approved_at": "2027-01-04T19:00:00+00:00"},
        {"version": "2", "replaced": "1", "approver": "Brad", "approved_at": "2027-01-11T19:00:00+00:00"},
    ]


def test_the_champion_cant_be_approved_again(tmp_path):
    version = register(tmp_path, gate_passed=True)
    promote.approve(tmp_path, version)
    with pytest.raises(ValueError, match="Version 1 is already champion"):
        promote.approve(tmp_path, version)
    assert len(promote.read_approvals(tmp_path)) == 1


def test_a_version_is_named_by_its_number(tmp_path):
    register(tmp_path, gate_passed=True)
    promote.approve(tmp_path, "01")
    with pytest.raises(ValueError, match="Version 1 is already champion"):
        promote.approve(tmp_path, " 1")
    with pytest.raises(ValueError, match="'latest' is not a registry version number"):
        promote.approve(tmp_path, "latest")
    assert promote.read_approvals(tmp_path)["version"].tolist() == ["1"]


# What the approvals page shows, read from a registry after scheduled retraining (conftest.retrained)

def test_candidates_awaiting_approval_carry_their_scores_beside_the_champions_and_the_gates_checks(retrained):
    shown = promote.overview(retrained)
    assert shown.champion == "1"
    assert [c.version for c in shown.awaiting] == ["4", "3"]  # newest first
    candidate = shown.awaiting[1]
    assert candidate.passed and candidate.gated_against == "1"
    assert "beats the champion" in candidate.reason
    assert candidate.scores.index.tolist() == ["ERCOT", "PJM", "PSCO", "NEVP", "CAISO", "SRP"]
    assert {"candidate", "champion", "naive forecast", "operator forecast"} <= set(candidate.scores.columns)
    assert (candidate.scores["candidate"] < candidate.scores["champion"]).all()  # the weak champion loses everywhere
    assert candidate.checks.index.tolist() == ["ERCOT", "PJM", "PSCO", "NEVP", "CAISO"]  # the gated operators
    assert candidate.checks["within limit"].all()


def test_candidates_that_failed_the_gate_are_listed_apart_with_the_reason(retrained):
    shown = promote.overview(retrained)
    assert [c.version for c in shown.failed] == ["2"]
    assert "doesn't beat the champion" in shown.failed[0].reason


def test_a_candidate_gated_against_the_current_champion_needs_no_caution(retrained):
    assert promote.overview(retrained).caution("3") is None


def test_after_an_approval_the_champion_shows_who_approved_it_and_the_rest_are_cautioned(registry_copy):
    promote.approve(registry_copy, "3", approver="Brad", now=datetime(2027, 1, 4, 19, tzinfo=timezone.utc))
    shown = promote.overview(registry_copy)
    assert shown.champion == "3"
    assert shown.champion_approval == {"version": "3", "replaced": "1", "approver": "Brad",
                                       "approved_at": "2027-01-04T19:00:00+00:00"}
    assert [c.version for c in shown.awaiting] == ["4"]
    assert shown.earlier_champions == ["1"]
    caution = shown.caution("4")
    assert "version 1" in caution and "version 3" in caution
    assert "rolls back" in shown.caution("1")


def test_the_first_champion_was_made_by_the_pipeline_without_an_approval(retrained):
    shown = promote.overview(retrained)
    assert shown.champion_approval is None and shown.earlier_champions == [] and shown.history.empty


# Dispatching promote.yml through the GitHub API, with only the network call faked

class FakeResponse:
    def __init__(self, status_code: int, body: dict | None = None):
        self.status_code, self._body = status_code, body

    def json(self):
        if self._body is None:
            raise ValueError("no body")
        return self._body


@pytest.fixture
def posted(monkeypatch):
    """Every request promote.dispatch sends, answered by GitHub's response in posted.response."""
    sent = []

    def post(url, **kwargs):
        sent.append({"url": url, **kwargs})
        return posted.response

    posted = type("Posted", (), {"sent": sent, "response": FakeResponse(
        200, {"html_url": "https://github.com/o/r/actions/runs/1"})})()
    monkeypatch.setattr(promote.requests, "post", post)
    return posted


def test_dispatch_runs_the_promote_workflow_on_main_with_the_version(retrained, posted, monkeypatch):
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    url = promote.dispatch(retrained, "03", token="t0ken")
    assert url == "https://github.com/o/r/actions/runs/1"
    [request] = posted.sent
    assert request["url"] == ("https://api.github.com/repos/bradleyboehmke/grid-demand-forecasting"
                              "/actions/workflows/promote.yml/dispatches")
    assert request["json"] == {"ref": "main", "inputs": {"version": "3"}}
    assert request["headers"]["Authorization"] == "Bearer t0ken"
    assert promote.overview(retrained).champion == "1"  # the workflow moves champion on live, not here


def test_dispatch_goes_to_the_repository_it_runs_in(retrained, posted, monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "someone/a-copy")
    posted.response = FakeResponse(204)  # GitHub's answer before it returned the run
    assert promote.dispatch(retrained, "3", token="t") is None
    assert "/repos/someone/a-copy/" in posted.sent[0]["url"]


def test_dispatch_refuses_what_approve_would_refuse_without_asking_github(retrained, posted):
    with pytest.raises(ValueError, match="failed the promotion gate"):
        promote.dispatch(retrained, "2", token="t")
    with pytest.raises(ValueError, match="already champion"):
        promote.dispatch(retrained, "1", token="t")
    assert posted.sent == []


def test_dispatch_says_why_github_refused(retrained, posted):
    posted.response = FakeResponse(403, {"message": "Resource not accessible by personal access token"})
    with pytest.raises(RuntimeError, match="403.*Resource not accessible"):
        promote.dispatch(retrained, "3", token="t")


def test_dispatch_says_when_github_cant_be_reached(retrained, monkeypatch):
    def down(url, **kwargs):
        raise promote.requests.ConnectionError("no route to host")

    monkeypatch.setattr(promote.requests, "post", down)
    with pytest.raises(RuntimeError, match="Couldn't reach GitHub.*no route to host"):
        promote.dispatch(retrained, "3", token="t")
