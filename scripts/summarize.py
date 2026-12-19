"""Turn results/test.csv into the table and chart in the README."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from new_kitchen.experiment import QUANTILES, relative_cost
from new_kitchen.metrics import bootstrap_mean, days_to_reach

ROOT = Path(__file__).resolve().parents[1]
DAYS = [7, 14, 28, 56, 91, 182, 364]
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
SERIES = {
    "last week": ("Same day last week", "#00b894"),
    "own ridge": ("Store's own history only", "#f47230"),
    "adaptive": ("Own history plus 32 other stores", "#257de0"),
}


def summary(relative: pd.DataFrame, repeats: int = 2000) -> pd.DataFrame:
    rows = []
    for q in QUANTILES:
        part = relative[(relative["quantile"] == q) & (relative["days"] > 0)]
        by_store = part.pivot(index="store", columns=["method", "days"], values="relative")
        own, adaptive = by_store["own ridge"][DAYS], by_store["adaptive"][DAYS]
        picks = np.random.default_rng(0).integers(0, len(own), (repeats, len(own)))
        for n in DAYS:
            difference = adaptive[n] - own[n]
            low, high = bootstrap_mean(difference)
            reach = [
                days_to_reach(DAYS, own.to_numpy()[i].mean(0), adaptive[n].to_numpy()[i].mean())
                for i in picks
            ]
            # no interpolation between resamples, because some never get there (infinity)
            reach_low, reach_high = np.percentile(reach, [2.5, 97.5], method="nearest")
            rows.append(
                {
                    "quantile": q,
                    "days": n,
                    "own": own[n].mean(),
                    "adaptive": adaptive[n].mean(),
                    "change": difference.mean() / own[n].mean(),
                    "change_low": low / own[n].mean(),
                    "change_high": high / own[n].mean(),
                    "stores_better": int((difference < 0).sum()),
                    "own_days_needed": days_to_reach(DAYS, own.mean(), adaptive[n].mean()),
                    "own_days_low": reach_low,
                    "own_days_high": reach_high,
                }
            )
    return pd.DataFrame(rows)


def other_averages(table: pd.DataFrame) -> pd.Series:
    """Store-only days that match 7 days with the chain, under other ways of averaging."""
    table = table[(table["quantile"] == 0.5) & (table["days"] > 0)]

    def reach(part: pd.DataFrame, average) -> float:
        def curve(method: str) -> list[float]:
            rows = part[part["method"] == method]
            return [average(rows[rows["days"] == n]) for n in DAYS]

        return days_to_reach(DAYS, curve("own ridge"), curve("adaptive")[0])

    def equal(rows: pd.DataFrame) -> float:
        return (rows["cost"] / rows["demand"]).mean()

    out = {
        "stores count equally": reach(table, equal),
        "weighted by items sold": reach(table, lambda r: r["cost"].sum() / r["demand"].sum()),
    }
    for product, part in table.groupby("product"):
        out[f"product {product} only"] = reach(part, equal)
    return pd.Series(out)


def plot(relative: pd.DataFrame, table: pd.DataFrame, path: Path) -> None:
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Helvetica Neue", "Arial", "DejaVu Sans"],
            "font.size": 11,
            "text.color": INK,
        }
    )
    figure, axes = plt.subplots(figsize=(8.4, 5))
    part = relative[(relative["quantile"] == 0.5) & (relative["days"] > 0)]
    means = part.groupby(["method", "days"])["relative"].mean() * 100
    for method, (label, color) in SERIES.items():
        axes.plot(
            DAYS, means[method], color=color, lw=2, marker="o", ms=8, mec="white", mew=1.5,
            label=label, clip_on=False, zorder=3,
        )  # fmt: skip
    first = table[(table["quantile"] == 0.5) & (table["days"] == 7)].iloc[0]
    score, reach = first["adaptive"] * 100, first["own_days_needed"]
    axes.plot([7, reach], [score, score], color=INK, lw=1.2, ls=(0, (3, 3)), zorder=2)
    axes.plot([reach], [score], marker="|", ms=12, color=INK, zorder=4)
    axes.text(
        reach * 1.06, score + 0.25,
        f"7 days with the other stores is\nas good as {reach:.0f} days without them",
        fontsize=10.5, va="bottom",
    )  # fmt: skip
    axes.set_xscale("log")
    axes.set_xticks(DAYS, [str(n) for n in DAYS])
    axes.minorticks_off()
    axes.set_ylim(20, 33)
    axes.set_yticks(range(20, 34, 5), [f"{v}%" for v in range(20, 34, 5)])
    axes.set_xlabel("Days of sales history the new store has", color=MUTED)
    axes.tick_params(colors=MUTED, length=0)
    axes.grid(axis="y", color=GRID, lw=0.8)
    axes.set_axisbelow(True)
    axes.spines[:].set_visible(False)
    figure.suptitle(
        "Other stores' data matters most in the first month", x=0.02, ha="left", fontsize=14,
        fontweight="semibold",
    )  # fmt: skip
    axes.set_title(
        "Forecast error for the coming week, as a share of sales. 33 stores, May 2018 to April 2019.",
        loc="left", x=-0.05, fontsize=10.5, color=MUTED, pad=32,
    )  # fmt: skip
    axes.legend(
        loc="lower left", bbox_to_anchor=(-0.065, 1.0), ncols=3, frameon=False, fontsize=10.5,
        handlelength=1.4, columnspacing=1.6,
    )  # fmt: skip
    figure.tight_layout()
    figure.savefig(path, dpi=160, facecolor="white")


if __name__ == "__main__":
    scores = pd.read_csv(ROOT / "results" / "test.csv")
    relative = relative_cost(scores)
    table = summary(relative)
    table.round(4).to_csv(ROOT / "results" / "summary.csv", index=False)
    print(table.round(3).to_string(index=False))
    print("\nstore-only days that match 7 days with the chain")
    print(other_averages(scores).round(0).to_string())
    plot(relative, table, ROOT / "figures" / "history_length.png")
