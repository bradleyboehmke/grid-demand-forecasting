# Design document

This page says what the system is for, which decisions shape it, and why each was made. The [architecture diagrams](architecture.md) show how the parts fit, and the [model card](model-card.md) describes the model. A decision narrow enough to fit one page has its own record in [`adr/`](adr/index.md). Terms like *issue time* and *gated operator* are defined in [`GLOSSARY.md`](../GLOSSARY.md).

## The problem and its constraints

Each day at the issue time, the system forecasts electricity demand for every target hour of the next target day, for six U.S. grid operators. Once the actuals arrive, it scores each forecast against them and against the operator's own forecast. It's the reference system for the Designing ML Systems path and BANA 7075. Students build, run and break it across eight stages, from framing the problem to a teardown of the whole system.

That purpose sets the constraints every decision below answers to:

- **Free, with no accounts or keys.** Every student must be able to run it in free Colab or a Codespace. Data comes from EIA and Open-Meteo, which need no key, and state lives in files rather than services.
- **Reproducible.** A lesson written in January must give the same numbers in April, so what lessons run against can't change during a term.
- **Real.** It uses real data with its real mess, real operator forecasts to compare with, and a real daily schedule, so monitoring has something true to show.
- **Small.** Levels 0 and 1 must run end to end in free Colab in under five minutes. The go/no-go review on 2027-01-15 checks this. A student meets each tool in only one stage, so each has to be small enough to learn in an afternoon.
- **Built in maturity order.** Level 0 (manual) comes first, then level 1 (pipeline), then level 2 (tests, container, approval). Each level is tagged once it's finished (`level-0-manual` and `level-1-pipeline` so far), so stage 1 can show what each level adds.

## The forecast definition

**Decision.** At the issue time, 13:00 US Eastern, forecast each operator's next calendar day in its own local time. Hours are numbered as EIA numbers them: 1 to 24, or 1 to 23 and 1 to 25 on the days daylight saving time starts and ends (never in Phoenix). Features, the model's inputs, use demand from 48 hours or more before each target hour, the weather forecast made 48 hours before it, and the calendar. Each forecast is scored once, the day after its target day, against demand as first reported then.

**Why.**

- **A fixed issue time** makes "what was known when" one rule for every operator, in training and in production. It's early afternoon in the east, when a day-ahead forecast is still useful. It's also after EIA has posted the operator forecasts that the review queue compares with.
- **The operator's local day** is the day the operator plans in and EIA reports in. A UTC day would split each operator's evening across two target days.
- **A single 48-hour lag** is safe for every target hour. (The lag is how far back a demand feature reaches.) The latest target hour is the last hour of the day in the Pacific time zone, and it ends 38 hours after the issue time (39 on the day daylight saving time ends). So demand from 48 hours before any target hour ended at least 9 hours before the issue time, which gives EIA time to report it. One lag for every hour also means no per-hour bookkeeping, and [`tests/test_features.py`](../tests/test_features.py) checks that no feature reads past it.
- **Scoring once, against first-reported demand,** fixes each score when it's made. EIA revises recent hours, and rescoring after each revision would move scores already shown in the app. Revisions are a lesson for stages 2 and 5, not part of scoring.

**Alternatives considered.**

- *Forecast a UTC day:* rejected, because it splits operators' local days and doesn't match EIA's hour numbers.
- *Lags as short as each hour allows (from 12 hours for PJM's first target hour up to 39 for the Pacific's last):* rejected. The gain is small, each hour needs its own rule, and per-hour rules are where leakage most often creeps in. Leakage is a feature reading data that wouldn't exist yet at the issue time.
- *Rescore when actuals are revised:* rejected, because scores would change after a person had acted on them.

**Consequences.** For its early target hours, the model forecasts without the most recent day and a half of demand. That costs accuracy on days that turn sharply, such as when a cold front arrives. The ERCOT and PJM operator forecasts beat the model, because they use data it doesn't have, such as the most recent hours of demand.

## The weather points

**Decision.** One city per operator, its weather point, stands in for the operator's weather. Each is chosen at the operator's load center, where its demand concentrates, rather than at its largest city: Dallas-Fort Worth (ERCOT), Philadelphia (PJM), Denver (PSCO), Las Vegas (NEVP), Sacramento (CAISO) and Phoenix (SRP). The list and reasons are in [`config/operators.yaml`](../config/operators.yaml).

**Why.**

