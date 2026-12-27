"""Pretend each store has just opened and score every method at every length of history."""

import os
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np
import pandas as pd

from .chain import HISTORY_DAYS, ChainModel, Windows
from .data import Panel
from .metrics import cost
from .own import HORIZON, design, last_week, ridge, weekday_average

QUANTILES = [0.5, 0.75, 0.9]
# Everything was chosen on the tuning period. The test year only scores the result.
PERIODS = {"tune": ("2017-07-01", "2018-05-01"), "test": ("2018-05-01", "2019-05-01")}
ORIGIN_STEP = 14


def period(panel: Panel, name: str) -> tuple[int, np.ndarray]:
    """The day training must stop, and the days forecasts are made: every second week after it."""
    first, last = (np.searchsorted(panel.dates, pd.Timestamp(d)) for d in PERIODS[name])
    return int(first), np.arange(first, last - HORIZON + 1, ORIGIN_STEP)


def established(panel: Panel) -> np.ndarray:
    """Stores already selling at the start of the data. The other two open partway through."""
    return np.flatnonzero(panel.first_open < 10)


def make_windows(panel: Panel, store: int, origins: np.ndarray, days: list[int]) -> Windows:
    """Every product, day and length of history. A forecast made right after a week in which the
    store was shut is left out for every method, because a 7-day history would hold nothing."""
    origins = np.array([o for o in origins if panel.is_open[store, max(0, o - 7) : o].any()])
    grid = np.meshgrid(np.arange(len(panel.products)), origins, days, indexing="ij")
    product, origin, n = (g.ravel() for g in grid)
    return Windows(np.full(len(product), store), product, origin, n)


def own_forecasts(
    panel: Panel, w: Windows, methods: dict, quantiles: list[float] = QUANTILES
) -> dict[str, np.ndarray]:
    """Run the methods that only see the store itself. NaN where there is no history to use."""
    out = {name: np.full((len(w), HORIZON, len(quantiles)), np.nan) for name in methods}
    for i in range(len(w)):
        s, p, origin, n = w.store[i], w.product[i], w.origin[i], w.days[i]
        past, ahead = np.arange(origin - n, origin), np.arange(origin, origin + HORIZON)
        if n == 0 or not panel.is_open[s, past].any():
            continue
        history, is_open = panel.demand[s, p, past], panel.is_open[s, past]
        for name, method in methods.items():
            if method is last_week or method is weekday_average:
                out[name][i] = method(history, is_open, quantiles)
            else:
                known, known_next = design(panel, s, p, past), design(panel, s, p, ahead)
                out[name][i] = method(history, known, known_next, is_open, quantiles)
    return out


OWN_METHODS = {
    "last week": last_week,
    "weekday average": weekday_average,
    "own ridge": ridge,
}


def score(
    panel: Panel, w: Windows, forecasts: dict[str, np.ndarray], quantiles: list[float] = QUANTILES
) -> pd.DataFrame:
    """Total cost and total demand per method, length of history, product and quantile."""
    ahead = w.origin[:, None] + np.arange(HORIZON)
    demand = panel.demand[w.store[:, None], w.product[:, None], ahead]
    is_open = panel.is_open[w.store[:, None], ahead]
    rows = []
    for name, forecast in forecasts.items():
        for k, q in enumerate(quantiles):
            costs = np.where(is_open, cost(demand, forecast[:, :, k], q), 0).sum(axis=1)
            covered = np.where(is_open, demand <= forecast[:, :, k], 0).sum(axis=1)
            rows.append(
                pd.DataFrame(
                    {
                        "method": name,
                        "store": panel.stores[w.store],
                        "product": panel.products[w.product],
                        "origin": w.origin,
                        "days": w.days,
                        "quantile": q,
                        "cost": costs,
                        "covered": covered,
                        "open_days": is_open.sum(axis=1),
                        "demand": np.where(is_open, demand, 0).sum(axis=1),
                    }
                )
            )
    return pd.concat(rows, ignore_index=True)


def run_store(
    store: int,
    panel: Panel,
    name: str,
    own_methods: dict,
    days: list[int],
    with_chain: bool = True,
    quantiles: list[float] = QUANTILES,
    donors: int | None = None,
    **options,
) -> pd.DataFrame:
    """Train on every other established store, or `donors` random ones, and treat this one as new."""
    cutoff, origins = period(panel, name)
    others = np.setdiff1d(established(panel), [store])
    if donors is not None:
        others = np.random.default_rng(store).choice(others, donors, replace=False)
    w = make_windows(panel, store, origins, days)
    forecasts = own_forecasts(panel, w, own_methods, quantiles)
    if with_chain:
        model = ChainModel(panel, others, cutoff, quantiles=quantiles, **options).fit()
        forecasts["pattern"] = model.predict_pattern(w)
        forecasts["adaptive"] = model.predict_adaptive(w)
    table = score(panel, w, forecasts, quantiles)
    keys = ["method", "store", "product", "days", "quantile"]
    return table.groupby(keys, as_index=False)[["cost", "covered", "open_days", "demand"]].sum(
        min_count=1
    )


def run(
    panel: Panel,
    name: str,
    stores: np.ndarray | None = None,
    own_methods: dict | None = None,
    days: list[int] = HISTORY_DAYS,
    workers: int = 4,
    **options,
) -> pd.DataFrame:
    """Score every store as the new one, a few stores at a time."""
    stores = established(panel) if stores is None else stores
    methods = OWN_METHODS if own_methods is None else own_methods
    job = partial(run_store, panel=panel, name=name, own_methods=methods, days=days, **options)
    # one thread per worker process, otherwise every worker claims every core
    os.environ["OMP_NUM_THREADS"] = "1"
    with ProcessPoolExecutor(workers) as pool:
        return pd.concat(pool.map(job, stores), ignore_index=True)


def relative_cost(table: pd.DataFrame) -> pd.DataFrame:
    """Cost per item sold in each store, averaging products so each counts the same.

    At quantile 0.5 this is the usual percentage error (WAPE).
    """
    table = table.assign(relative=table["cost"] / table["demand"])
    keys = ["method", "quantile", "days", "store"]
    return table.groupby(keys)["relative"].mean().reset_index()
