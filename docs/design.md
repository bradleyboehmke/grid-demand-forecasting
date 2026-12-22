# Design document

What the system is for, the decisions that shape it, and why each was made. The [architecture diagrams](architecture.md) show how the parts fit; the [model card](model-card.md) describes the model. A decision narrow enough to fit one page has its own record in [`adr/`](adr/index.md). Terms like *issue time* and *gated operator* are defined in [`GLOSSARY.md`](../GLOSSARY.md).

## The problem and its constraints

Each day at the issue time, forecast every target hour of the next target day's electricity demand for six U.S. grid operators, then score each forecast against the actuals and against the operator's own forecast. The system is the reference system for the Designing ML Systems path and BANA 7075: students build, run and break it across eight stages, from framing to a teardown of the whole system.

That purpose sets the constraints every decision below answers to:

- **Free, with no accounts or keys.** Every student must run it in free Colab or a Codespace. Data comes from EIA and Open-Meteo, which need no key; state lives in files, not services.
- **Reproducible.** A lesson written in January must give the same numbers in April. What lessons run against can't change during a term.
- **Real.** Real data with its real mess, real operator forecasts to compare with, and a real daily schedule, so monitoring has something true to show.
- **Small.** Levels 0 and 1 must run end to end in free Colab in under five minutes, the test set for the 2027-01-15 go/no-go. Each tool is one a student meets once and can read in an afternoon.
- **Built in maturity order.** Level 0 (manual), level 1 (pipeline), then level 2 (tests, container, approval). Each level is tagged once it is finished (`level-0-manual` and `level-1-pipeline` so far), so stage 1 can show what each level adds.

## The forecast definition

**Decision.** At the issue time, 13:00 US Eastern, forecast each operator's next calendar day in its own local time, every hour as EIA numbers it: 1 to 24, or 23 and 25 on the days daylight saving time starts and ends (never in Phoenix). Features use demand from 48 hours or more before each target hour, the weather forecast made 48 hours before it, and the calendar. Each forecast is scored once, the day after its target day, against demand as first reported then.

**Why.**

- **A fixed issue time** makes "what was known when" one rule for every operator, in training and in production. It is early afternoon in the east, when a day-ahead forecast is still useful, and after EIA has posted the operator forecasts the review queue compares with.
- **The operator's local day** is the day the operator plans and EIA reports in. A UTC day would split each operator's evening across two target days.
- **A single 48-hour lag** is safe for every target hour. The latest target hour, the last of the day in the Pacific time zone, ends 38 hours after the issue time (39 on the day daylight saving time ends), so demand 48 hours before any target hour ended at least 9 hours before the issue time, with time for EIA to report it. One lag for every hour also needs no bookkeeping per hour, and [`tests/test_features.py`](../tests/test_features.py) checks that no feature reads past it.
- **Scoring once, against first-reported demand,** fixes a score when it is made. EIA revises recent hours, and rescoring after each revision would move scores already shown in the app. Revisions are a lesson for stages 2 and 5, not part of scoring.

**Alternatives considered.**

- *Forecast a UTC day:* rejected, it splits operators' local days and doesn't match EIA's hour numbers.
- *Lags as short as each hour allows (from 12 hours for PJM's first target hour up to 39 for the Pacific's last):* rejected. Small gains, a rule per hour, and the easiest place for leakage to creep in.
- *Rescore when actuals are revised:* rejected, scores would change after a person had acted on them.

**Consequences.** For its early target hours the model forecasts without the most recent day and a half of demand, which costs accuracy on days that turn sharply, such as a cold front's arrival. The ERCOT and PJM operator forecasts, made with data the model doesn't have, such as the most recent hours of demand, beat it.

## The weather points

**Decision.** One city per operator stands in for the operator's weather, chosen at its load center, not simply its largest city: Dallas-Fort Worth (ERCOT), Philadelphia (PJM), Denver (PSCO), Las Vegas (NEVP), Sacramento (CAISO) and Phoenix (SRP). The list and reasons are in [`config/operators.yaml`](../config/operators.yaml).

**Why.**

