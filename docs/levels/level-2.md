# Level 2: tests, CI, a container and an API

Level 2 is being built ([#1](https://github.com/bradleyboehmke/grid-demand-forecasting/issues/1)). So far it has a test suite that CI runs, an API that forecasts on request, a container for it, an app for monitoring and reviewing forecasts, and retraining whose candidates a person approves.

## Tests and CI

`uv run pytest` runs the tests in `tests/`, which cover each module in `src/grid_forecast/`, the notebooks, the config and the workflows. [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) runs on every pull request and every push to `main`. Its `test` job installs from the lock, checks that `requirements.txt` matches it, and runs the tests. Its `container` job builds the image, starts it with the level-0 model registered as champion, and asks it for a forecast. Its `docs` job builds this site strictly, so a broken link or a page missing from the navigation fails it.

## The API

[`api.py`](../../src/grid_forecast/api.py) serves the champion's model forecast for one operator's target hour. Start it, then open `/docs` (in a Codespace, port 8000 is forwarded):

```bash
uv run uvicorn grid_forecast.api:app --port 8000
```

A request names an operator, a target day and a target hour, and nothing else; anything more is refused with a 422. The service builds the features itself, with the same code as training and the daily batch job, from the snapshot plus `data/live/`:

```bash
curl -X POST localhost:8000/forecast -H 'content-type: application/json' \
  -d '{"operator": "ERCOT", "target_day": "2026-11-30", "hour": 18}'
```

The answer carries the model forecast and the naive forecast in MW, the hour's end in UTC, and the champion's version. Hour 25 exists only on the day daylight saving time ends. A target day whose weather forecast or recent demand isn't on hand gets a 404 that says to run the refresh. The service loads the champion when it starts, from the same state folder as the pipeline, so run the training pipeline first. It keeps the champion and the data it loaded until it restarts, so restart it after a promotion or a refresh. Its answers aren't written to the prediction log: the daily job's forecast is the one the system stands behind. `GET /health` names the champion's version.

In a notebook, `fastapi.testclient.TestClient(api.app)` calls the API with no server.

## The container

The [`Dockerfile`](../../Dockerfile) packages the API with the code, `config/` and the snapshot. The model isn't in the image: mount a state folder that holds a registry with a champion at `/state`, such as the repository after the training pipeline has run, or a checkout of the `live` branch:

```bash
docker build -t grid-forecast .
docker run --rm -p 8000:8000 -v "$PWD:/state" grid-forecast
```

Add `-v "$PWD/data/live:/app/data/live"` to serve days after the snapshot. MLflow records where each model's files are as an absolute path; the registry loads the champion from wherever its state folder is now, so a folder written on the schedule's runner and mounted at `/state` still works.

## The app: monitoring and the review queue

[`app/`](../../app/streamlit_app.py) is a Streamlit app with two pages. Start it, then open port 8501 (in a Codespace, it is forwarded):

```bash
uv run streamlit run app/streamlit_app.py
```

It reads the prediction log from the same state folder as the batch job. To fill one on the snapshot, register a champion and replay the daily job over the snapshot's last four weeks:

```bash
uv run python -m grid_forecast.pipeline
uv run python -m grid_forecast.batch --since 2026-11-02 --today 2026-11-29
```

**Monitoring** shows each operator's MAPE over the most recent scored target days for the model forecast, the served forecast and both yardsticks, and each day's MAPE over time, one panel per operator. Under them, for reviewed days that have been scored, it compares the model forecast's MAPE with the served forecast's. That shows whether reviews helped.

**Review queue** lists operator target days that aren't scored yet and whose model forecast differs from the operator forecast by more than the threshold in [`config/review.yaml`](../../config/review.yaml), 15%. The difference is the day's mean hourly gap between the two, as a share of the model forecast. The operator forecast comes from EIA, which posts it before the issue time; the refresh fetches it for tomorrow. Pick a day to see the model, operator and naive forecasts hour by hour, then:

- **Accept**: the model forecast stays the served forecast.
- **Override**: the operator forecast becomes the served forecast for every hour of that operator's target day that has one. The model forecast stays in the log.

One review covers one operator's whole target day, and each day is reviewed once. Decisions go to `predictions/reviews.parquet` beside the prediction log: the operator, the target day, the decision, the difference, the reviewer's name and the time. The logic is in [`review.py`](../../src/grid_forecast/review.py); the pages only show it. PSCO waits in the queue every day, because its operator forecast has run 20 to 29% low since spring 2026. Accepting is the right call there, and the queue shows why it still asks.

## Retraining and approved promotion

The schedule retrains every Monday on the `live` branch with `--await-approval`. The candidate is registered and the promotion gate's decision is logged and tagged on it, as at level 1, but a candidate that passes no longer becomes champion on its own: it waits for a person. The run's summary on the Actions page shows the scores, the gate's reason and the candidate's version. The only exception is the first champion: with none to replace, the first candidate that passes becomes champion, so a new `live` branch can forecast.

To approve a candidate, run [`.github/workflows/promote.yml`](../../.github/workflows/promote.yml) by hand (Actions > Promote a candidate > Run workflow, or `gh workflow run promote.yml -f version=7`). It moves the `champion` alias in the `live` branch's registry and pushes `live`; the next daily run forecasts with it. A version that failed the gate, a version not in the registry, or the current champion is refused. Approving an earlier version rolls back. The gate's decision on a version is the one made when it was trained, against the champion of that day: approving an older version chooses it over the current champion without comparing the two again, so check the runs in the MLflow UI first. Each approval adds a row to `approvals.csv` on `live`: the version, the one it replaced, who approved it and when. The workflow shares the daily job's concurrency group, so the two never push `live` at once.

On a local registry, the same step is

```bash
uv run python -m grid_forecast.pipeline --await-approval
uv run python -m grid_forecast.promote 2 --approver "your name"
```

Without `--await-approval`, the pipeline promotes as at level 1, so a fresh copy still goes from training to serving in one step.

## Failure scenarios

Seven ways to break the system on purpose, for the labs of stages 2 to 6 and 8: an invalid-data batch that raw validation stops, a candidate that wins overall but fails the promotion gate, an API request shaped like the model's features, a drifted batch, a cold snap that degrades the champion's forecasts, a change that turns CI red, and a variant trained on observed weather that looks better offline and is worse in production. Each is one command, runs in a state folder of its own, and has a README saying what breaks and where to look ([`scenarios/`](../../scenarios/README.md)):

```bash
uv run python -m grid_forecast.scenarios cold-snap
```