- **One point is the smallest design that works,** and the [Data page](data.md#the-operators) says it's a simplification. One Open-Meteo request per operator stays inside the free API's rate limit, and a student can see the whole weather input on one plot.
- **The load center, not the largest city,** is the point because the largest city can belong to another operator. Los Angeles is served by LADWP, not CAISO, and Chicago sits at PJM's western edge.
- **Each point was checked.** [`scripts/weather_point_check.py`](../scripts/weather_point_check.py) fits each operator's daily demand to its point's heating and cooling degree-days, a measure of how far each day's temperature sat below or above a comfortable base. Every fit has an R² of 0.71 or more, so no city was swapped ([Data](data.md#weather-point-check)). R² is the share of the day-to-day variation in demand that the fit explains.

**Alternatives considered.**

- *Several points per operator, weighted by population or load:* rejected for now. It would mean more requests against the rate limit and a weighting to choose and defend, and it teaches little that one point doesn't. A lab can try it.
- *San Jose for CAISO:* not yet compared, because Open-Meteo's rate limit refused the download on the day of the check. The script can compare it with one flag.

**Consequences.** In principle, one point fits PJM worst, because PJM spans 13 states and the District of Columbia. In the check, CAISO, which spans several climates, fit worst (R² 0.71). The model can't see weather that misses the point, such as a storm elsewhere in the territory.

## Weather forecasts, never observed weather

**Decision.** The model trains and forecasts on the weather forecast made 48 hours before each hour, from Open-Meteo's Previous Runs API. Observed weather is kept only for stage 8's flawed variant and the weather-point check. [ADR 0001](adr/0001-weather-from-previous-runs-archive.md) has the full record.

**Why.** At the issue time, the target day hasn't happened yet, so the only weather that exists is a forecast. A model trained on observed weather learns from inputs cleaner than any it will get. It scores better offline and forecasts worse in production. In stage 8's [failure scenario](../scenarios/observed-weather/README.md), a model like that passes the promotion gate.

**Consequences.** Weather forecasts start 2024-02-01, when that archive becomes complete, so training rows start there too. That's two months after demand starts.

## The raw snapshot

**Decision.** A fixed copy of the raw data, 2023-12-01 to 2026-11-30, is committed to `main` under `data/snapshot/` as Parquet. It doesn't use Git LFS (Git Large File Storage), and it's re-cut between terms. Rows keep EIA's own columns and values, so missing hours, repeated local times, zeros and negatives stay in. A refresh fetches what arrived since into `data/live/`, which `main` never holds.

**Why.** Lessons and labs need data that doesn't move during a term. Raw rows give validation something real to find: NEVP's ten-times spikes and PSCO's negative hours come from EIA, and nobody planted them. The files are small enough for git, so a clone needs no LFS setup in Colab.

**Alternatives considered.** *Clean the data before committing it:* rejected, because stage 2 would have nothing to validate. *Fetch fresh data in every notebook:* rejected, because numbers would change from week to week and labs couldn't state their results.

## The promotion gate

**Decision.** A candidate may become champion only if, over the most recent six weeks:

1. its MAPE (mean absolute percentage error) averaged over the gated operators is lower than the champion's, and
2. no gated operator's MAPE is more than 10% worse than the champion's, measured relative to it, so a MAPE of 3.0% may rise to 3.3% and no further.

The naive forecast and each operator forecast are reported beside the scores as yardsticks, but they never decide a promotion. SRP is forecast and monitored but not gated. The settings are in [`config/gate.yaml`](../config/gate.yaml) and [`config/operators.yaml`](../config/operators.yaml).

**Why.**

- **Against the champion, not a yardstick.** The model likely can't beat ERCOT's and PJM's operator forecasts, even with a weather forecast. A gate that required it to beat them would refuse every candidate.
- **An average and a floor per operator.** An average alone lets a candidate trade one operator's forecasts for another's. The [gate-failure scenario](../scenarios/gate-failure/README.md) does exactly that: its candidate is better overall but worse for NEVP, so the gate refuses it.
- **Relative, not in percentage points.** ERCOT's model forecast has a MAPE near 3%, and PSCO's is near 6%. A fixed number of points would be loose for one and tight for the other.
- **Six weeks.** That's long enough to cover every day of the week several times and short enough to stay recent. It's also the holdout, the weeks held back from training, so the gate and the model card report the same scores.
- **SRP out of the gate.** From spring 2026, SRP's demand and its own forecast disagree by 20 to 35%, and nobody can tell which is wrong. Gating on numbers nobody trusts would let bad data decide promotions.

**Alternatives considered.**

- *Gate on beating the operator forecast:* rejected for the reason above.
- *Mean MAPE only:* rejected, because it lets a candidate trade one operator off against another.
- *A statistical test of the difference:* rejected for now. Six weeks of hourly errors are strongly autocorrelated, meaning each hour's error tends to resemble the last one's. A standard test would overstate confidence, and a correct one is beyond what stage 3 teaches.

**Consequences.** The six-week window covers one season, so a gate run in late autumn can't see how a candidate does in a summer peak or a cold snap. Leaving SRP out means a candidate can make SRP much worse and still pass, and the [model card](model-card.md#errors-by-operator) records that choice.

## Approved promotion

**Decision.** From level 2, scheduled retraining registers each candidate and tags it with the gate's decision. A candidate that passes doesn't become champion on its own, though. It waits until a person runs [`promote.yml`](../.github/workflows/promote.yml) with its version. The app's Approvals page shows the evidence beside the decision and can run the workflow for them. Only a version that passed can be approved, and approving an earlier version is a rollback. The first champion of a new registry is made without approval, so a fresh `live` branch can forecast. Each approval is recorded as a row in `approvals.csv`.

**Why.** The gate checks one window and one metric. A person can check what it can't, such as the season, the data behind the run, or news about an operator. Approval also makes someone answerable for each change of champion. At level 1 the gate promotes on its own, and stage 1 teaches the contrast between the two.

**Consequences.** A gate decision is made against the champion of the day the candidate was trained. Approving an older version chooses it over today's champion without a fresh comparison, so read the runs in MLflow before you approve one. Until someone approves, a better candidate sits unused.

## The `live` branch

**Decision.** The daily schedule ([`daily.yml`](../.github/workflows/daily.yml)) commits everything it produces to an orphan branch, `live`: the refreshed data, the prediction log, the MLflow database and every candidate model, approvals, and the latest reports. `main` never changes on the schedule. Only the original repository runs it. If you make a copy from the template, you opt in by editing one line.

**Why.**

- **`main` stays fixed.** Its snapshot and precomputed artifacts are what lessons run against, so they must not move each day.
- **No service and no account.** Git is the only storage every student already has. A hosted MLflow server, a database or a cloud bucket would each need an account and a key.
- **The history is the audit trail.** Each day is one commit, so you can check out what the system knew and forecast on any day.
- **The schedule stays on.** GitHub turns off scheduled workflows in a repository with no activity for 60 days, and a daily commit counts as activity.
- **Orphan,** meaning it shares no history with `main`. Checking it out gives you only the system's state.

**Alternatives considered.**

- *Commit to `main`:* rejected, because the snapshot would drift and the daily commits would bury the code's history.
- *GitHub Actions artifacts:* rejected, because they expire and the next run can't read them as a registry.
- *A hosted MLflow server or cloud storage:* rejected, because it needs accounts, keys and money.

**Consequences.** `mlflow.db` and the model files are binary, and they grow in the branch with each retraining. MLflow records absolute paths, which differ between the runner, a clone and the container. So the registry loads the champion from wherever its state folder is now ([`registry.py`](../src/grid_forecast/registry.py)). The daily and promote workflows share one concurrency group, so they never push `live` at the same time. The schedule runs at 18:00 UTC, which is 13:00 Eastern in winter and 14:00 in summer, because cron has no time zones.

## The model

**Decision.** One LightGBM model forecasts all six operators. It uses fixed settings with no tuning ([`config/model.yaml`](../config/model.yaml)), and SHAP explains its forecasts by splitting each one into the contribution of each feature.

**Why.** Gradient-boosted trees do well on tabular data with little preparation, and LightGBM trains on three years of hourly rows in seconds on Colab's two cores. One model, with `operator` as a feature, is one file to register, serve and monitor. Fixed settings keep the system about operations rather than tuning, and they give labs one value at a time to change.

**Alternatives considered.** *One model per operator:* rejected, because it means six of everything to register and gate, for little gain at this size. *A deep or sequence model:* rejected, because it's slower on free hardware and harder to explain in a lesson about the system around it.

## Model forecast, served forecast and the review queue

**Decision.** The prediction log keeps two forecasts for every hour: the model forecast and the served forecast. They're the same unless a person reviewing that operator's target day overrides the model forecast with the operator forecast. A day waits for review when the model forecast differs from the operator forecast by more than 15% of the model forecast on average ([`config/review.yaml`](../config/review.yaml)). Both forecasts are scored.

**Why.** A person should look where the model and the operator disagree most, because that's where one of them is likely wrong. Keeping both forecasts and scoring both shows whether reviews help, instead of assuming they do. The 15% is measured against the model forecast because it's never zero, and the operator forecast sometimes is.

**Consequences.** PSCO waits in the queue every day, because its operator forecast has run 20 to 29% low since spring 2026. Accepting the model forecast is the right call there. The queue still asks because it can't tell which forecast is wrong, only that the two disagree, and a person can.

## Tools and where they run

**Decision.** MLflow on SQLite holds runs and the registry. Great Expectations 1.x validates data and builds Data Docs, and Evidently writes drift and performance reports. FastAPI in a Docker image answers requests, and Streamlit runs monitoring and review. pytest and GitHub Actions run CI, and Material for MkDocs on GitHub Pages publishes this documentation. `uv` with `uv.lock` pins everything, but Colab installs only the direct dependencies ([ADR 0002](adr/0002-colab-installs-direct-pins-only.md)).

**Why.** Each tool is free and open source, runs from files with no server to manage, and is common at work. SQLite keeps the registry in one file that git can carry on `live`. Direct dependencies are pinned to Colab's preinstalled versions where Colab has them, so notebooks start fast.

**Consequences.** Everything a run writes goes in one state folder (the repository, or the folder `GRID_FORECAST_STATE` names). The schedule, the container and the [precomputed artifacts](../artifacts/README.md) all use it the same way. No component scales past one machine, and this problem never needs to. Material for MkDocs reaches end of life on 2027-05-05. It's pinned, and a pinned static build keeps working after that date. Its successor, Zensical, reads the same `mkdocs.yml`, so moving to it is a configuration change you can make when it's needed.
