# Data

The data comes from two sources, and you can fetch both with no account and no key. `data/snapshot/` holds a fixed copy, committed so that lessons and labs give the same results every time. It's re-cut between terms. `python -m grid_forecast.refresh` fetches what has arrived since into `data/live/`. That folder isn't committed to `main`; the schedule commits it to the `live` branch instead. The refresh holds only the new days, and its observed weather stops at yesterday.

| File | What it holds | Window |
|---|---|---|
| `eia930_demand.parquet` | EIA-930 rows for the six operators, with EIA's own column names and values: demand and the operator forecast, hourly | Data Date 2023-12-01 to 2026-11-30 |
| `weather_forecast.parquet` | Hourly weather forecasts made 48 hours before each hour, at each weather point. The model uses these | 2024-02-01 to 2026-12-01, UTC |
| `weather_observed.parquet` | Hourly observed weather at the same points. The model never uses it; stage 8's flawed variant ([`scenarios/observed-weather/`](../scenarios/observed-weather/README.md)) and the [weather-point check](#weather-point-check) do | 2024-02-01 to 2026-12-01, UTC |

The demand rows are raw. Missing hours, repeated local times when daylight saving time ends, and zero or negative demand are left in, because validation is supposed to find them. Weather starts later than demand because Open-Meteo's archive of 48-hour-old forecasts is patchy before February 2024 ([ADR 0001](adr/0001-weather-from-previous-runs-archive.md)). The earlier demand months mean the lagged features (inputs built from past demand) exist from the first training day. Weather runs through 2026-12-01 UTC so that it covers the last local hours of 2026-11-30. Temperatures are in °F, humidity and cloud cover in %.

The sources, their licenses and the attribution they ask for are in the README's [Sources and licenses](../README.md#sources-and-licenses), so that every copy of the repository carries them.


## The operators

One weather point per operator is a deliberate simplification. It's crudest for PJM, which spans 13 states and the District of Columbia. Each point is a city at the operator's load center, where most of its demand is, and that isn't always its largest city. The list and the reasons are also in [`config/operators.yaml`](../config/operators.yaml).

| Operator | EIA code | Weather point | In the promotion gate | Why it's here |
|---|---|---|---|---|
| ERCOT | `ERCO` | Dallas-Fort Worth | yes | Strong operator forecast, about 2% MAPE (mean absolute percentage error) over the snapshot. It shows how good an operator forecast can be, and that the model may not beat it. |
| PJM | `PJM` | Philadelphia | yes | Strong operator forecast (about 3.5% MAPE) and the largest operator. It spans many states, so one weather point fits it worst. |
| PSCO | `PSCO` | Denver | yes | Its operator forecast drifted: off by 4 to 10% through 2025, then running 20 to 29% low from spring 2026. Even a basic model may beat it, and it's a real example of drift. |
| NEVP | `NEVP` | Las Vegas | yes | Middling operator forecast (about 8% MAPE, worse in late 2026) that runs low, a desert summer peak, and some zero-demand hours for validation to catch. |
| CAISO | `CISO` | Sacramento | yes | Middling operator forecast (about 8% MAPE, rising each year), with solar shaping its daytime demand. |
| SRP | `SRP` | Phoenix | **no** | Demand and operator forecast agree until March 2026, then disagree by 20-35% in some months, and nobody can tell which is wrong. It's forecast and monitored, but kept out of the promotion gate. |

## Weather-point check

`scripts/weather_point_check.py` measures how much of each operator's day-to-day demand its weather point's temperature explains. It fits daily mean demand to heating and cooling degree-days (base 65 °F) plus a weekend term. A degree-day counts how far the point's observed daily mean temperature sits below or above 65 °F. The check covers whole local days from 2024-02-01 to 2026-11-30. R² is the share of the variation in daily demand that the fit explains. Here are the results from a run on 2026-12-15:

| Operator | Weather point | R² |
|---|---|---|
| ERCOT | Dallas-Fort Worth | 0.86 |
| PJM | Philadelphia | 0.79 |
| PSCO | Denver | 0.83 |
| NEVP | Las Vegas | 0.90 |
| CAISO | Sacramento | 0.71 |
| SRP | Phoenix | 0.89 |

No point is clearly weak, so every city stayed. CAISO fits worst, as expected for a territory that runs from the Bay Area to the Los Angeles basin and spans several climates. PJM fits better than its size suggests. San Jose, the other candidate for CAISO, couldn't be compared that day because Open-Meteo's rate limit refused the download. To compare it, run:

```bash
uv run python scripts/weather_point_check.py --try "CAISO=San Jose:37.34,-121.89"
```
