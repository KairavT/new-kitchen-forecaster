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


def bootstrap_mean(values: np.ndarray, repeats: int = 5000, seed: int = 0) -> tuple[float, float]:
    """95 percent interval of the mean when the stores (rows) are resampled."""
    values = np.asarray(values)
    picks = np.random.default_rng(seed).integers(0, len(values), (repeats, len(values)))
    low, high = np.percentile(values[picks].mean(axis=1), [2.5, 97.5])
    return float(low), float(high)


def days_to_reach(days: np.ndarray, scores: np.ndarray, target: float) -> float:
    """Days of history at which a falling score first gets down to target, or infinity.

    Interpolated on a log scale between the lengths that were tested.
    """
    days, scores = np.asarray(days, dtype=float), np.asarray(scores, dtype=float)
    below = np.flatnonzero(scores <= target)
    if not len(below):
        return float("inf")
    i = below[0]
    if i == 0:
        return float(days[0])
    share = (scores[i - 1] - target) / (scores[i - 1] - scores[i])
    return float(np.exp(np.log(days[i - 1]) + share * np.log(days[i] / days[i - 1])))
