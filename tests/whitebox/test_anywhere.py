import numpy as np
import pandas as pd

from new_kitchen.anywhere import as_panel, clean_sales, one_item_kitchens, stack, with_jumps


def test_every_product_of_every_store_becomes_a_kitchen(panel):
    out = one_item_kitchens(panel, np.array([1, 3]))
    assert out.demand.shape == (4, 1, 500)
    np.testing.assert_array_equal(out.demand[0, 0], panel.demand[1, 0])
    np.testing.assert_array_equal(out.demand[3, 0], panel.demand[3, 1])
    np.testing.assert_array_equal(out.rain[2], panel.rain[3])


def test_jumps_last_and_leave_closed_days_closed(panel):
    kitchens = one_item_kitchens(panel, np.arange(5))
    jumped = with_jumps(kitchens)
    closed = kitchens.demand == 0
    assert (jumped.demand[closed] == 0).all()
    factor = np.where(closed, np.nan, jumped.demand / np.where(closed, 1, kitchens.demand))
    changes = [len(np.unique(np.round(f[~np.isnan(f)], 9))) for f in factor[:, 0]]
    # one level per jump: a handful over 500 days, not a new one every day
    assert 2 <= np.mean(changes) <= 8
    # and once a kitchen has jumped it does not drop back the next day
    moved = np.abs(factor[:, 0] - 1) > 1e-9
    assert moved.mean() > 0.5


def test_stack_keeps_both_sets_apart(panel):
    kitchens = one_item_kitchens(panel, np.arange(5))
    both = stack(kitchens, with_jumps(kitchens))
    assert len(both.stores) == 20 and len(np.unique(both.stores)) == 20
    np.testing.assert_array_equal(both.demand[:10], kitchens.demand)
    np.testing.assert_array_equal(both.is_open[10:], kitchens.is_open)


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
