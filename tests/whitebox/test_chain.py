import numpy as np
from conftest import WEEKDAY_PATTERN

from new_kitchen.chain import ChainModel, Windows

CUTOFF = 400


def windows(origin=420, days=(0, 7, 28, 364), store=4):
    n = len(days)
    return Windows(np.full(n, store), np.zeros(n, int), np.full(n, origin), np.array(days))


def model(panel, **kwargs):
    return ChainModel(panel, train=[0, 1, 2, 3], cutoff=CUTOFF, **kwargs)


def test_pattern_and_level_recover_the_made_up_truth(panel):
    m = model(panel)
    w = windows()
    truth = 400 * WEEKDAY_PATTERN[panel.weekday[420:427]]
    np.testing.assert_allclose(m.pattern_forecast(w)[2], truth, rtol=0.12)
    # with no history the best guess is a typical store, which is far too small for this one
    assert m.level(w)[0] == m.typical_level[0] < 200
