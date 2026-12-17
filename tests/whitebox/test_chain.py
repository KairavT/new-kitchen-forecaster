import copy

import numpy as np
from conftest import WEEKDAY_PATTERN

from new_kitchen.chain import HISTORY_DAYS, ChainModel, Windows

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
    return ChainModel(panel, train=[0, 1, 2, 3], cutoff=CUTOFF, episodes=20, **kwargs)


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
