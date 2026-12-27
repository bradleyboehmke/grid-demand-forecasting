# Level 2: tests, CI, a container and an API

Google calls level 2 *CI/CD pipeline automation*. [Level 1](level-1.md) retrains the model on new data; level 2 also tests, packages and deploys new code whenever it changes. Continuous integration (CI) runs the tests on every change, and continuous delivery (CD) ships a change that passes.

This system takes the parts of Google's level 2 that a small team running one model needs: tests that CI runs on every change, and the API packaged in a container. It also adds something Google's level 2 doesn't ask for. A person reviews unusual forecasts and approves each new champion. The promotion gate checks one window and one metric, and a person can check what it can't, such as the season or news about an operator ([design document](../design.md#approved-promotion)).

## How level 2 works here

Level 2 is tagged `level-2-ci-cd`. It has a test suite that CI runs, an API that forecasts on request, and a container for the API. It also has an app for monitoring and reviewing forecasts, retraining whose candidates a person approves, and a [Live system](../live.md) page on this site with a health check for each part of the running system.

## Tests and CI

`uv run pytest` runs the tests in `tests/`, which cover each module in `src/grid_forecast/`, the notebooks, the config and the workflows. [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) runs on every pull request and every push to `main`. Its `test` job installs from the lock, checks that `requirements.txt` matches it, and runs the tests. Its `container` job builds the image, starts it with the level-0 model registered as champion, and asks it for a forecast. Its `docs` job builds this site in strict mode, so a broken link or a page missing from the navigation fails the job.

## The API

[`api.py`](../../src/grid_forecast/api.py) serves the champion's model forecast for one operator's target hour. Start it, then open `/docs` (in a Codespace, port 8000 is forwarded for you):

```bash
uv run uvicorn grid_forecast.api:app --port 8000
```

A request names an operator, a target day and a target hour, and nothing else. The API refuses anything more with a 422 (invalid request) error. It builds the features itself from the snapshot plus `data/live/`, with the same code as training and the daily batch job, after the same raw validation:

```bash
curl -X POST localhost:8000/forecast -H 'content-type: application/json' \
  -d '{"operator": "ERCOT", "target_day": "2026-11-30", "hour": 18}'
```

The response holds the model forecast and the naive forecast in MW, the end of the hour in UTC, and the champion's version. Hour 25 exists only on the day daylight saving time ends. If a target day's weather forecast or recent demand isn't on hand, you get a 404 that tells you to run the refresh. The service loads the champion and the data when it starts, from the same state folder as the pipeline, so run the training pipeline first. It validates the data then, and won't start if a batch rule fails. It keeps that champion and its data until it restarts, so restart it after a promotion or a refresh. Its answers don't go in the prediction log, because the daily job's forecast is the one the system stands behind. `GET /health` returns the champion's version.

In a notebook, `fastapi.testclient.TestClient(api.app)` calls the API with no server.

## The container

The [`Dockerfile`](../../Dockerfile) packages the API with the code, `config/` and the snapshot. The model isn't in the image, so you mount a state folder at `/state` that holds a registry with a champion. That can be the repository after the training pipeline has run, or a checkout of the `live` branch:

```bash
docker build -t grid-forecast .
docker run --rm -p 8000:8000 -v "$PWD:/state" grid-forecast
```

Add `-v "$PWD/data/live:/app/data/live"` to serve days after the snapshot. MLflow records where each model's files are as an absolute path. The registry ignores that and loads the champion from wherever its state folder is now. That's why a folder written on the schedule's runner still works when you mount it at `/state`.

## The app: monitoring, the review queue and approvals

[`app/`](../../app/streamlit_app.py) is a Streamlit app (a web app written in Python) with three pages. Start it, then open port 8501 (in a Codespace, it's forwarded for you):

```bash
uv run streamlit run app/streamlit_app.py
```

The app reads the prediction log from the same state folder as the batch job. To fill a log from the snapshot, register a champion, then replay the daily job over the snapshot's last four weeks:

```bash
uv run python -m grid_forecast.pipeline
uv run python -m grid_forecast.batch --since 2026-11-02 --today 2026-11-29
```

**Monitoring** shows each operator's MAPE (mean absolute percentage error) over its most recent scored target days. It covers the model forecast, the served forecast and both yardsticks, the naive and operator forecasts. It also plots each day's MAPE over time, one panel per operator. Under the panels, it compares the model forecast's MAPE with the served forecast's on reviewed days that have been scored, so you can see whether reviews helped.

**Review queue** lists operator target days that aren't scored yet and need a person's look. A day lands here when its model forecast differs from the operator forecast by more than 15%, the threshold in [`config/review.yaml`](../../config/review.yaml). The difference is the day's mean hourly gap between the two, as a share of the model forecast. EIA posts the operator forecast before the issue time, and the refresh fetches it for tomorrow. Pick a day to see the model, operator and naive forecasts hour by hour, then make one of two decisions:

- **Accept**: the model forecast stays the served forecast.
- **Override**: the operator forecast becomes the served forecast for every hour of that operator's target day that has one. The model forecast stays in the log.

One review covers one operator's whole target day, and each day is reviewed once. Decisions go to `predictions/reviews.parquet` beside the prediction log: the operator, the target day, the decision, the difference, the reviewer's name and the time. The logic lives in [`review.py`](../../src/grid_forecast/review.py), and the pages only display it. PSCO waits in the queue every day, because its operator forecast has run 20 to 29% low since spring 2026. Accepting is the right call there. The queue still asks because it can't tell which forecast is wrong, only that the two disagree, and a person can.

**Approvals** is covered under [retraining and approved promotion](#retraining-and-approved-promotion), below.

## Retraining and approved promotion

The schedule retrains every Monday on the `live` branch with `--await-approval`. It decides from the registry, not the clock: a run retrains when no pipeline run has registered a version since the latest Monday (UTC). GitHub can start a scheduled run hours late, so a Monday run that starts after midnight UTC, or one that fails, is caught up by the next day's run ([#42](https://github.com/bradleyboehmke/grid-demand-forecasting/issues/42)). To retrain now anyway, run the daily workflow by hand with **retrain** ticked. As at level 1, the candidate is registered, and the promotion gate's decision is logged and tagged on it. What changes is that a candidate that passes no longer becomes champion on its own. It waits for a person to approve it. The run's summary on the Actions page shows the scores, the gate's reason and the candidate's version. The first champion is the one exception. With no champion to replace, the first candidate that passes becomes champion right away, so a new `live` branch can forecast.

To approve a candidate, run [`.github/workflows/promote.yml`](../../.github/workflows/promote.yml) by hand (Actions > Promote a candidate > Run workflow, or `gh workflow run promote.yml -f version=7`). The workflow moves the `champion` alias in the `live` branch's registry and pushes `live`. The next daily run forecasts with the new champion. The workflow refuses a version that failed the gate, a version that isn't in the registry, and the current champion. To roll back, approve an earlier version. The gate decided on each version when it was trained, against the champion of that day. Approving an older version picks it over the current champion without comparing the two again, so check the runs in the MLflow UI first. Each approval adds a row to `approvals.csv` on `live`: the version, the one it replaced, who approved it and when. The workflow shares the daily job's concurrency group, which lets only one of them run at a time, so the two never push `live` at once.

The app's **Approvals** page puts the evidence and the decision in one place. It shows the champion and who approved it. For each candidate awaiting approval, it shows the holdout MAPE by operator beside the champion's and the yardsticks, and the gate's checks and reason. Candidates that failed the gate are listed apart, with the reason, and can't be approved. Below them are the earlier champions you can roll back to and the history from `approvals.csv`. Before you approve a version whose gate decision was made against a champion other than today's, the page says so. That happens with an older candidate or a rollback. Where **Approve** acts depends on one setting:

- With `GRID_FORECAST_GITHUB_TOKEN` set to a GitHub token that may run workflows, it dispatches `promote.yml`, as above. The approval happens on `live` in the name of the token's owner, and the page shows it once you pull `live` again. A fine-grained token needs *Actions: read and write* on the repository. The page uses only this variable, never a Codespace's own `GITHUB_TOKEN`, so trying out the page never runs the real workflow by accident.
- Without it, it approves in the app's own state folder, as `grid_forecast.promote` does. On a clone of `live`, that change reaches `live` only once someone commits and pushes it, and the page warns you of that.

The logic is in [`promote.py`](../../src/grid_forecast/promote.py); the page only shows it.

On a local registry, the same steps are:

```bash
uv run python -m grid_forecast.pipeline --await-approval
uv run python -m grid_forecast.promote 2 --approver "your name"
```

Without `--await-approval`, the pipeline promotes as at level 1, so a fresh copy still goes from training to serving in one step.

## Failure scenarios

The labs of stages 2 to 6 and 8 use seven failure scenarios, each a way to break the system on purpose:

- an invalid-data batch that raw validation stops
- a candidate that wins overall but fails the promotion gate
- an API request shaped like the model's features
- a drifted batch
- a cold snap that degrades the champion's forecasts
- a change that turns CI red
- a variant trained on observed weather that looks better offline and is worse in production

Each one is a single command and runs in a state folder of its own. Its README says what breaks and where to look ([`scenarios/`](../../scenarios/README.md)):

```bash
uv run python -m grid_forecast.scenarios cold-snap
```
