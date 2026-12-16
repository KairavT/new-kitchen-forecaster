"""Forecasts that use nothing but the new store's own history.

Each takes the store's sales in the n days before the forecast is made and returns, for each of
the next 7 days, the amount to prepare at every quantile asked for.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from .data import Panel

HORIZON = 7


def design(panel: Panel, store: int, product: int, days: np.ndarray) -> np.ndarray:
    """What is known in advance about each day. Weekdays are one column each."""
    return np.column_stack(
        [
            np.eye(7)[panel.weekday[days]],
            panel.holiday[store, days],
            panel.holiday_soon[store, days],
            panel.school_holiday[store, days],
            panel.promo[store, product, days],
            panel.promo_last[store, product, days],
            panel.rain[store, days] / 10,
            (panel.temperature[store, days] - 10) / 10,
        ]
    )


def add_margin(point: np.ndarray, errors: np.ndarray, quantiles: list[float]) -> np.ndarray:
    """Shift a point forecast by the quantiles of its own past errors. Shape (day, quantile).

    The median shift only corrects a lean to one side, and from a handful of days it is mostly
    noise, so it is phased in as the errors add up. The higher quantiles are the safety margin.
    """
    errors = errors[np.isfinite(errors)]
    if not len(errors):
        return np.maximum(np.repeat(point[:, None], len(quantiles), axis=1), 0)
    trust = [len(errors) / (len(errors) + 28) if q == 0.5 else 1 for q in quantiles]
    return np.maximum(point[:, None] + np.quantile(errors, quantiles) * trust, 0)


def last_week(history: np.ndarray, is_open: np.ndarray, quantiles: list[float]) -> np.ndarray:
    """Prepare what sold on the same day last week. History must end the day before the forecast."""
    seen = np.where(is_open, history, np.nan)
    weeks = seen[len(seen) % 7 :].reshape(-1, 7)
    # a closed day falls back to the last open one, then to the average of the whole history
    point = pd.DataFrame(weeks).ffill().to_numpy()[-1]
    point = np.where(np.isfinite(point), point, np.nanmean(seen))
    errors = (weeks[1:] - weeks[:-1]).ravel()
    # centred, so that the plain forecast is exactly last week
    if np.isfinite(errors).any():
        errors = errors - np.nanmedian(errors)
    return add_margin(point, errors, quantiles)


def weekday_average(history: np.ndarray, is_open: np.ndarray, quantiles: list[float]) -> np.ndarray:
    """Prepare the average of the same weekday over the whole history."""
    seen = np.where(is_open, history, np.nan)
    weeks = seen[len(seen) % 7 :].reshape(-1, 7)
    count = np.isfinite(weeks).sum(axis=0)
    total = np.nansum(weeks, axis=0)
    point = np.where(count > 0, total / np.maximum(count, 1), np.nanmean(seen))
    # each day's error against the average of the other weeks, so it is not flattered by itself
    others = np.where(count > 1, (total - weeks) / np.maximum(count - 1, 1), np.nan)
    return add_margin(point, (weeks - others).ravel(), quantiles)


def ridge(
    history: np.ndarray,
    known: np.ndarray,
    known_next: np.ndarray,
    is_open: np.ndarray,
    quantiles: list[float],
    penalty: float = 1.0,
    half_life: float = 112.0,
) -> np.ndarray:
    """Weighted ridge regression on the calendar, promotions and weather, recent days first."""
    y, x = history[is_open], known[is_open]
    age = np.arange(len(history), 0, -1)[is_open]
    weight = 0.5 ** (age / half_life)
    level = np.average(y, weights=weight)
    if level == 0:
        return np.zeros((len(known_next), len(quantiles)))
    gram = (x * weight[:, None]).T @ x + penalty * np.eye(x.shape[1])
    solve = np.linalg.solve(gram, (x * weight[:, None]).T)
    coef = solve @ (y / level - 1)
    fitted = x @ coef
    # leave-one-out errors, without refitting
    leverage = np.einsum("ij,ji->i", x, solve)
    errors = (y / level - 1 - fitted) / np.maximum(1 - leverage, 0.05)
    return level * add_margin(1 + known_next @ coef, errors, quantiles)


def boosted_trees(
    history: np.ndarray,
    known: np.ndarray,
    known_next: np.ndarray,
    is_open: np.ndarray,
    quantiles: list[float],
) -> np.ndarray:
    """Gradient boosting on the store's own days, to check that ridge is not a weak rival."""
    out = []
    for q in quantiles:
        model = HistGradientBoostingRegressor(
            loss="quantile", quantile=q, max_iter=80, max_leaf_nodes=7, min_samples_leaf=5
        )
        out.append(model.fit(known[is_open], history[is_open]).predict(known_next))
    return np.maximum(np.stack(out, axis=-1), 0)
