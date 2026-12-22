"""Plant one bug at a time in a copy of the code and check that the white box tests notice.

Coverage only says a line ran. This says a test would fail if the line were wrong.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUGS = [
    ("weekday off by one", "data.py", "self.dates.day_of_week.to_numpy()", "(self.dates.day_of_week.to_numpy() + 1) % 7"),
    ("a store counts as open only if everything sold", "data.py", "(demand > 0).any(axis=1)", "(demand > 0).all(axis=1)"),
    ("changed download accepted", "data.py", "hexdigest() != digest", "hexdigest() == ''"),
    ("missed sale priced wrongly", "metrics.py", "missed_sale = quantile / (1 - quantile)", "missed_sale = quantile"),
    ("days saved not on a log scale", "metrics.py", "np.exp(np.log(days[i - 1]) + share * np.log(days[i] / days[i - 1]))", "days[i - 1] + share * (days[i] - days[i - 1])"),
    ("bootstrap resamples nothing", "metrics.py", "values[picks].mean(axis=1)", "np.full(repeats, values.mean())"),
    ("closed day last week read as zero", "own.py", "pd.DataFrame(weeks).ffill().to_numpy()[-1]", "np.nan_to_num(weeks[-1])"),
    ("average flattered by the day itself", "own.py", "(total - weeks) / np.maximum(count - 1, 1)", "total / np.maximum(count, 1)"),
    ("oldest days weigh most", "own.py", "np.arange(len(history), 0, -1)", "np.arange(1, len(history) + 1)"),
    ("ridge without a penalty", "own.py", "penalty * np.eye(x.shape[1])", "1e-9 * np.eye(x.shape[1])"),
    ("ridge errors not leave-one-out", "own.py", "/ np.maximum(1 - leverage, 0.05)", "/ 1"),
    ("median shift not phased in", "own.py", "len(errors) / (len(errors) + 28)", "1"),
    ("negative amounts allowed", "own.py", "np.quantile(errors, quantiles) * trust, 0)", "np.quantile(errors, quantiles) * trust, -1e9)"),
    ("level reads the day being forecast", "chain.py", "sales = window_sum(self._sales, start, w.origin, w.store, w.product)", "sales = window_sum(self._sales, start, w.origin + 1, w.store, w.product)"),
    ("training runs past the cutoff", "chain.py", "self.cutoff - HORIZON + 1)", "self.cutoff + 30)"),
    ("pattern learned past the cutoff", "chain.py", "panel, stop = self.panel, self.cutoff", "panel, stop = self.panel, self.cutoff + 30"),
    ("same weekday off by a day", "chain.py", "day = ahead - 7 * week", "day = ahead - 7 * week - 1"),
    ("more history read than given", "chain.py", "usable = (day >= begin[:, None]) & (day >= 0)", "usable = day >= 0"),
    ("training weights dropped", "chain.py", "return self.features(w)[keep], (demand / base)[keep], weight[keep]", "return self.features(w)[keep], (demand / base)[keep], np.ones(keep.sum())"),
    ("quantiles may cross", "chain.py", "np.maximum.accumulate(np.maximum(multiple, 0), axis=-1)", "-np.maximum.accumulate(-multiple, axis=-1)"),
    ("months run together", "chain.py", "np.eye(12)[panel.dates.month - 1]", "np.eye(12)[panel.dates.month // 2]"),
    ("weather switch ignored", "chain.py", "if not self.use_weather:", "if False:"),
    ("margin for the wrong history length", "chain.py", "np.searchsorted(HISTORY_DAYS, w.days)", "0 * w.days"),
    ("recent level reads a fixed window", "chain.py", "start = np.maximum(w.origin - days, begin)", "start = begin"),
    ("an item's days counted as closed", "anywhere.py", "is_open=np.concatenate([is_open, np.ones(HORIZON, bool)])", "is_open=np.concatenate([is_open, np.zeros(HORIZON, bool)])"),
    ("jumps last a day", "anywhere.py", "steps.cumsum(axis=1)", "steps"),
    ("missing days dropped", "anywhere.py", "daily = daily.reindex(pd.date_range(daily.index[0], daily.index[-1]), fill_value=0.0)", "daily = daily.copy()"),
    ("the new store trains its own model", "experiment.py", "np.setdiff1d(established(panel), [store])", "established(panel)"),
    ("late openings used as teachers", "experiment.py", "panel.first_open < 10", "panel.first_open >= 0"),
    ("closed days scored", "experiment.py", "np.where(is_open, cost(demand, forecast[:, :, k], q), 0)", "cost(demand, forecast[:, :, k], q)"),
    ("shut weeks kept", "experiment.py", "if panel.is_open[store, max(0, o - 7) : o].any()", "if True"),
]  # fmt: skip


def is_caught(bug: tuple[str, str, str, str]) -> bool:
    name, file, right, wrong = bug
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "new_kitchen"
        shutil.copytree(
            ROOT / "src" / "new_kitchen", source, ignore=shutil.ignore_patterns("__pycache__")
        )
        code = (source / file).read_text()
        (source / file).write_text(code.replace(right, wrong))
        command = [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider"]
        environment = {**os.environ, "PYTHONPATH": folder, "OMP_NUM_THREADS": "1"}
        result = subprocess.run(
            [*command, "tests/whitebox"],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
    if result.returncode not in (0, 1):
        raise SystemExit(f"{name}: the tests did not run\n{result.stdout}{result.stderr}")
    return result.returncode == 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1, help="more is faster and hotter")
    parser.add_argument("--only", default="", help="plant only bugs whose name contains this")
    args = parser.parse_args()
    BUGS = [bug for bug in BUGS if args.only in bug[0]]
    for name, file, right, _ in BUGS:
        found = (ROOT / "src" / "new_kitchen" / file).read_text().count(right)
        if found != 1:
            raise SystemExit(f"{name}: the line to break appears {found} times")
    with ThreadPoolExecutor(args.workers) as pool:
        caught = list(pool.map(is_caught, BUGS))
    for (name, file, *_), found in zip(BUGS, caught, strict=True):
        print(f"{'caught' if found else 'MISSED':8}{file:16}{name}")
    print(f"{sum(caught)} of {len(BUGS)} planted bugs caught")
    sys.exit(not all(caught))
