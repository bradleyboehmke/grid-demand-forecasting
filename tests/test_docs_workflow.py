"""The docs workflow rebuilds the site, with the Live system page, after each daily run and approval;
the page judges the daily run again by the reader's clock when it loads."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text())


def script(job: dict) -> str:
    return "\n".join(step.get("run", "") for step in job["steps"])


def test_it_rebuilds_on_main_by_hand_and_after_each_daily_run_and_approval():
    triggers = workflow("docs.yml")[True]  # YAML 1.1 reads the key `on` as True
    assert triggers["push"]["branches"] == ["main"] and "workflow_dispatch" in triggers
    assert sorted(triggers["workflow_run"]["workflows"]) == sorted(
        [workflow("daily.yml")["name"], workflow("promote.yml")["name"]])


def test_only_a_successful_run_rebuilds_it_and_copies_made_from_the_template_skip_it():
    condition = workflow("docs.yml")["jobs"]["deploy"]["if"]
    assert "github.repository == 'bradleyboehmke/grid-demand-forecasting'" in condition
    assert "github.event.workflow_run.conclusion == 'success'" in condition


def test_it_writes_the_live_page_from_the_live_branch_before_the_strict_build():
    job = workflow("docs.yml")["jobs"]["deploy"]
    run = script(job)
    assert "uv sync --frozen --group docs" in run  # the whole project, not only the site's tool
    assert "git ls-remote --exit-code --heads origin live" in run
    page, build = run.index("grid_forecast.live_page"), run.index("mkdocs build --strict")
    assert page < build
    assert "--run-url" in run
    env = {k: v for step in job["steps"] for k, v in step.get("env", {}).items()}
    assert "github.event.workflow_run.html_url" in env["RUN_URL"]


def test_ci_writes_the_page_without_live_before_its_strict_build():
    run = script(workflow("ci.yml")["jobs"]["docs"])
    assert run.index("grid_forecast.live_page") < run.index("mkdocs build --strict")


def test_the_live_system_page_is_near_the_top_of_the_site_and_never_committed():
    site = yaml.load((ROOT / "mkdocs.yml").read_text(), Loader=yaml.BaseLoader)  # its !!python tags stay text
    assert site["nav"][1] == {"Live system": "live.md"}
    assert "javascripts/live.js" in site["extra_javascript"]
    ignored = (ROOT / ".gitignore").read_text().splitlines()
    assert "/docs/live.md" in ignored and "/docs/live/" in ignored


def test_the_page_load_script_judges_the_as_of_date_by_the_readers_clock():
    js = (ROOT / "docs" / "javascripts" / "live.js").read_text()
    assert "data-as-of" in js and "new Date()" in js
    assert "America/New_York" in js  # the issue time's date, as the as-of date is
    assert "const LATE_DAYS = 2;" in js and "const STOPPED_DAYS = 3;" in js  # healthy up to 1 day, broken after 2
