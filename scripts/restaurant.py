"""Does what the bakeries taught carry over to a restaurant?

Forecasts 7 ingredients at YAZ, a restaurant the model has never seen, from dates and sales
alone. Nothing was tuned on it.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from new_kitchen.anywhere import as_panel, fit_anywhere
from new_kitchen.chain import HISTORY_DAYS
from new_kitchen.data import load_panel, load_restaurant
from new_kitchen.experiment import ORIGIN_STEP, OWN_METHODS, make_windows, own_forecasts, score
from new_kitchen.own import HORIZON

RESULTS = Path(__file__).resolve().parents[1] / "results"

if __name__ == "__main__":
    model = fit_anywhere(load_panel())
    restaurant = load_restaurant()
    days = [n for n in HISTORY_DAYS if n > 0]
    is_open = restaurant.any(axis=1).to_numpy()
    tables = []
    for item in restaurant:
        panel = as_panel(restaurant.index, restaurant[item].to_numpy(dtype=float), is_open)
        origins = np.arange(max(days), len(restaurant) - HORIZON + 1, ORIGIN_STEP)
        w = make_windows(panel, 0, origins, days)
        forecasts = own_forecasts(panel, w, OWN_METHODS, model.quantiles)
        moved = model.moved_to(panel)
        forecasts["pattern"] = moved.predict_pattern(w)
        forecasts["adaptive"] = moved.predict_adaptive(w)
        tables.append(score(panel, w, forecasts, model.quantiles).assign(product=item))
    table = pd.concat(tables, ignore_index=True)
    keys = ["method", "product", "days", "quantile"]
    table = table.groupby(keys, as_index=False)[["cost", "covered", "open_days", "demand"]].sum()
    table.round(4).to_csv(RESULTS / "restaurant.csv", index=False)
    table["relative"] = table["cost"] / table["demand"]
    print(f"{len(origins)} weeks, {len(restaurant.columns)} ingredients")
    means = table.groupby(["quantile", "method", "days"])["relative"].mean().unstack()
    print(means.round(3).to_string())
    adaptive = table[table["method"] == "adaptive"]
    covered = adaptive.groupby(["quantile", "days"])[["covered", "open_days"]].sum()
    print("\nshare of days on which the adaptive amount was enough")
    print((covered["covered"] / covered["open_days"]).unstack().round(2).to_string())
    middle = table[(table["quantile"] == 0.5) & (table["days"] == 7)]
    print(middle.pivot(index="product", columns="method", values="relative").round(3).to_string())
