from datetime import date

import pytest

from grid_forecast import refresh, snapshot


def test_refresh_starts_where_the_snapshot_stops():
    w = refresh.windows(through=date(2026, 12, 14), today=date(2026, 12, 15))
    assert w.demand == (date(2026, 12, 1), date(2026, 12, 14))
    # The snapshot's weather already runs through 2026-12-01 UTC.
    assert w.weather_forecast == (date(2026, 12, 2), date(2026, 12, 15))


def test_observed_weather_stops_at_yesterday():
    # The Historical Weather API has nothing for today or later.
    w = refresh.windows(through=date(2026, 12, 15), today=date(2026, 12, 15))
    assert w.weather_observed == (date(2026, 12, 2), date(2026, 12, 14))


def test_refresh_needs_a_date_after_the_snapshot():
    with pytest.raises(ValueError, match="after the snapshot"):
        refresh.windows(through=snapshot.END, today=date(2026, 12, 15))
