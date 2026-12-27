import numpy as np
import pytest
from conftest import WEEKDAY_PATTERN

from new_kitchen.own import add_margin, design, last_week, ridge, weekday_average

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


def test_ridge_errors_match_refitting_without_each_day(panel):
    days = np.arange(100, 142)
    x, y = design(panel, 0, 0, days), panel.demand[0, 0, days]
    is_open = np.ones(42, bool)
    out = ridge(y, x, x[:1], is_open, [0.9], penalty=1.0, half_life=56)
    weight = 0.5 ** (np.arange(42, 0, -1) / 56)
    level = np.average(y, weights=weight)
    target = y / level - 1

    def fit(keep):
        xw = x[keep] * weight[keep, None]
        return np.linalg.solve(xw.T @ x[keep] + np.eye(x.shape[1]), xw.T @ target[keep])

    errors = [target[i] - x[i] @ fit(np.arange(42) != i) for i in range(42)]
    expected = level * (1 + x[0] @ fit(np.arange(42) >= 0) + np.quantile(errors, 0.9))
    assert out[0, 0] == pytest.approx(expected)


def test_ridge_learns_the_weekly_pattern(panel):
    """Judged against the pattern the sales were drawn from, so one odd week cannot matter."""
    truth = 200 * WEEKDAY_PATTERN[panel.weekday]
    errors = []
    for origin in range(190, 480, 28):
        days, ahead = np.arange(origin - 182, origin), np.arange(origin, origin + 7)
        out = ridge(
            panel.demand[3, 0, days],
            design(panel, 3, 0, days),
            design(panel, 3, 0, ahead),
            panel.is_open[3, days],
            [0.5],
        )
        errors.append(out[:, 0] / truth[ahead] - 1)
    assert np.abs(errors).mean() < 0.05
    assert abs(np.mean(errors)) < 0.02


def test_median_shift_is_phased_in_but_the_safety_margin_is_not():
    point = np.array([100.0])
    few, many = np.full(7, 10.0), np.full(2800, 10.0)
    np.testing.assert_allclose(add_margin(point, few, [0.5, 0.9]), [[102, 110]])
    np.testing.assert_allclose(add_margin(point, many, [0.5, 0.9]), [[109.9, 110]], atol=0.01)
    np.testing.assert_allclose(add_margin(point, np.array([np.nan]), [0.5, 0.9]), [[100, 100]])
