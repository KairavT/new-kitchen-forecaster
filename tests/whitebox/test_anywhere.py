import numpy as np
import pandas as pd

from new_kitchen.anywhere import as_panel, clean_sales, one_item_kitchens


def test_every_product_of_every_store_becomes_a_kitchen(panel):
    out = one_item_kitchens(panel, np.array([1, 3]))
    assert out.demand.shape == (4, 1, 500)
    np.testing.assert_array_equal(out.demand[0, 0], panel.demand[1, 0])
    np.testing.assert_array_equal(out.demand[3, 0], panel.demand[3, 1])
    np.testing.assert_array_equal(out.rain[2], panel.rain[3])


def test_clean_sales_fills_gaps_and_drops_the_time_before_opening():
    dates = pd.to_datetime(["2026-01-01", "2026-01-05", *pd.date_range("2026-01-07", periods=8)])
    out = clean_sales(pd.DataFrame({"a": [0, 3, *range(8)]}, index=dates))
    assert str(out.index[0].date()) == "2026-01-05" and len(out) == 10
    assert out.loc["2026-01-06", "a"] == 0


def test_the_week_ahead_is_open_and_empty():
    dates = pd.date_range("2026-01-01", periods=10)
    panel = as_panel(dates, np.arange(10.0), np.arange(10) > 0)
    assert panel.demand.shape == (1, 1, 17) and not panel.demand[0, 0, 10:].any()
    assert panel.is_open[0, 10:].all() and not panel.is_open[0, 0]
