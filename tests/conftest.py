import numpy as np
import pandas as pd
import pytest

from new_kitchen.data import make_panel

WEEKDAY_PATTERN = np.array([0.8, 0.8, 0.9, 1.0, 1.2, 1.5, 0.8])


@pytest.fixture
def frame():
    """Five made-up stores of very different size that share one weekly pattern."""
    rng = np.random.default_rng(0)
    dates = pd.date_range("2016-01-02", periods=500)
    rows = []
    for store, size in enumerate([20, 50, 100, 200, 400], start=1):
        rain, temperature = rng.gamma(1, 3, len(dates)), rng.normal(10, 5, len(dates))
        for product, share in ((101, 1.0), (109, 0.3)):
            demand = (
                size
                * share
                * WEEKDAY_PATTERN[dates.day_of_week]
                * rng.lognormal(0, 0.1, len(dates))
            )
            rows.append(
                pd.DataFrame(
                    {
                        "date": dates,
                        "weekday": "WRONG",
                        "store": store,
                        "product": product,
                        "demand": np.where((dates.month == 12) & (dates.day == 25), 0, demand),
                        "is_holiday": ((dates.month == 12) & (dates.day == 25)).astype(int),
                        "is_holiday_next2days": 0,
                        "is_schoolholiday": 0,
                        "rain": rain,
                        "temperature": temperature,
                        "promotion_currentweek": 0,
                        "promotion_lastweek": 0,
                    }
                )
            )
    return pd.concat(rows, ignore_index=True)


@pytest.fixture
def panel(frame):
    return make_panel(frame)
