"""Forecasts for a new store that borrow from the stores already open.

Two models share one idea, that stores differ in size far more than in shape:

- The pattern: how busy each day is relative to a store's normal level, learned from the other
  stores. Multiply by the new store's own level and it is a forecast.
- The adaptive model: gradient boosting trained on thousands of pretend openings in the other
  stores. It starts from the pattern, is also shown what the store-only ridge regression says,
  and learns how far to trust the new store's own days given how many of them there are.
"""

from copy import copy
from dataclasses import dataclass, field, replace

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from .data import Panel
from .own import HORIZON, design, ridge

LEVEL_DAYS = 56
WEEKS_BACK = 8
HISTORY_DAYS = [0, 7, 14, 28, 56, 91, 182, 364]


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
    quantiles: list[float] = field(default_factory=lambda: [0.5, 0.75, 0.9])
    episodes: int = 100
    iterations: int = 200
    learning_rate: float = 0.06
    leaves: int = 7
    use_weather: bool = True
    decimals: int | None = None
    seed: int = 0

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
        scaled = panel.demand / self.pattern * is_open
        self._scaled = running_total(scaled)
        self._scaled_square = running_total(scaled**2)
        self._open = running_total(panel.is_open.astype(float))

    def moved_to(self, panel: Panel) -> "ChainModel":
        """The same fitted model looking at other kitchens."""
        other = copy(self)
        other.panel = panel
        other._apply_pattern()
        return other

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

    def own_ridge(self, w: Windows) -> np.ndarray:
        """The store-only forecast for each of the next 7 days, NaN with nothing to learn from."""
        out = np.full((len(w), HORIZON), np.nan)
        for i, (s, p, origin, n) in enumerate(zip(w.store, w.product, w.origin, w.days)):
            past, ahead = np.arange(origin - n, origin), np.arange(origin, origin + HORIZON)
            is_open = self.panel.is_open[s, past]
            if is_open.any():
                known = design(self.panel, s, p, past)
                known_next = design(self.panel, s, p, ahead)
                history = self.panel.demand[s, p, past]
                out[i] = ridge(history, known, known_next, is_open, [0.5])[:, 0]
        return out

    def features(self, w: Windows) -> np.ndarray:
        """Shape (window, day, feature). Reads nothing from day `origin` on but the calendar,
        promotions and weather, and nothing before the store's `days` of history."""
        panel = self.panel
        s, p = w.store, w.product
        level, begin = self.level(w), w.origin - w.days
        size = len(w)

        def busy(days: int) -> np.ndarray:
            """Level over the last few days relative to the main level."""
            start = np.maximum(w.origin - days, begin)
            normal = window_sum(self._normal, start, w.origin, s, p)
            sales = window_sum(self._sales, start, w.origin, s, p)
            return np.where(normal > 0, sales / np.where(normal > 0, normal, 1), np.nan) / level

        start = np.maximum(w.origin - LEVEL_DAYS, begin)
        n_open = window_sum(self._open, start, w.origin, s)
        safe = np.maximum(n_open, 1)
        mean = window_sum(self._scaled, start, w.origin, s, p) / safe
        square = window_sum(self._scaled_square, start, w.origin, s, p) / safe
        spread = np.where(n_open > 1, np.sqrt(np.maximum(square - mean**2, 0)) / level, np.nan)
        per_window = [
            w.days.astype(float),
            n_open,
            np.log(level / self.typical_level[p]),
            busy(7),
            busy(28),
            busy(364),
            spread,
            p.astype(float),
        ]

        columns = [np.broadcast_to(c[:, None], (size, HORIZON)) for c in per_window]
        ahead = w.origin[:, None] + np.arange(HORIZON)
        s2, p2 = s[:, None], p[:, None]
        # the same weekday in recent weeks, compared with what the pattern expected of it
        sold, normal, seen = np.zeros((3, size, HORIZON))
        latest = np.full((size, HORIZON), np.nan)
        for week in range(WEEKS_BACK, 0, -1):
            day = ahead - 7 * week
            usable = (day >= begin[:, None]) & (day >= 0)
            day = np.maximum(day, 0)
            usable &= panel.is_open[s2, day]
            sold += np.where(usable, panel.demand[s2, p2, day], 0)
            normal += np.where(usable, self.pattern[s2, p2, day], 0)
            seen += usable
            ratio = panel.demand[s2, p2, day] / self.pattern[s2, p2, day] / level[:, None]
            latest = np.where(usable, ratio, latest)
        same_day = np.where(seen > 0, sold / np.where(seen > 0, normal, 1), np.nan)
        columns += [same_day / level[:, None], seen, latest]
        columns.append(self.own_ridge(w) / level[:, None])
        month = panel.dates.month.to_numpy()[ahead]
        columns += [
            self.pattern[s2, p2, ahead],
            panel.weekday[ahead],
            np.sin(2 * np.pi * month / 12),
            np.cos(2 * np.pi * month / 12),
            panel.holiday[s2, ahead],
            panel.holiday_soon[s2, ahead],
            panel.school_holiday[s2, ahead],
            panel.promo[s2, p2, ahead],
            panel.promo_last[s2, p2, ahead],
            panel.rain[s2, ahead],
            panel.temperature[s2, ahead],
            np.broadcast_to(np.arange(HORIZON), (size, HORIZON)),
        ]
        out = np.stack(columns, axis=-1).astype(float)
        # sums that should be equal differ in the 16th digit, and a tree can split on that
        return out if self.decimals is None else np.round(out, self.decimals)

    def training_windows(self) -> Windows:
        """Pretend openings: random stores, products, dates and lengths of history."""
        rng = np.random.default_rng(self.seed)
        n_product = len(self.panel.products)
        size = len(self.train) * n_product * self.episodes
        store = np.repeat(self.train, n_product * self.episodes)
        product = np.tile(np.repeat(np.arange(n_product), self.episodes), len(self.train))
        days = rng.choice(HISTORY_DAYS, size)
        origin = rng.integers(days, self.cutoff - HORIZON + 1)
        return Windows(store, product, origin, days)

    def _training_rows(self):
        """Features, demand as a multiple of the pattern forecast, and weights.

        The weight turns an error in that multiple into items as a share of the store's normal
        day, which is what the scores measure, so small and large stores count the same.
        """
        w = self.training_windows()
        ahead = w.origin[:, None] + np.arange(HORIZON)
        base = self.pattern_forecast(w)
        demand = self.panel.demand[w.store[:, None], w.product[:, None], ahead]
        opened = self.panel.is_open[:, : self.cutoff]
        normal = self.panel.demand[:, :, : self.cutoff].sum(2) / opened.sum(1).clip(1)[:, None]
        weight = base / normal[w.store, w.product][:, None]
        keep = self.panel.is_open[w.store[:, None], ahead]
        days = np.broadcast_to(w.days[:, None], keep.shape)
        return self.features(w)[keep], (demand / base)[keep], weight[keep], days[keep]

    def fit(self) -> "ChainModel":
        x, y, weight, days = self._training_rows()
        self.margins = np.ones((len(HISTORY_DAYS), len(self.quantiles)))
        for i, n in enumerate(HISTORY_DAYS):
            rows = days == n
            if not rows.any():  # too few openings to have drawn this length, so use them all
                rows[:] = True
            for k, q in enumerate(self.quantiles):
                self.margins[i, k] = weighted_quantile(y[rows], weight[rows], q)
        self.models = [
            HistGradientBoostingRegressor(
                loss="quantile",
                quantile=q,
                max_iter=self.iterations,
                learning_rate=self.learning_rate,
                max_leaf_nodes=self.leaves,
                min_samples_leaf=100,
                l2_regularization=1.0,
                early_stopping=False,
                random_state=self.seed,
            ).fit(x, y, sample_weight=weight)
            for q in self.quantiles
        ]
        return self

    def predict_pattern(self, w: Windows) -> np.ndarray:
        """Pattern forecast with a safety margin per history length. (window, day, quantile)"""
        margin = self.margins[np.searchsorted(HISTORY_DAYS, w.days)]
        return self.pattern_forecast(w)[:, :, None] * margin[:, None, :]

    def predict_adaptive(self, w: Windows) -> np.ndarray:
        x = self.features(w)
        flat = x.reshape(-1, x.shape[-1])
        multiple = np.stack([m.predict(flat) for m in self.models], axis=-1)
        # the quantiles are fitted separately, so put them in order where they cross
        multiple = np.maximum.accumulate(np.maximum(multiple, 0), axis=-1)
        return self.pattern_forecast(w)[:, :, None] * multiple.reshape(*x.shape[:2], -1)


def weighted_quantile(values: np.ndarray, weights: np.ndarray, quantile: float) -> float:
    order = np.argsort(values)
    reached = np.cumsum(weights[order]) >= quantile * weights.sum()
    return float(values[order][np.argmax(reached)])
