"""Forecasts for a new store that borrow from the stores already open.

Stores differ in size far more than in shape. The pattern is how busy each day is relative to a
store's normal level, learned from the other stores. Multiply by the new store's own level and it
is a forecast.
"""

from dataclasses import dataclass, replace

import numpy as np

from .data import Panel
from .own import HORIZON

LEVEL_DAYS = 56


def pattern_design(panel: Panel, product: int) -> np.ndarray:
    """What is known in advance about each day, shape (store, day, feature)."""
    shape = panel.is_open.shape
    weekday = np.broadcast_to(np.eye(7)[panel.weekday], (*shape, 7))
    month = np.broadcast_to(np.eye(12)[panel.dates.month - 1], (*shape, 12))
    rest = np.stack(
        [
            panel.holiday,
            panel.holiday_soon,
            panel.school_holiday,
            panel.promo[:, product],
            panel.promo_last[:, product],
            panel.rain / 10,
            (panel.temperature - 10) / 10,
        ],
        axis=-1,
    )
    return np.concatenate([weekday, month, rest], axis=-1)


def window_sum(values: np.ndarray, start: np.ndarray, stop: np.ndarray, *index) -> np.ndarray:
    """Sum of values[*index, start:stop] for many windows at once, from a running total."""
    return values[(*index, stop)] - values[(*index, start)]


def running_total(values: np.ndarray) -> np.ndarray:
    return np.concatenate([np.zeros((*values.shape[:-1], 1)), np.cumsum(values, axis=-1)], axis=-1)


@dataclass
class Windows:
    """Forecasts to make: at day `origin`, for the next 7 days, after seeing `days` of history."""

    store: np.ndarray
    product: np.ndarray
    origin: np.ndarray
    days: np.ndarray

    def __len__(self) -> int:
        return len(self.store)


@dataclass
class ChainModel:
    """Learned from the stores in `train` using only days before `cutoff`."""

    panel: Panel
    train: np.ndarray
    cutoff: int
    use_weather: bool = True

    def __post_init__(self) -> None:
        self.train = np.asarray(self.train)
        if not self.use_weather:
            self.panel = replace(
                self.panel, rain=0 * self.panel.rain, temperature=0 * self.panel.temperature
            )
        self._fit_pattern()

    def _fit_pattern(self) -> None:
        """Learn the pattern of each product and how big a typical store is."""
        panel, stop = self.panel, self.cutoff
        n_product = len(panel.products)
        self.pattern_coef = []
        self.typical_level = np.zeros(n_product)
        for p in range(n_product):
            x = pattern_design(panel, p)
            is_open = panel.is_open[self.train, :stop]
            sales = panel.demand[self.train, p, :stop]
            level = sales.sum(axis=1) / is_open.sum(axis=1)
            y = (sales / level[:, None])[is_open]
            rows = x[self.train, :stop][is_open]
            gram = rows.T @ rows + np.eye(rows.shape[1])
            self.pattern_coef.append(np.linalg.solve(gram, rows.T @ (y - 1)))
        self._apply_pattern()
        year = slice(max(0, stop - 364), stop)
        for p in range(n_product):
            recent = panel.demand[self.train, p, year].sum(axis=1)
            normal = (self.pattern[self.train, p, year] * panel.is_open[self.train, year]).sum(1)
            self.typical_level[p] = np.median(recent / normal)

    def _apply_pattern(self) -> None:
        """How busy the pattern expects every day in the panel to be, and running totals."""
        panel = self.panel
        self.pattern = np.stack(
            [
                np.maximum(1 + pattern_design(panel, p) @ coef, 0.1)
                for p, coef in enumerate(self.pattern_coef)
            ],
            axis=1,
        )
        is_open = panel.is_open[:, None]
        self._sales = running_total(panel.demand)
        self._normal = running_total(self.pattern * is_open)

    def level(self, w: Windows) -> np.ndarray:
        """How big the store is: recent sales over what the pattern expected of a size-1 store.

        With nothing sold yet, the median of the other stores.
        """
        start = w.origin - np.minimum(w.days, LEVEL_DAYS)
        sales = window_sum(self._sales, start, w.origin, w.store, w.product)
        normal = window_sum(self._normal, start, w.origin, w.store, w.product)
        known = sales > 0
        return np.where(known, sales / np.where(known, normal, 1), self.typical_level[w.product])

    def pattern_forecast(self, w: Windows) -> np.ndarray:
        """Level times pattern for each of the next 7 days, shape (window, day)."""
        ahead = w.origin[:, None] + np.arange(HORIZON)
        return self.level(w)[:, None] * self.pattern[w.store[:, None], w.product[:, None], ahead]