- **One point is the simplest thing that works,** and the [Data page](data.md#the-operators) says it is a simplification. One Open-Meteo request per operator stays inside the free API's rate limit, and a student can see the whole weather input on one chart.
- **The load center, not the largest city,** because the largest city can be another operator's: Los Angeles is served by LADWP, not CAISO, and Chicago sits at PJM's western edge.
- **Each point was checked.** [`scripts/weather_point_check.py`](../scripts/weather_point_check.py) fits each operator's daily demand to its point's heating and cooling degree-days. Every fit has R² of 0.71 or more, so no city was swapped ([Data](data.md#weather-point-check)).

**Alternatives considered.**

- *Several points per operator, weighted by population or load:* rejected for now. More requests against the rate limit, a weighting to choose and defend, and little to teach that one point doesn't. A lab can try it.
- *San Jose for CAISO:* not yet compared; Open-Meteo's rate limit refused the download on the day of the check. The script compares it with one flag.

**Consequences.** One point fits PJM, which spans 13 states and the District of Columbia, worst in principle, and CAISO, which spans several climates, worst in the check (R² 0.71). Weather that misses the point, such as a storm elsewhere in the territory, is invisible to the model.

## Weather forecasts, never observed weather

**Decision.** The model trains and forecasts on the weather forecast made 48 hours before each hour, from Open-Meteo's Previous Runs API. Observed weather is kept only for stage 8's flawed variant and the weather-point check. The full record is [ADR 0001](adr/0001-weather-from-previous-runs-archive.md).

**Why.** At the issue time, the target day hasn't happened: the only weather that exists is a forecast. A model trained on observed weather learns from inputs cleaner than any it will get, scores better offline and forecasts worse in production. Stage 8's [failure scenario](../scenarios/observed-weather/README.md) shows it passing the promotion gate.

**Consequences.** Weather forecasts, and so training rows, start 2024-02-01, where that archive becomes complete, two months after demand starts.

## The raw snapshot

**Decision.** A fixed copy of the raw data, 2023-12-01 to 2026-11-30, is committed to `main` under `data/snapshot/` as Parquet, without Git LFS, and re-cut between terms. Rows keep EIA's own columns and values: missing hours, repeated local times, zeros and negatives stay in. A refresh fetches what arrived since into `data/live/`, which `main` never holds.

**Why.** Lessons and labs need data that doesn't move during a term. Raw rows give validation something real to find: NEVP's ten-times spikes and PSCO's negative hours are EIA's, not planted. The files are small enough for git, and a clone needs no LFS setup in Colab.

**Alternatives considered.** *Clean the data before committing it:* rejected, stage 2 would have nothing to validate. *Fetch fresh data in every notebook:* rejected, numbers would change from week to week and labs couldn't state their results.

## The promotion gate

**Decision.** A candidate may become champion only if, over the most recent six weeks:

1. its MAPE averaged over the gated operators is lower than the champion's, and
2. no gated operator's MAPE is more than 10% worse than the champion's, relative: 3.0% may rise to 3.3%, no further.

The naive forecast and each operator forecast are reported beside the scores as yardsticks and never decide. SRP is forecast and monitored but not gated. The settings are in [`config/gate.yaml`](../config/gate.yaml) and [`config/operators.yaml`](../config/operators.yaml).

**Why.**

- **Against the champion, not a yardstick.** ERCOT's and PJM's operator forecasts are likely unbeatable even with a weather forecast. A gate requiring the model to beat them would refuse every candidate.
- **An average and a floor per operator.** An average alone lets a candidate trade one operator's forecasts for another's. The [gate-failure scenario](../scenarios/gate-failure/README.md) is exactly that: better overall, worse for NEVP, refused.
- **Relative, not in percentage points.** ERCOT's model forecast sits near 3% and PSCO's near 6%. A fixed number of points would be loose for one and tight for the other.
- **Six weeks.** Long enough to cover every day of the week several times; short enough to be recent. It is also the holdout, so the gate and the model card report the same scores.
- **SRP out of the gate.** From spring 2026 SRP's demand and its own forecast disagree by 20 to 35%, and nobody can tell which is wrong. Gating on numbers nobody trusts would let bad data decide promotions.

**Alternatives considered.**

- *Gate on beating the operator forecast:* rejected, as above.
- *Mean MAPE only:* rejected, it permits trading operators off.
- *A statistical test of the difference:* rejected for now. Six weeks of hourly errors are strongly autocorrelated, so a naive test overstates confidence, and a correct one is beyond what stage 3 teaches.

**Consequences.** The window is one season. A late-autumn gate can't see how a candidate does in a summer peak or a cold snap. Leaving SRP out means a candidate can make SRP much worse and still pass; the [model card](model-card.md#errors-by-operator) records that choice.

## Approved promotion

**Decision.** From level 2, scheduled retraining registers each candidate and tags it with the gate's decision, but a candidate that passes only waits. A person makes it champion by running [`promote.yml`](../.github/workflows/promote.yml) with its version. Only a version that passed can be approved. Approving an earlier version is a rollback. The first champion of a new registry is made without approval, so a fresh `live` branch can forecast. Each approval is a row in `approvals.csv`.

**Why.** The gate checks one window and one metric; a person can check what it can't, such as the season, the data behind the run, or news about an operator. Approval also makes someone answerable for each change of champion. At level 1 the gate promotes on its own, which is the contrast stage 1 teaches.

**Consequences.** A gate decision is made against the champion of the day the candidate was trained. Approving an older version chooses it over today's champion without a fresh comparison, so the approver should read the runs in MLflow first. Until someone approves, a better candidate sits unused.

## The `live` branch

**Decision.** The daily schedule ([`daily.yml`](../.github/workflows/daily.yml)) commits everything it produces to an orphan branch, `live`: the refreshed data, the prediction log, the MLflow database and every candidate model, approvals, and the latest reports. `main` never changes on the schedule. Only the original repository runs it; a copy made from the template opts in by editing one line.

**Why.**

- **`main` stays fixed.** Its snapshot and precomputed artifacts are what lessons run against, so they must not move each day.
- **No service and no account.** Git is the only storage every student already has. A hosted MLflow server, a database or a cloud bucket would each need an account and a key.
- **The history is the audit trail.** Each day is one commit, so what the system knew and forecast on any day can be checked out.
- **The schedule stays on.** GitHub turns off scheduled workflows in a repository with no activity for 60 days. A daily commit is activity.
- **Orphan,** so it shares no history with `main`, and checking it out gives only the system's state.

**Alternatives considered.**

- *Commit to `main`:* rejected, the snapshot would drift and the daily commits would bury the code's history.
- *GitHub Actions artifacts:* rejected, they expire and can't be read as a registry by the next run.
- *A hosted MLflow server or cloud storage:* rejected, it needs accounts, keys and money.

**Consequences.** `mlflow.db` and the model files are binary and grow in the branch with each retraining. MLflow records absolute paths, which differ between the runner, a clone and the container, so the registry loads the champion from wherever its state folder is now ([`registry.py`](../src/grid_forecast/registry.py)). The daily and promote workflows share one concurrency group so they never push `live` at once. The schedule runs at 18:00 UTC, which is 13:00 Eastern in winter and 14:00 in summer; cron has no time zones.

## The model

**Decision.** One LightGBM model for all six operators, with fixed settings and no tuning ([`config/model.yaml`](../config/model.yaml)), explained with SHAP.

**Why.** Gradient-boosted trees are strong on tabular data with little preparation, and LightGBM trains on three years of hourly rows in seconds on Colab's two cores. One model, with `operator` as a feature, is one file to register, serve and monitor. Fixed settings keep the system about operations, not tuning, and give labs one value at a time to change.

**Alternatives considered.** *One model per operator:* rejected, six of everything to register and gate, for little gain at this size. *A deep or sequence model:* rejected, slower on free hardware and harder to explain in a lesson about the system around it.

## Model forecast, served forecast and the review queue

**Decision.** The prediction log keeps two forecasts for every hour: the model forecast and the served forecast. They are the same unless a person reviewing that operator's target day overrides it with the operator forecast. A day waits for review when the model forecast differs from the operator forecast by more than 15% of the model forecast on average ([`config/review.yaml`](../config/review.yaml)). Both forecasts are scored.

**Why.** A person should look where the model and the operator disagree most, because that is where one of them is likely wrong. Keeping both forecasts, and scoring both, shows whether reviews help, rather than assuming they do. The model forecast is the scale because it is never zero, and the operator forecast sometimes is.

**Consequences.** PSCO waits in the queue every day, because its operator forecast has run 20 to 29% low since spring 2026. Accepting is right there, and the queue shows a person why it still asks.

## Tools and where they run

**Decision.** MLflow on SQLite for runs and the registry, Great Expectations 1.x for validation and Data Docs, Evidently for drift and performance reports, FastAPI in a Docker image for requests, Streamlit for monitoring and review, pytest and GitHub Actions for CI, Material for MkDocs on GitHub Pages for this documentation. `uv` with `uv.lock` pins everything; Colab installs only the direct dependencies ([ADR 0002](adr/0002-colab-installs-direct-pins-only.md)).

**Why.** Each is free, open source, runs from files with no server to manage, and is a tool students will meet at work. SQLite keeps the registry in one file that git can carry on `live`. Direct dependencies are pinned to Colab's preinstalled versions where Colab has them, so notebooks start fast.

**Consequences.** Everything a run writes goes in one state folder (the repository, or the folder `GRID_FORECAST_STATE` names), which the schedule, the container and the [precomputed artifacts](../artifacts/README.md) all use the same way. No component scales past one machine, which this problem never needs. Material for MkDocs reaches end of life on 2027-05-05; it is pinned, and a pinned static build keeps working after that. Its successor, Zensical, reads the same `mkdocs.yml`, so moving to it is a configuration change, made when it's needed.
