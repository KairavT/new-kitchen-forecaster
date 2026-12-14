import numpy as np
import pytest

from new_kitchen.metrics import cost


def test_cost_prices_waste_and_missed_sales():
    demand, prepared = np.array([10.0, 10.0]), np.array([12.0, 8.0])
    np.testing.assert_allclose(cost(demand, prepared, 0.5), [2, 2])
    np.testing.assert_allclose(cost(demand, prepared, 0.75), [2, 6])
    np.testing.assert_allclose(cost(demand, prepared, 0.9), [2, 18])


@pytest.mark.parametrize("quantile", [0.5, 0.75, 0.9])
def test_the_matching_quantile_is_the_cheapest_plan(quantile):
    demand = np.random.default_rng(0).gamma(4, 10, 20000)
    plans = np.quantile(demand, np.arange(0.05, 1, 0.05))
    costs = [cost(demand, plan, quantile).mean() for plan in plans]
    assert np.arange(0.05, 1, 0.05)[np.argmin(costs)] == pytest.approx(quantile)
