"""What a kitchen can rely on, tested only through forecast_next_week, as a user would call it.

None of these look inside the model or say what an exact answer should be.
"""

import numpy as np
import pandas as pd
import pytest

from new_kitchen.anywhere import fit_anywhere, forecast_next_week
from new_kitchen.data import DATA_DIR, load_panel

pytestmark = pytest.mark.skipif(
    not (DATA_DIR / "bakery_data.csv").exists(), reason="run scripts/download.py first"
)
# Monday to Sunday
WEEK = np.array([30, 30, 35, 40, 60, 80, 45])


@pytest.fixture(scope="module")
def model():
    return fit_anywhere(load_panel(), episodes=30, iterations=100)


def kitchen(days, start="2026-03-02", week=WEEK, noise=0.1, seed=0, **items):
    dates = pd.date_range(start, periods=days)
    wobble = np.random.default_rng(seed).normal(1, noise, days)
    soup = np.round(np.asarray(week)[dates.day_of_week] * wobble.clip(0.1))
    return pd.DataFrame({"soup": soup, **items}, index=dates)


# ordinary use


def test_the_week_after_the_last_date_is_forecast(model):
    out = forecast_next_week(model, kitchen(30))
    assert list(out.index.names) == ["item", "date"]
    expected = pd.date_range("2026-04-01", periods=7)
    assert list(out.loc["soup"].index) == list(expected)


@pytest.mark.parametrize("days", [7, 10, 14, 28, 100, 364, 365, 800])
def test_any_length_of_history_gives_a_sensible_plan(model, days):
    out = forecast_next_week(model, kitchen(days)).loc["soup"]
    truth = WEEK[out.index.day_of_week]
    assert np.isfinite(out.to_numpy()).all() and (out.to_numpy() >= 0).all()
    assert np.abs(out[0.5] - truth).sum() / truth.sum() < 0.2
    assert out[0.5].idxmax().day_name() == "Saturday"


def test_a_costlier_shortage_never_means_preparing_less(model):
    out = forecast_next_week(model, kitchen(28, noise=0.3)).loc["soup"]
    assert (out.diff(axis=1).iloc[:, 1:].to_numpy() >= 0).all()
    assert out[0.9].sum() > out[0.5].sum() > out[0.1].sum()


@pytest.mark.parametrize("amount", [1, 5, 50, 5000])
def test_steady_sales_give_a_steady_plan(model, amount):
    out = forecast_next_week(model, kitchen(56, week=[amount] * 7, noise=0)).loc["soup"]
    np.testing.assert_allclose(out[0.5], amount, rtol=0.25)


def test_uneven_sales_get_a_wider_range(model):
    """Wider, but not in proportion: the range leans on what is normal for a bakery (README)."""

    def width(noise):
        out = forecast_next_week(model, kitchen(56, noise=noise)).loc["soup"]
        return (out[0.9] - out[0.1]).sum()

    assert width(0.5) > 1.2 * width(0.05)


def test_growth_is_followed(model):
    sales = kitchen(56)
    sales.iloc[28:] *= 2
    grown = forecast_next_week(model, sales)[0.5].sum()
    assert grown > 1.6 * forecast_next_week(model, kitchen(56))[0.5].sum()


# changes that should not matter


def test_row_order_does_not_matter(model):
    sales = kitchen(40)
    shuffled = sales.sample(frac=1, random_state=3)
    pd.testing.assert_frame_equal(
        forecast_next_week(model, sales), forecast_next_week(model, shuffled)
    )


def test_dates_as_text_or_with_a_time_do_not_matter(model):
    sales = kitchen(20)
    expected = forecast_next_week(model, sales)
    text = sales.set_axis(sales.index.strftime("%Y-%m-%d"))
    timed = sales.set_axis(sales.index + pd.Timedelta(hours=21))
    pd.testing.assert_frame_equal(forecast_next_week(model, text), expected)
    pd.testing.assert_frame_equal(forecast_next_week(model, timed), expected)


def test_a_missing_day_and_a_zero_day_are_both_closed(model):
    sales = kitchen(42)
    monday = sales.index.day_of_week == 0
    zero = sales.copy()
    zero.loc[monday] = 0
    pd.testing.assert_frame_equal(
        forecast_next_week(model, zero.iloc[1:]), forecast_next_week(model, sales[~monday])
    )


def test_items_do_not_disturb_each_other(model):
    alone = forecast_next_week(model, kitchen(30))
    menu = kitchen(30, bread=np.arange(30) + 5, pie=np.full(30, 9))
    both = forecast_next_week(model, menu)
    pd.testing.assert_frame_equal(both.loc[["soup"]], alone)
    flipped = forecast_next_week(model, menu[["pie", "soup", "bread"]])
    pd.testing.assert_frame_equal(flipped.loc["bread"], both.loc["bread"])


def test_the_input_is_left_alone(model):
    sales = kitchen(20)
    before = sales.copy()
    forecast_next_week(model, sales)
    pd.testing.assert_frame_equal(sales, before)


def test_asking_twice_gives_the_same_answer(model):
    pd.testing.assert_frame_equal(
        forecast_next_week(model, kitchen(20)), forecast_next_week(model, kitchen(20))
    )


# menus that change


def test_a_new_dish_waits_for_a_week_of_sales(model):
    def menu(days_on):
        dish = np.r_[np.zeros(40 - days_on), np.full(days_on, 20)]
        return forecast_next_week(model, kitchen(40, dish=dish)).loc["dish", 0.5]

    assert menu(6).isna().all()
    assert menu(7).between(10, 32).all()


def test_a_dish_taken_off_the_menu_is_zero(model):
    dish = np.r_[np.full(40, 20), np.zeros(60)]
    out = forecast_next_week(model, kitchen(100, dish=dish))
    assert (out.loc["dish"] == 0).all().all() and (out.loc["soup", 0.5] > 0).all()


def test_dates_around_leap_day_and_new_year(model):
    leap = forecast_next_week(model, kitchen(20, start="2028-02-05"))
    assert pd.Timestamp("2028-02-29") in leap.loc["soup"].index
    year = forecast_next_week(model, kitchen(20, start="2026-12-08"))
    assert list(year.loc["soup"].index.year) == [2026] * 4 + [2027] * 3


# input that must be refused, with a reason


def bad(change):
    sales = kitchen(20)
    return change(sales)


def with_value(sales, value):
    sales = sales.astype(object)
    sales.iloc[4, 0] = value
    return sales


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda s: s.iloc[:6], "at least 7 days"),
        (lambda s: s.iloc[:0], "no sales"),
        (lambda s: s[[]], "no sales"),
        (lambda s: s * 0, "no sales"),
        (lambda s: with_value(s, -1), "negative"),
        (lambda s: with_value(s, None), "blank"),
        (lambda s: with_value(s, float("inf")), "blank"),
        (lambda s: with_value(s, "lots"), "could not read"),
        (lambda s: pd.concat([s, s.iloc[[3]]]), "2026-03-05 appears more than once"),
        (lambda s: s.set_axis(["yesterday"] * len(s)), "could not read"),
        (lambda s: s.set_axis([None, *s.index[1:]]), "blank"),
        (lambda s: pd.concat([s, s], axis=1), "same name"),
        (lambda s: s.assign(soup=np.r_[np.full(12, 9), np.zeros(8)]), "last 7 days"),
    ],
)
def test_bad_input_is_refused_with_a_reason(model, change, reason):
    with pytest.raises(ValueError, match=reason):
        forecast_next_week(model, bad(change))
