"""The Live system page: what the docs site shows of the running system, written from a state folder like `live`."""

import re
from datetime import timedelta

import pandas as pd
import pytest

from grid_forecast import batch, live_page, monitor
from hand_made import AS_OF, LATEST, OPERATORS, day, every_operator, log

RUN = "https://github.com/o/r/actions/runs/42"
PREVIOUS = AS_OF - timedelta(days=1)


def sections(text: str) -> dict[str, str]:
    parts = re.split(r"^## (.+)$", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


@pytest.fixture
def state(registry_copy):
    """The retrained registry (conftest), a week of scored forecasts, the latest target day, and the reports."""
    days = [AS_OF - timedelta(days=n) for n in range(1, 8)]
    batch.write_log(log(*[day(o, t, actual=100.0) for o in OPERATORS for t in days], *every_operator(AS_OF),
                        *every_operator(LATEST)), registry_copy)
    reports = registry_copy / "reports"
    reports.mkdir()
    (reports / "drift.html").write_text("<html>drift</html>")
    (reports / "performance.html").write_text("<html>performance</html>")
    pd.DataFrame({"input": ["temperature_2m", "cloud_cover"], "score": [0.587, 0.0495], "threshold": [0.1, 0.1],
                  "drifted": [True, False]}).to_csv(reports / monitor.DRIFT_SCORES_FILE, index=False)
    return registry_copy


@pytest.fixture
def page(state, tmp_path):
    docs = tmp_path / "docs"
    path = live_page.write(docs, state, run_url=RUN, today=AS_OF + timedelta(days=1))
    return docs, path.read_text()


def test_the_page_names_the_latest_target_day_by_its_date_and_issue_date(page):
    _, text = page
    assert "2027-01-14" in sections(text)["Forecasts"] and "issued on 2027-01-13" in sections(text)["Forecasts"]
    assert "tomorrow" not in text.lower()


def test_the_page_has_every_section_and_says_what_day_its_as_of_with_a_link_to_that_run(page):
    _, text = page
    assert list(sections(text)) == ["Health checks", "Forecasts", "Errors", "Data drift", "Performance", "Retraining"]
    assert f"[daily run of 2027-01-13]({RUN})" in text
    assert 'data-as-of="2027-01-13"' in text  # for the check made when the page loads


def test_the_page_copies_both_reports_unchanged_and_links_them(page):
    docs, text = page
    assert (docs / "live" / "drift.html").read_text() == "<html>drift</html>"
    assert (docs / "live" / "performance.html").read_text() == "<html>performance</html>"
    assert "](live/drift.html)" in sections(text)["Data drift"]
    assert "](live/performance.html)" in sections(text)["Performance"]


def test_the_drift_summary_is_the_drift_scores_file(page):
    _, text = page
    drift = sections(text)["Data drift"]
    assert "| temperature_2m | 0.587 | 0.100 | yes |" in drift
    assert "| cloud_cover | 0.050 | 0.100 | no |" in drift
    assert "1 of 2 inputs drifted: temperature_2m." in drift


def test_the_health_checks_come_first_one_row_each_with_its_verdict_and_link(page):
    _, text = page
    checks = sections(text)["Health checks"]
    assert f"[Daily run]({RUN})" in checks and f"[Forecast]({RUN})" in checks
    assert "| ⚠️ | [Data drift](live/drift.html) |" in checks
    assert "[Accuracy (last 14 days)](live/performance.html)" in checks
    assert "[Retraining](" in checks


def test_errors_show_mape_by_operator_for_every_forecast_with_ungated_operators_marked(page):
    _, text = page
    errors = sections(text)["Errors"]
    assert "| Operator | model forecast | served forecast | naive forecast | operator forecast |" in errors
    # Served 100 MW, naive 110, operator forecast 105, against actuals of 100: 0%, 10% and 5%.
    assert "| ERCOT | 0.00 | 0.00 | 10.00 | 5.00 | 7 | 168 |" in errors
    assert "| SRP (not gated) |" in errors


def test_performance_summarizes_the_gated_operators_scores(page):
    _, text = page
    performance = sections(text)["Performance"]
    assert "| served forecast | 0.00 |" in performance and "| naive forecast | 10.00 |" in performance
    assert "5 of 5 gated operators" in performance


def test_retraining_shows_the_champion_the_latest_candidate_and_those_awaiting_approval(page):
    _, text = page
    retraining = sections(text)["Retraining"]
    assert "**Champion:** version 1" in retraining and "made without approval" in retraining
    assert "**Latest candidate:** version 4" in retraining and "beats the champion" in retraining
    assert "| Operator | version 4 | champion then (version 1) |" in retraining
    assert "- Version 4" in retraining and "- Version 3" in retraining
    assert "no approvals yet" in retraining


def test_after_an_approval_retraining_shows_who_approved_it(state, tmp_path):
    from datetime import datetime, timezone

    from grid_forecast import promote
    promote.approve(state, "3", approver="Brad", now=datetime(2027, 1, 11, 19, tzinfo=timezone.utc))
    text = live_page.write(tmp_path / "docs", state, today=AS_OF).read_text()
    retraining = sections(text)["Retraining"]
    assert "**Champion:** version 3, approved by Brad on 2027-01-11, replacing version 1." in retraining
    assert "| 3 | 1 | Brad | 2027-01-11 |" in retraining


def test_terms_link_to_the_glossary(page):
    _, text = page
    for linked in ["[champion](glossary.md#models)", "[candidate](glossary.md#models)",
                   "[served forecast](glossary.md#forecasts-and-their-yardsticks)",
                   "[yardsticks](glossary.md#forecasts-and-their-yardsticks)"]:
        assert linked in text, linked


def test_the_model_forecast_is_drawn_only_where_an_override_made_it_differ(state, tmp_path):
    plain = live_page.write(tmp_path / "plain", state, today=AS_OF).read_text()
    assert '"name":"served forecast"' in plain and '"name":"model forecast"' not in plain
    rows = batch.read_log(state)
    psco = (rows["operator"] == "PSCO") & (rows["target_day"] == LATEST)
    rows.loc[psco, "served_forecast"] = 90.0  # a review overrode PSCO's latest day
    batch.write_log(rows, state)
    overridden = live_page.write(tmp_path / "overridden", state, today=AS_OF).read_text()
    assert '"name":"model forecast"' in overridden


def test_without_a_live_branch_the_page_says_how_to_start_one(tmp_path):
    docs = tmp_path / "docs"
    (docs / "live").mkdir(parents=True)
    (docs / "live" / "drift.html").write_text("an old copy")
    text = live_page.write(docs, state=None).read_text()
    assert "no `live` branch yet" in text and "Daily forecast > Run workflow" in text
    assert not (docs / "live").exists()  # nothing left from an earlier build


def test_a_report_the_daily_job_hasnt_written_yet_isnt_linked(state, tmp_path):
    (state / "reports" / "performance.html").unlink()  # nothing scored yet on a new live branch
    docs = tmp_path / "docs"
    text = live_page.write(docs, state, run_url=RUN, today=AS_OF).read_text()
    assert "live/performance.html" not in text and not (docs / "live" / "performance.html").exists()
    assert f"[Accuracy (last 14 days)]({RUN})" in text
    assert "](live/drift.html)" in text
