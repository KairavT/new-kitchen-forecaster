import copy

import numpy as np
import pytest
from conftest import WEEKDAY_PATTERN

from new_kitchen.chain import HISTORY_DAYS, ChainModel, Windows, weighted_quantile

CUTOFF = 400


def windows(origin=420, days=(0, 7, 28, 364), store=4):
    n = len(days)
    return Windows(np.full(n, store), np.zeros(n, int), np.full(n, origin), np.array(days))


def changed(panel, store, days, factor=7.0):
    other = copy.deepcopy(panel)
    other.demand[store, :, days] = other.demand[store, :, days] * factor + 3
    other.is_open = (other.demand > 0).any(axis=1)
    return other


def model(panel, **kwargs):
    return ChainModel(
        panel, train=[0, 1, 2, 3], cutoff=CUTOFF, episodes=20, iterations=20, **kwargs
    )


def forecasts(panel, w):
    m = model(panel).fit()
    return m.predict_pattern(w), m.predict_adaptive(w)


def test_no_forecast_reads_sales_from_the_days_it_predicts(panel):
    w = windows()
    before, after = forecasts(panel, w), forecasts(changed(panel, 4, slice(420, None)), w)
    np.testing.assert_array_equal(before[0], after[0])
    np.testing.assert_array_equal(before[1], after[1])


def test_no_forecast_reads_sales_from_before_its_history(panel):
    """Equal up to rounding, because the running totals pass through the earlier days."""
    w = windows(days=(0, 7, 28))
    before, after = forecasts(panel, w), forecasts(changed(panel, 4, slice(0, 420 - 28)), w)
    np.testing.assert_allclose(before[0], after[0], rtol=1e-9)
    np.testing.assert_allclose(before[1], after[1], rtol=1e-9)
    # 7 days of history really means 7
    after = forecasts(changed(panel, 4, slice(0, 420 - 7)), w)
    np.testing.assert_allclose(before[1][:2], after[1][:2], rtol=1e-9)
    assert not np.allclose(before[1][2], after[1][2])


def test_training_reads_nothing_from_the_new_store_or_after_the_cutoff(panel):
    base = model(panel)._training_rows()
    for other in (
        changed(panel, 4, slice(None)),
        changed(panel, 0, slice(CUTOFF, None)),
    ):
        for a, b in zip(base, model(other)._training_rows(), strict=True):
            np.testing.assert_array_equal(a, b)


def test_training_windows_stay_inside_the_data(panel):
    m = model(panel)
    w = m.training_windows()
    assert (w.origin - w.days).min() >= 0
    assert (w.origin + 7).max() <= CUTOFF
    assert set(w.store) == {0, 1, 2, 3} and set(w.days) == set(HISTORY_DAYS)


def test_pattern_and_level_recover_the_made_up_truth(panel):
    m = model(panel)
    w = windows()
    truth = 400 * WEEKDAY_PATTERN[panel.weekday[420:427]]
    np.testing.assert_allclose(m.pattern_forecast(w)[2], truth, rtol=0.12)
    # with no history the best guess is a typical store, which is far too small for this one
    assert m.level(w)[0] == m.typical_level[0] < 200


def test_adaptive_model_uses_the_history(panel):
    _, adaptive = forecasts(panel, windows())
    truth = 400 * WEEKDAY_PATTERN[panel.weekday[420:427]]
    error = np.abs(adaptive[:, :, 0] / truth - 1).mean(axis=1)
    assert error[0] > 0.4 and error[2] < 0.12


def test_quantiles_are_in_order(panel):
    pattern, adaptive = forecasts(panel, windows())
    assert (np.diff(pattern, axis=-1) >= 0).all() and (np.diff(adaptive, axis=-1) >= 0).all()


def test_weather_can_be_left_out(panel):
    other = copy.deepcopy(panel)
    other.rain, other.temperature = other.rain + 5, other.temperature * 2
    w = windows()
    a = model(panel, use_weather=False).fit().predict_adaptive(w)
    b = model(other, use_weather=False).fit().predict_adaptive(w)
    np.testing.assert_array_equal(a, b)


def test_weighted_quantile():
    values = np.array([3.0, 1.0, 2.0])
    assert weighted_quantile(values, np.ones(3), 0.5) == 2
    assert weighted_quantile(values, np.array([10.0, 1, 1]), 0.5) == 3
    big = np.random.default_rng(0).normal(size=20001)
    got = weighted_quantile(big, np.ones(20001), 0.9)
    assert got == pytest.approx(np.quantile(big, 0.9), abs=1e-3)
