"""Forecast any kitchen from nothing but dates and sales.

The experiment's model knows the bakery's products, promotions, holidays and weather. A kitchen
off the street has none of that, so this version learns from the bakeries with each product in
each store treated as one more kitchen that sells a single item.
"""

from dataclasses import fields, replace

import numpy as np
import pandas as pd

from .chain import HISTORY_DAYS, LEVEL_DAYS, ChainModel, Windows
from .data import Panel
from .experiment import established
from .own import HORIZON

FEWEST_DAYS = 7
MOST_DAYS = max(HISTORY_DAYS)
# 0.1 and 0.9 bound the likely range, the rest are plans for different costs of running out
RANGE_QUANTILES = [0.1, 0.5, 0.75, 0.9]


def one_item_kitchens(panel: Panel, stores: np.ndarray) -> Panel:
    """Turn every product of every store into a kitchen of its own."""
    n_product, n_day = len(panel.products), len(panel.dates)

    def spread(values: np.ndarray) -> np.ndarray:
        return np.repeat(values[stores], n_product, axis=0)

    def split(values: np.ndarray) -> np.ndarray:
        return values[stores].reshape(-1, 1, n_day)

    return Panel(
        stores=np.arange(len(stores) * n_product),
        products=np.array([0]),
        dates=panel.dates,
        demand=split(panel.demand),
        is_open=spread(panel.is_open),
        promo=split(panel.promo),
        promo_last=split(panel.promo_last),
        holiday=spread(panel.holiday),
        holiday_soon=spread(panel.holiday_soon),
        school_holiday=spread(panel.school_holiday),
        rain=spread(panel.rain),
        temperature=spread(panel.temperature),
    )


def with_jumps(kitchens: Panel, seed: int = 0) -> Panel:
    """Copies of the kitchens whose sales jump up or down for good about every 4 months.

    Established bakeries hardly ever do that, so a model that has only seen them takes a real
    jump for a blip. New kitchens do it often.
    """
    rng = np.random.default_rng(seed)
    n_kitchen, _, n_day = kitchens.demand.shape
    jumps = rng.random((n_kitchen, n_day)) < 1 / 120
    steps = np.where(jumps, rng.normal(0, 0.5, (n_kitchen, n_day)), 0)
    return replace(kitchens, demand=kitchens.demand * np.exp(steps.cumsum(axis=1))[:, None])


def stack(one: Panel, two: Panel) -> Panel:
    """Both sets of kitchens side by side."""
    joined = {
        f.name: np.concatenate([getattr(one, f.name), getattr(two, f.name)])
        for f in fields(Panel)
        if f.name not in ("stores", "products", "dates")
    }
    stores = np.arange(len(one.stores) + len(two.stores))
    return Panel(stores=stores, products=one.products, dates=one.dates, **joined)


def fit_anywhere(
    panel: Panel, stores: np.ndarray | None = None, cutoff: int | None = None, **options
) -> ChainModel:
    """Learn from every established store over the whole of the data, without the weather."""
    kitchens = one_item_kitchens(panel, established(panel) if stores is None else stores)
    kitchens = stack(kitchens, with_jumps(kitchens))
    cutoff = len(kitchens.dates) if cutoff is None else cutoff
    # rounded so that the browser, which adds up in another order, takes the same branches
    options = {"use_weather": False, "decimals": 9, "quantiles": RANGE_QUANTILES, **options}
    return ChainModel(kitchens, kitchens.stores, cutoff, **options).fit()


def clean_sales(sales: pd.DataFrame) -> pd.DataFrame:
    """Daily sales in date order, one column per item, or a ValueError saying what is wrong.

    A day that is missing, or on which nothing sold, is a closed day.
    """
    try:
        dates = pd.DatetimeIndex(pd.to_datetime(sales.index)).normalize()
        amounts = sales.astype(float)
    except (ValueError, TypeError) as error:
        raise ValueError(f"could not read the dates and sales: {error}") from None
    if dates.hasnans or not np.isfinite(amounts.to_numpy()).all():
        raise ValueError("dates and sales cannot be blank")
    if (amounts.to_numpy() < 0).any():
        raise ValueError("sales cannot be negative")
    if dates.has_duplicates:
        raise ValueError(f"{dates[dates.duplicated()][0].date()} appears more than once")
    if amounts.columns.has_duplicates:
        raise ValueError("two items have the same name")
    if not amounts.to_numpy().any():
        raise ValueError("there are no sales to learn from")
    daily = amounts.set_axis(dates).sort_index()
    daily = daily.reindex(pd.date_range(daily.index[0], daily.index[-1]), fill_value=0.0)
    if not daily.iloc[-FEWEST_DAYS:].to_numpy().any():
        raise ValueError("nothing was sold in the last 7 days")
    first_sale = daily.any(axis=1).to_numpy().argmax()
    if len(daily) - first_sale < FEWEST_DAYS:
        raise ValueError(
            f"at least {FEWEST_DAYS} days of sales are needed, this has {len(daily) - first_sale}"
        )
    return daily.iloc[first_sale:]


def as_panel(dates: pd.DatetimeIndex, sales: np.ndarray, is_open: np.ndarray) -> Panel:
    """One kitchen selling one item, with the week to forecast added at the end."""
    dates = pd.date_range(dates[0], periods=len(dates) + HORIZON)
    nothing = np.zeros((1, len(dates)))
    return Panel(
        stores=np.array([0]),
        products=np.array([0]),
        dates=dates,
        demand=np.concatenate([sales, np.zeros(HORIZON)])[None, None, :],
        is_open=np.concatenate([is_open, np.ones(HORIZON, bool)])[None, :],
        promo=nothing[None],
        promo_last=nothing[None],
        holiday=nothing,
        holiday_soon=nothing,
        school_holiday=nothing,
        rain=nothing,
        temperature=nothing,
    )


def forecast_next_week(model: ChainModel, sales: pd.DataFrame) -> pd.DataFrame:
    """Amount to prepare of each item on each of the 7 days after the last date in `sales`.

    `sales` has dates as its index and a column per item. The result has a row per item and day
    and a column per quantile. An item sold for fewer than 7 days is NaN, because there is too
    little to go on, and one that has not sold for 8 weeks is zero.
    """
    daily = clean_sales(sales)
    is_open = daily.any(axis=1).to_numpy()
    week = pd.date_range(daily.index[-1] + pd.Timedelta(days=1), periods=HORIZON, name="date")
    out = {}
    for item in daily:
        sold = daily[item].to_numpy()
        # an item new to the menu starts its history at its first sale, like a new kitchen
        start = max(np.flatnonzero(sold)[0], len(sold) - MOST_DAYS) if sold.any() else 0
        days = len(sold) - start
        if not sold[-LEVEL_DAYS:].any():
            amounts = np.zeros((HORIZON, len(model.quantiles)))
        elif days < FEWEST_DAYS:
            amounts = np.full((HORIZON, len(model.quantiles)), np.nan)
        else:
            panel = as_panel(daily.index[start:], sold[start:], is_open[start:])
            window = Windows(*(np.array([n]) for n in (0, 0, days, days)))
            amounts = model.moved_to(panel).predict_adaptive(window)[0]
        out[item] = pd.DataFrame(amounts, index=week, columns=model.quantiles)
    return pd.concat(out, names=["item"])
