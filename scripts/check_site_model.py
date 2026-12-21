"""Score the website's version of the model on the test year.

It knows less than the model in the main experiment: dates and sales only, no holidays,
promotions or weather, and neither does the store-only ridge it is compared with here. The
stores are split in 3 groups and each group is forecast by a model that never saw it.
"""

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from new_kitchen.anywhere import fit_anywhere, one_item_kitchens
from new_kitchen.data import load_panel
from new_kitchen.experiment import (
    PERIODS,
    established,
    make_windows,
    own_forecasts,
    period,
    relative_cost,
    score,
)
from new_kitchen.metrics import bootstrap_mean, days_to_reach
from new_kitchen.own import last_week, ridge

RESULTS = Path(__file__).resolve().parents[1] / "results"
DAYS = [7, 14, 28, 56, 91, 182, 364]
GROUPS = 3
UNKNOWN = ["promo", "promo_last", "holiday", "holiday_soon", "school_holiday", "rain"]

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--period", choices=PERIODS, default="test")
    name = parser.parse_args().period

    panel = load_panel()
    stores = established(panel)
    cutoff, origins = period(panel, name)
    tables = []
    for group in range(GROUPS):
        held_out = stores[group::GROUPS]
        model = fit_anywhere(panel, np.setdiff1d(stores, held_out), cutoff)
        kitchens = one_item_kitchens(panel, held_out)
        blank = {field: np.zeros_like(getattr(kitchens, field)) for field in UNKNOWN}
        blank["temperature"] = np.zeros_like(kitchens.temperature)
        kitchens = replace(kitchens, **blank)
        moved = model.moved_to(kitchens)
        for kitchen in kitchens.stores:
            w = make_windows(kitchens, kitchen, origins, DAYS)
            methods = {"own ridge": ridge, "last week": last_week}
            forecasts = own_forecasts(kitchens, w, methods, model.quantiles)
            forecasts["adaptive"] = moved.predict_adaptive(w)
            store, product = divmod(kitchen, len(panel.products))
            table = score(kitchens, w, forecasts, model.quantiles)
            tables.append(
                table.assign(store=panel.stores[held_out[store]], product=panel.products[product])
            )
    table = pd.concat(tables, ignore_index=True)
    keys = ["method", "store", "product", "days", "quantile"]
    table = table.groupby(keys, as_index=False)[["cost", "covered", "open_days", "demand"]].sum()

    relative = relative_cost(table)
    rows = []
    for q in model.quantiles:
        part = relative[relative["quantile"] == q]
        by_store = part.pivot(index="store", columns=["method", "days"], values="relative")
        own, adaptive = by_store["own ridge"][DAYS], by_store["adaptive"][DAYS]
        for n in DAYS:
            low, high = bootstrap_mean(adaptive[n] - own[n])
            rows.append(
                {
                    "quantile": q,
                    "days": n,
                    "last_week": by_store["last week"][n].mean(),
                    "own": own[n].mean(),
                    "adaptive": adaptive[n].mean(),
                    "change_low": low / own[n].mean(),
                    "change_high": high / own[n].mean(),
                    "own_days_needed": days_to_reach(DAYS, own.mean(), adaptive[n].mean()),
                }
            )
    out = pd.DataFrame(rows).round(4)
    if name == "test":
        out.to_csv(RESULTS / "site_model.csv", index=False)
    print(f"{len(by_store)} stores, {len(origins)} weeks")
    print(out.to_string(index=False))
    mine = table[table["method"] == "adaptive"].groupby(["quantile", "days"])
    covered = mine[["covered", "open_days"]].sum()
    print("\nshare of days on which the amount was enough")
    print((covered["covered"] / covered["open_days"]).unstack().round(2).to_string())
