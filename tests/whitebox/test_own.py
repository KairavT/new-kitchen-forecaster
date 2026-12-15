import numpy as np

from new_kitchen.own import add_margin, last_week, weekday_average

WEEK = np.array([10.0, 20, 30, 40, 50, 60, 70])


def test_last_week_repeats_last_week():
    history = np.concatenate([WEEK * 2, WEEK])
    out = last_week(history, np.ones(14, bool), [0.5])
    np.testing.assert_allclose(out[:, 0], WEEK)
    one_week = last_week(WEEK, np.ones(7, bool), [0.5, 0.9])
    np.testing.assert_allclose(one_week, np.column_stack([WEEK, WEEK]))


def test_closed_days_are_skipped_not_counted_as_zero():
    history = np.concatenate([WEEK, WEEK])
    is_open = np.ones(14, bool)
    history[9], is_open[9] = 0, False
    np.testing.assert_allclose(last_week(history, is_open, [0.5])[:, 0], WEEK)
    np.testing.assert_allclose(weekday_average(history, is_open, [0.5])[:, 0], WEEK)


def test_weekday_average_lines_up_when_history_is_not_whole_weeks():
    history = np.tile(WEEK, 4)[4:]
    np.testing.assert_allclose(weekday_average(history, np.ones(24, bool), [0.5])[:, 0], WEEK)


def test_median_shift_is_phased_in_but_the_safety_margin_is_not():
    point = np.array([100.0])
    few, many = np.full(7, 10.0), np.full(2800, 10.0)
    np.testing.assert_allclose(add_margin(point, few, [0.5, 0.9]), [[102, 110]])
    np.testing.assert_allclose(add_margin(point, many, [0.5, 0.9]), [[109.9, 110]], atol=0.01)
    np.testing.assert_allclose(add_margin(point, np.array([np.nan]), [0.5, 0.9]), [[100, 100]])
