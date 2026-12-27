# Architecture

This page starts with one diagram of the whole system, then zooms in on each stage of the course. The diagrams are written in this file as [Mermaid](https://mermaid.js.org/), a text format for diagrams. GitHub draws them, so editing the text here changes the picture. Terms like *champion* and *issue time* are defined in [`GLOSSARY.md`](../GLOSSARY.md); why the system is built this way is in the [design document](design.md).

`main` holds level 1 and the parts of level 2 built so far. Each part carries a label for the level that added it, so the diagrams also show what the tags `level-0-manual` and `level-1-pipeline` hold.

## The whole system

```mermaid
flowchart LR
    subgraph sources["Sources (no key)"]
        eia["EIA-930<br/>demand and operator forecast"]
        om["Open-Meteo<br/>weather forecast, 48 h old"]
    end

    subgraph data["Data"]
        snap[("data/snapshot/<br/>fixed, on main")]
        live[("data/live/<br/>on the live branch")]
    end

    subgraph train["Training pipeline (level 1)"]
        direction TB
        vraw["Validate raw"] --> feat["Build features"] --> vfeat["Validate features"]
        vfeat --> fit["Train a candidate"] --> eval["Evaluate and<br/>promotion gate"]
    end

    subgraph registry["Registry (MLflow on SQLite)"]
        reg[("Model versions<br/>champion alias")]
    end

    approve{{"A person approves<br/>promote.yml (level 2)"}}

    subgraph serve["Serving"]
        batch["Daily batch job<br/>(level 1)"]
        api["FastAPI in a container<br/>(level 2)"]
    end

    log[("Prediction log")]

    subgraph watch["Monitoring and review"]
        reports["Evidently reports<br/>drift and performance"]
        app["Streamlit app<br/>monitoring and review queue (level 2)"]
    end

    person(["A person decides:<br/>retrain, investigate or roll back"])

    eia -- "snapshot.py" --> snap
    om -- "snapshot.py" --> snap
    eia -- "refresh.py, daily" --> live
    om -- "refresh.py, daily" --> live
    snap --> vraw
    live --> vraw
    eval -- "register every candidate" --> reg
    approve -- "moves champion" --> reg
    reg -- "champion" --> batch
    reg -- "champion" --> api
    snap --> batch
    live --> batch
    batch -- "forecast tomorrow,<br/>score yesterday" --> log
    log --> reports
    log --> app
    app -- "accept or override" --> log
    reports --> person
    app --> person
    person -. "approve a Monday candidate,<br/>or an earlier version to roll back" .-> approve
```

**Read it left to right.** Data comes from two free sources into a fixed snapshot and a daily refresh. The training pipeline validates it, builds features, trains a candidate and scores it against the champion. Every candidate goes into the registry. From level 2 on, only a person's approval moves the champion. The daily batch job forecasts tomorrow with the champion and logs the forecast. The API answers one target hour at a time, on request. Monitoring reads the log, and a person decides what to do next.

**What runs where, and when.** Each part of the system runs in one place, on its own trigger.

| Part | Runs | When |
|---|---|---|
| Refresh, training pipeline, daily batch job | GitHub Actions ([`daily.yml`](../.github/workflows/daily.yml)), committing to the `live` branch | Every day at 18:00 UTC; retraining weekly, on the first run since Monday |
| Approved promotion | GitHub Actions ([`promote.yml`](../.github/workflows/promote.yml)), by hand | When a person approves a candidate |
| Tests and the container check | GitHub Actions ([`ci.yml`](../.github/workflows/ci.yml)) | Every pull request and push to `main` |
| Notebooks 1 to 6 | Free Colab, Codespaces or a local checkout | When a student runs them |
| API, Streamlit app, MLflow UI | Codespaces, a devcontainer or the Docker image ([`serve_all.sh`](../scripts/serve_all.sh)) | When a student starts them |
| Failure scenarios | Anywhere, each in its own state folder | When a lab runs one |

Everything a run writes (`mlflow.db`, `mlartifacts/`, `gx/`, `predictions/`, `reports/`) goes in one *state folder*. That's the repository, unless the `GRID_FORECAST_STATE` environment variable names another folder. On the schedule, the state folder is the `live` branch.

## Stage 1: Framing

Framing covers the problem and the three maturity levels the system was built in. Each level takes one job away from a person. The [README](../README.md) has a coarser version of this diagram; each level's page ([0](levels/level-0.md), [1](levels/level-1.md), [2](levels/level-2.md)) walks through it.

```mermaid
flowchart TB
    subgraph L0["level-0-manual: notebooks"]
        direction LR
        n1["01 Ingest"] --> n2["02 Explore"] --> n3["03 Train"] --> file[("models/level0_lightgbm.txt")]
        file -- "a person hands it over" --> s0["Serve"]
    end

    subgraph L1["level-1-pipeline: automated and scheduled"]
        direction LR
        cron["Daily schedule"] --> p1["Validate, train,<br/>evaluate, gate"] --> r1[("Registry<br/>champion")]
        r1 --> b1["Daily batch job"] --> m1["Monitor"]
    end

    subgraph L2["main, level 2: tested, containerized, approved"]
        direction LR
        ci["CI on every change"] --> p2["Retraining makes<br/>a candidate"] --> ok{{"A person approves"}} --> r2[("Champion")]
        r2 --> api2["API in a container"]
        r2 --> b2["Daily batch job"] --> q2["Review queue and<br/>monitoring app"]
    end

    L0 -- "who checks the data,<br/>records the run, runs it daily?" --> L1
    L1 -- "who tests changes,<br/>approves a new champion?" --> L2
```

**The forecast being framed.** At the issue time, 13:00 US Eastern, the system forecasts every target hour of the next target day for six operators, in each operator's local time. A feature may use only what existed by the issue time:

```mermaid
flowchart LR
    old["Demand 48 h or more<br/>before the target hour"] --> issue(["Issue time<br/>13:00 ET, day before"])
    wx["Weather forecast<br/>made 48 h before the hour"] --> issue
    cal["Calendar"] --> issue
    issue --> target["Target day<br/>hours 1 to 24 (23 or 25), local time"]
    target -- "next day" --> actual["Actuals as first reported<br/>score the forecast once"]
```

## Stage 2: Data

Data moves from two sources to a feature table that has passed validation. Raw validation's row rules check one hour at a time and drop the bad ones. Its batch rules check the data as a whole, and breaking one stops the run. So does any failed feature check.

```mermaid
flowchart TB
    eia["EIA-930 six-month balance files"] --> snapmod["snapshot.py<br/>re-cut between terms"]
    prev["Open-Meteo Previous Runs API<br/>_previous_day2 forecasts"] --> snapmod
    hist["Open-Meteo Historical Weather API<br/>observed, stage 8 only"] --> snapmod
    snapmod --> snap[("data/snapshot/<br/>raw rows, as EIA wrote them")]
    eia --> refresh["refresh.py"] --> live[("data/live/")]
    prev --> refresh

    snap --> load["data.load<br/>one row per operator and UTC hour"]
    live --> load
    load --> raw{"Raw validation<br/>Great Expectations"}
    raw -- "row rule broken:<br/>missing, implausible,<br/>SRP far from its forecast" --> dropped["Hour dropped"]
    raw -- "batch rule broken:<br/>columns, duplicates,<br/>hours, weather ranges" --> stop1(["Run stops"])
    raw -- "passed" --> validated[("Validated demand")]
    validated --> feats["features.build<br/>lags 48 h+, weather forecast, calendar"]
    feats --> fval{"Feature validation"}
    fval -- "failed" --> stop2(["Run stops"])
    fval -- "passed" --> table[("Feature table")]
    raw -.-> docs["Data Docs"]
    fval -.-> docs

    scenario>"Scenario: invalid-data<br/>a week fetched twice"] -.-> raw
```

The rules and their reasons are in [`config/validation.yaml`](../config/validation.yaml). The precomputed [validated demand and feature table](../artifacts/README.md) let you start a stage from here.

## Stage 3: Model development

A candidate is trained on everything before the last six weeks, then scored on those weeks beside the champion and both yardsticks. The gate decides whether it may become champion.

```mermaid
flowchart TB
    table[("Feature table")] --> split["model.split"]
    split -- "before the last 42 days" --> train["model.train<br/>LightGBM, fixed settings"]
    split -- "last 42 days" --> holdout[("Holdout")]
    train --> cand["Candidate"]
    reg[("Registry")] -- "current champion" --> champ["Champion"]

    cand --> score["evaluate.mape_by_operator<br/>every forecast on the same hours"]
    champ --> score
    holdout --> score
    yard["Yardsticks: naive and operator forecasts<br/>reported, never decide"] -.-> score

    score --> gate{"Promotion gate<br/>gated operators only (not SRP)"}
    gate -- "mean MAPE lower, and<br/>no operator over 10% worse" --> passed["Version tagged gate: passed"]
    gate -- "otherwise" --> failed["Version tagged gate: failed<br/>champion stays"]
    passed --> lvl{"--await-approval?"}
    lvl -- "no (level 1)" --> promote["champion alias moves"]
    lvl -- "yes (level 2), and there is<br/>already a champion" --> wait["Awaiting approval"]
    lvl -- "yes, but no champion yet" --> promote
    wait -- "promote.py VERSION" --> promote
    promote --> reg
    train -.-> mlflow["MLflow run: settings, rows dropped,<br/>every score, the gate's reason"]

    scenario>"Scenario: gate-failure<br/>better overall, worse for NEVP"] -.-> gate
```

The settings are in [`config/model.yaml`](../config/model.yaml), and the gate's limit is in [`config/gate.yaml`](../config/gate.yaml). The [model card](model-card.md) describes the champion this produces.

## Stage 4: Deployment

The champion leaves the registry two ways. The daily batch job makes the forecast the system stands behind. The API answers one target hour on request, with the same features.

```mermaid
flowchart LR
    subgraph actions["GitHub Actions, daily at 18:00 UTC"]
        refresh["refresh.py"] --> check{"Raw validation<br/>Great Expectations"}
        check -- "passed" --> batch["batch.py<br/>forecast every target hour<br/>of tomorrow, once"]
        check -- "batch rule broken" --> failed(["Run fails:<br/>nothing forecast or scored"])
    end
    reg[("Registry<br/>champion")] --> batch
    batch --> log[("Prediction log<br/>model, served and naive forecasts,<br/>champion version, issue date")]
    batch -- "commit" --> livebranch[["live branch"]]

    subgraph container["Docker image: code, config, snapshot"]
        api["FastAPI<br/>POST /forecast, GET /health"]
    end
    state[("State folder<br/>mounted at /state")] --> api
    api -- "batch rule broken at startup" --> nostart(["Won't start"])
    client(["Client"]) -- "operator, target_day, hour" --> api
    api -- "model and naive forecast in MW,<br/>hour end in UTC, champion version" --> client
    api -- "extra fields" --> e422(["422"])
    api -- "weather or demand not on hand" --> e404(["404: run the refresh"])

    scenario>"Scenario: api-schema-mismatch<br/>a client posts the model's features"] -.-> e422
```

The API's answers aren't logged, and it keeps the champion it loaded until it restarts. The batch job and the API both run raw validation first, as training does: the batch job on every run, the API when it starts. A broken batch rule stops them, and demand hours that break a row rule never reach their features. Both then build features with [`features.py`](../src/grid_forecast/features.py), as training does.

## Stage 5: Monitoring

Each daily run scores the days whose actuals have arrived, then writes two reports. The drift report compares the model's inputs with a fixed reference. The performance report scores the forecasts.

```mermaid
flowchart TB
    eia["EIA-930 actuals,<br/>as first reported"] --> scoring["batch.py: score<br/>each hour once"]
    log[("Prediction log")] --> scoring --> log
    log --> perf["performance.html<br/>MAPE, last 14 days: model, served,<br/>naive and operator forecasts"]
    inputs["Last 14 days' inputs:<br/>weather forecast, lagged demand"] --> drift["drift.html<br/>Evidently"]
    ref[("Fixed reference:<br/>the snapshot's holdout")] --> drift
    log --> page["Streamlit: Monitoring page<br/>MAPE by operator, daily MAPE"]
    perf --> person(["A person"])
    drift --> person
    page --> person
    person --> retrain["Retrain"]
    person --> investigate["Investigate the data"]
    person --> rollback["Roll back:<br/>approve an earlier version"]

    s1>"Scenario: drifted-batch<br/>cloud cover as a fraction"] -.-> drift
    s2>"Scenario: cold-snap<br/>errors double for ERCOT and PJM"] -.-> perf
```

Monitoring scores raw actuals, without raw validation, so SRP's scores look worse here than on the holdout. Only the model's inputs are validated; the actuals and the logged naive forecast are as reported, because a filtered yardstick would hide a data problem. Drift never stops a run; a person reads the report. The window is in [`config/monitoring.yaml`](../config/monitoring.yaml).

## Stage 6: Testing

Every change goes through CI before it reaches `main`, and the scheduled jobs only ever run what `main` holds.

```mermaid
flowchart LR
    change(["Pull request or<br/>push to main"]) --> ci["ci.yml"]
    subgraph test["test job"]
        direction TB
        sync["uv sync --frozen"] --> lock{"requirements.txt<br/>matches uv.lock?"}
        lock --> pytest["pytest: every module,<br/>the notebooks, config,<br/>workflows and docs"]
    end
    subgraph cont["container job"]
        direction TB
        l0["Register the level-0 model<br/>as champion"] --> build["docker build"] --> run["docker run, then<br/>ask for a forecast"]
    end
    ci --> test
    ci --> cont
    test --> verdict{"Green?"}
    cont --> verdict
    verdict -- "yes" --> merge["Merge to main"]
    verdict -- "no" --> fix["Fix the change"]

    scenario>"Scenario: ci-failure<br/>a feature reads past the issue time"] -.-> pytest
```

The feature tests in [`tests/test_features.py`](../tests/test_features.py) catch leakage, which is when a feature reads data from after the issue time.

## Stage 7: Responsible ML

A person reviews the days where the model disagrees most with the operator, and the log keeps both forecasts so the reviews themselves can be judged.

```mermaid
flowchart TB
    log[("Prediction log:<br/>days not yet scored")] --> diff["review.py: mean hourly gap,<br/>model vs operator forecast,<br/>as a share of the model forecast"]
    opf["Operator forecast,<br/>posted before the issue time"] --> diff
    diff -- "over 15%" --> queue["Streamlit: Review queue"]
    diff -- "15% or less" --> served1["Model forecast is served"]
    queue --> person(["A reviewer"])
    person -- "accept" --> served1
    person -- "override" --> served2["Operator forecast is served<br/>for that operator's day"]
    person --> reviews[("reviews.parquet: operator, target day,<br/>decision, difference, reviewer, time")]
    served1 --> scored["Both forecasts scored<br/>once actuals arrive"]
    served2 --> scored
    scored --> helped["Monitoring page:<br/>did reviews help?"]
    scored --> parity["Errors by operator<br/>(model card)"]
```

The threshold is in [`config/review.yaml`](../config/review.yaml). How errors differ across operators, and why SRP is left out of the gate, are in the [model card](model-card.md#errors-by-operator).

## Stage 8: Whole system

Stage 8 takes the whole system apart. Every stage's failure scenario attaches somewhere on the loop. Stage 8's own flaw crosses the whole system: a variant trained on observed weather looks better at every check and is worse in production.

The first diagram shows where each scenario breaks the loop.

```mermaid
flowchart LR
    c["CI"] --> v["Validation"] --> g{"Promotion gate"} --> s["Serving:<br/>batch job and API"] --> m["Monitoring"]
    m -- "retrain, investigate,<br/>roll back" --> v
    s6>"6 ci-failure"] -.-> c
    s2>"2 invalid-data"] -.-> v
    s3>"3 gate-failure"] -.-> g
    s4>"4 api-schema-mismatch"] -.-> s
    s5>"5 drifted-batch, cold-snap"] -.-> m
    s8>"8 observed-weather"] -.-> g
```

The second shows stage 8's flaw, which no single check catches.

```mermaid
flowchart LR
    subgraph offline["Offline: training and the gate"]
        obs["Observed weather<br/>(known only after the hour)"] --> variant["Variant"]
        variant --> holdout["Holdout: both models scored<br/>on observed weather"]
        holdout --> gate{"Promotion gate"}
        gate -- "beats the champion" --> champion["New champion"]
    end
    subgraph online["Online: the daily batch job"]
        fc["Weather forecast<br/>(all that exists at the issue time)"] --> served["Variant forecasts"]
        served --> worse["Worse than the champion<br/>it replaced"]
    end
    champion --> served
```

Every offline check passed, because each one scored the variant on observed weather, and serving never has observed weather at the issue time. The fix is the one the champion already uses: train on the weather forecast made 48 hours ahead ([ADR 0001](adr/0001-weather-from-previous-runs-archive.md)). The scenarios are in [`scenarios/`](../scenarios/README.md).
