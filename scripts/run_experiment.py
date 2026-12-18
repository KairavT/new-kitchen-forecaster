"""Treat each of the 33 established stores as new and score every method. About a minute.

python scripts/run_experiment.py --period tune    the period everything was chosen on
python scripts/run_experiment.py --period test    the final year, the results in the README
"""

import argparse
from pathlib import Path

from new_kitchen.data import load_panel
from new_kitchen.experiment import PERIODS, relative_cost, run

RESULTS = Path(__file__).resolve().parents[1] / "results"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--period", choices=PERIODS, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    table = run(load_panel(), args.period, workers=args.workers)
    table.round(4).to_csv(RESULTS / f"{args.period}.csv", index=False)
    scores = relative_cost(table).groupby(["quantile", "method", "days"])["relative"].mean()
    print(scores.unstack().round(3).to_string())
