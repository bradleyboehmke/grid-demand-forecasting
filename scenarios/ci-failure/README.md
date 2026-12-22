# CI failure: a change that reads demand past the issue time

**Stage 6, testing.** A one-line change to the features looks like an improvement, and CI's tests turn it away.

```bash
uv run python -m grid_forecast.scenarios ci-failure
```

The change is [`change.patch`](change.patch), a commit with its message. The command copies the code into its state folder, applies the patch there and runs the feature tests on the copy. Your own code is left alone. To see CI turn red, make the change on a branch of your own and open a pull request:

```bash
git switch -c try-ci-failure
git am scenarios/ci-failure/change.patch   # applies it as a commit; needs git's user.name and user.email set
git push -u origin try-ci-failure          # then open a pull request
```

CI ([`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)) runs every test on every pull request.

## What breaks

The commit says *"Yesterday's demand is a better guide to tomorrow's than demand two days back"*. It ends the week's mean demand 24 hours before the target hour instead of 48:

```diff
-    out["mean_demand_week_to_48h_before"] = _shifted(_week_means(usable), out, 48)
+    out["mean_demand_week_to_48h_before"] = _shifted(_week_means(usable), out, 24)  # a day fresher: ...
```

The forecast is issued at 13:00 US Eastern on the day before the target day. Twenty-four hours before any target hour that ends after 13:00 Eastern falls after the issue time. The model would be reading demand it won't have when the forecast is made. Training and the holdout have every hour of demand, so nothing there notices. Serving would build the feature from whatever demand had arrived. The feature's name still says 48 hours, so it no longer says what the code does.

Three tests in [`tests/test_features.py`](../../tests/test_features.py) fail, and pytest exits 1, which fails CI's test job:

| Test | What it guards |
|---|---|
| `test_nothing_after_48_hours_before_the_target_hour_changes_the_features` | The rule itself: it sets every hour of demand after 48 hours before the target hour to −1, and no feature may change. The week's mean now does. |
| `test_lags_are_demand_48_and_72_hours_and_one_week_before` | Which hours the week's mean covers. |
| `test_one_bad_hour_doesnt_blank_the_weeks_mean` | Which hours the week's mean covers, with one bad hour in it. |

One more fails in [`tests/test_artifacts.py`](../../tests/test_artifacts.py): `test_stage_3_feature_table_is_what_the_features_build_today`. It guards a different rule: the committed [feature table](../../artifacts/README.md) must match what the code builds, so it fails on any change to the features, honest or not. Every other test passes. Merged without CI, the change would have trained and been scored as usual.

## Where to look

- **The pull request's checks**: Actions › CI › the `test` job. The log ends with four `FAILED` lines: the three above and the feature table's.
- **The command's output**: the same three failures, one line each, and the patched copy in `scenarios/ci-failure/state/repository/`.
- **The rule**, in the docstring of [`features.py`](../../src/grid_forecast/features.py): demand enters only from 48 hours or more before each target hour.

To try: edit the patch to use 72 hours instead of 24 and run the command again. Two tests still fail, the ones that pin which hours the mean covers, but the guard passes: 72 hours back is before the issue time. A test that pins behaviour and a test that guards a rule fail for different reasons.
