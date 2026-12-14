"""Score forecasts in money: what gets thrown out against what could have been sold."""

import numpy as np


def cost(demand: np.ndarray, prepared: np.ndarray, quantile: float) -> np.ndarray:
    """Cost of preparing the wrong amount, in units of one wasted item.

    A wasted item costs 1 and a missed sale costs quantile / (1 - quantile), so 0.5 prices them
    the same, 0.75 makes a missed sale 3 times as bad and 0.9 makes it 9 times as bad. Preparing
    that quantile of demand is the cheapest plan (the newsvendor problem).
    """
    missed_sale = quantile / (1 - quantile)
    return np.where(demand > prepared, missed_sale * (demand - prepared), prepared - demand)
