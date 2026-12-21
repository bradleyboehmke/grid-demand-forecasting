# API schema mismatch: a client that posts the model's features

**Stage 4, deployment.** The API refuses a request shaped like the model's input, with a 422 that names every problem.

```bash
uv run python -m grid_forecast.scenarios api-schema-mismatch
```

The scenario registers the level-0 model as champion, starts the API in-process, and posts [`request.json`](request.json): the model's 14 features for ERCOT's target hour 18 on 2026-11-30, with the values training used. It's what a client sends when it treats the API as the model. Then it posts what the API's schema asks for, the same hour as `{"operator": "ERCOT", "target_day": "2026-11-30", "hour": 18}`.

## What breaks

The first request gets a **422**. FastAPI checks the body against the schema, `ForecastRequest` in [`api.py`](../../src/grid_forecast/api.py), before any model code runs, and lists every problem:

- `missing: body.target_day`: the schema needs the target day, and the features don't carry it (only `day_of_week` and `day_of_year`).
- `extra_forbidden` for each of the other 12 features. The schema forbids extra fields, so a client that sends features learns at once that the API doesn't take them.

The second request gets a **200** and the champion's forecast for that hour, about 51,000 MW.

The API's schema is not the model's features. The service builds the features itself with the same code as training ([`features.py`](../../src/grid_forecast/features.py)), so a client can't send features computed some other way, and training and serving can't drift apart.

## Where to look

- **The 422's body**: the command prints it. Each problem has a `type` and a `loc`.
- **The schema**: start the API (`uv run uvicorn grid_forecast.api:app --port 8000`, with a champion in the registry) and open `localhost:8000/docs`. Then send the file yourself:

  ```bash
  curl -X POST localhost:8000/forecast -H 'content-type: application/json' -d @scenarios/api-schema-mismatch/request.json
  ```

To try: remove `extra="forbid"` from `ForecastRequest` and run it again. Only `target_day` is reported; the extra features are silently ignored.
