"""Score the two stores that really opened during the data, week by week from their first day.

The model is trained on the 33 established stores up to 30 April 2018, before either opened, and
every choice in it was already fixed.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from new_kitchen.chain import ChainModel, Windows
from new_kitchen.data import load_panel
from new_kitchen.experiment import (
    OWN_METHODS,
    QUANTILES,
    established,
    own_forecasts,
    period,
    score,
)
from new_kitchen.own import HORIZON

RESULTS = Path(__file__).resolve().parents[1] / "results"
STAGES = [-1, 0, 28, 84, 182, 400]
LABELS = ["0 days", "7 to 28 days", "35 to 84 days", "91 to 182 days", "over 182 days"]

if __name__ == "__main__":
    panel = load_panel()
    cutoff, _ = period(panel, "test")
    model = ChainModel(panel, established(panel), cutoff, quantiles=QUANTILES).fit()
    tables = []
    for store in np.setdiff1d(np.arange(len(panel.stores)), established(panel)):
        opened = panel.first_open[store]
        assert opened >= cutoff
        origins = np.arange(opened, len(panel.dates) - HORIZON + 1, 7)
        grid = np.meshgrid(np.arange(len(panel.products)), origins, indexing="ij")
        product, origin = (g.ravel() for g in grid)
        w = Windows(np.full(len(product), store), product, origin, origin - opened)
        forecasts = own_forecasts(panel, w, OWN_METHODS)
        forecasts["pattern"] = model.predict_pattern(w)
        forecasts["adaptive"] = model.predict_adaptive(w)
        tables.append(score(panel, w, forecasts))
        print(f"store {panel.stores[store]} opened {panel.dates[opened].date()}")
    table = pd.concat(tables, ignore_index=True)
    table.round(4).to_csv(RESULTS / "real_openings.csv", index=False)
    table["stage"] = pd.cut(table["days"], STAGES, labels=LABELS)
    for (q, store), part in table.groupby(["quantile", "store"]):
        sums = part.groupby(["method", "stage", "product"], observed=True)[["cost", "demand"]]
        sums = sums.sum(min_count=1)
        relative = (sums["cost"] / sums["demand"]).groupby(["method", "stage"], observed=True)
        print(f"\nstore {store}, quantile {q}\n{relative.mean().unstack().round(3).to_string()}")
