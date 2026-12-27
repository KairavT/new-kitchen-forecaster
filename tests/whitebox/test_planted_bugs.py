"""Written for bugs that scripts/plant_bugs.py planted and the other tests let through."""

import numpy as np
import pytest

from new_kitchen.chain import HISTORY_DAYS, ChainModel, Windows
from new_kitchen.data import make_panel
from new_kitchen.own import add_margin, weekday_average


def test_a_store_is_open_if_any_product_sold(frame):
    row = (frame["store"] == 1) & (frame["product"] == 109) & (frame["date"] == "2016-03-01")
    frame.loc[row, "demand"] = 0
    panel = make_panel(frame)
    assert panel.is_open[0, panel.day("2016-03-01")]


def test_weekday_average_errors_leave_the_day_itself_out():
    """Mondays of 10 and 20 miss each other by 10, not by 5."""
    history = np.array([10.0, 50, 50, 50, 50, 50, 50, 20, 50, 50, 50, 50, 50, 50])
    out = weekday_average(history, np.ones(14, bool), [0.5, 1.0])
    assert out[0, 0] == 15 and out[0, 1] == 15 + 10


def test_a_plan_is_never_negative():
    out = add_margin(np.array([1.0]), np.full(50, -5.0), [0.1, 0.9])
    np.testing.assert_array_equal(out, [[0, 0]])


@pytest.fixture
def model(panel):
    return ChainModel(panel, [0, 1, 2, 3], cutoff=400, episodes=20, iterations=20)


def test_weekday_features_read_the_same_weekday(panel, model):
    w = Windows(np.array([4]), np.array([0]), np.array([420]), np.array([14]))
    features = model.features(w)[0]
    level = model.level(w)[0]
    scaled = panel.demand[4, 0] / model.pattern[4, 0] / level
    for day in range(7):
        one, two = 420 + day - 7, 420 + day - 14
        both = panel.demand[4, 0, [one, two]].sum() / model.pattern[4, 0, [one, two]].sum()
        assert features[day, 8] == pytest.approx(both / level)
        assert features[day, 9] == 2
        assert features[day, 10] == pytest.approx(scaled[one])


def test_crossed_quantiles_are_raised_not_lowered(panel, model):
    class Fixed:
        def __init__(self, value):
            self.value = value

        def predict(self, x):
            return np.full(len(x), self.value)

    model.models = [Fixed(1.0), Fixed(0.8), Fixed(1.5)]
    w = Windows(np.array([4]), np.array([0]), np.array([420]), np.array([28]))
    multiple = model.predict_adaptive(w)[0] / model.pattern_forecast(w)[0][:, None]
    np.testing.assert_allclose(multiple, np.tile([1.0, 1.0, 1.5], (7, 1)))


def test_the_pattern_margin_matches_the_length_of_history(model):
    model.margins = np.arange(1.0, 25).reshape(8, 3)
    n = np.array(HISTORY_DAYS)
    w = Windows(np.full(8, 4), np.zeros(8, int), np.full(8, 420), n)
    margin = model.predict_pattern(w)[:, 0] / model.pattern_forecast(w)[:, :1]
    np.testing.assert_allclose(margin, model.margins)
