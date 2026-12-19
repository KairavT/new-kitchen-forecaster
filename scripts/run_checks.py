"""Extra runs on the test year that question the main result. Run one check at a time.

weather    the adaptive model without weather, which the main run knows perfectly in advance
trees      a stronger learner on the store's own history, in case ridge is a weak rival
seed       other random pretend openings
donors     fewer existing stores to learn from
"""

import argparse
from pathlib import Path

import pandas as pd

from new_kitchen.data import load_panel
from new_kitchen.experiment import run
from new_kitchen.own import boosted_trees, ridge

RESULTS = Path(__file__).resolve().parents[1] / "results"
CHECKS = {
    "weather": {"no weather": {"use_weather": False}},
    "trees": {
        "own only": {
            "own_methods": {"own trees": boosted_trees, "own ridge": ridge},
            "with_chain": False,
            "days": [28, 91, 364],
        }
    },
    "seed": {"seed 1": {"seed": 1}, "seed 2": {"seed": 2}},
    "donors": {f"{n} stores": {"donors": n, "days": [7, 28, 91]} for n in (2, 4, 8, 16)},
}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("check", choices=CHECKS)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    panel, tables = load_panel(), []
    for name, options in CHECKS[args.check].items():
        options = {"own_methods": {}, **options}
        table = run(panel, "test", quantiles=[0.5], workers=args.workers, **options)
        tables.append(table.assign(run=name))
    table = pd.concat(tables, ignore_index=True)
    table.round(4).to_csv(RESULTS / f"check_{args.check}.csv", index=False)
    table["relative"] = table["cost"] / table["demand"]
    print(
        table.groupby(["run", "method", "days"])["relative"].mean().unstack().round(4).to_string()
    )
