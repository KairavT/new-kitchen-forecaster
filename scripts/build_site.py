"""Write everything the website needs into web/: the fitted model, a sample and the results.

Also writes tests/site/expected.json, Python's own forecasts for a set of made-up kitchens, which
the browser version has to reproduce.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from new_kitchen.anywhere import FEWEST_DAYS, MOST_DAYS, fit_anywhere, forecast_next_week
from new_kitchen.chain import LEVEL_DAYS, WEEKS_BACK, ChainModel
from new_kitchen.data import load_panel, load_restaurant
from new_kitchen.experiment import relative_cost
from new_kitchen.own import HORIZON

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_ITEMS = ["chicken", "lamb", "steak", "shrimp"]
SAMPLE_DAYS = 28


def pack_trees(regressor) -> dict:
    """Every tree's nodes in a row. A leaf has feature -1 and its value in `cut`."""
    feature, cut, left, right, blank_left, start = [], [], [], [], [], []
    for (tree,) in regressor._predictors:
        start.append(len(feature))
        for node in tree.nodes:
            leaf = bool(node["is_leaf"])
            feature.append(-1 if leaf else int(node["feature_idx"]))
            cut.append(float(node["value"] if leaf else node["num_threshold"]))
            left.append(0 if leaf else int(node["left"]))
            right.append(0 if leaf else int(node["right"]))
            blank_left.append(0 if leaf else int(node["missing_go_to_left"]))
    return {
        "base": float(np.ravel(regressor._baseline_prediction)[0]),
        "start": start,
        "feature": feature,
        "cut": cut,
        "left": left,
        "right": right,
        "blankLeft": blank_left,
    }


def pack_model(model: ChainModel) -> dict:
    coef = model.pattern_coef[0]
    return {
        "quantiles": model.quantiles,
        "fewestDays": FEWEST_DAYS,
        "mostDays": MOST_DAYS,
        "levelDays": LEVEL_DAYS,
        "weeksBack": WEEKS_BACK,
        "horizon": HORIZON,
        # the last column of the pattern is the temperature, which is a constant -1 without weather
        "patternBase": float(1 - coef[-1]),
        "patternWeekday": coef[:7].tolist(),
        "patternMonth": coef[7:19].tolist(),
        "typicalLevel": float(model.typical_level[0]),
        "trees": [pack_trees(m) for m in model.models],
    }


def table_to_json(sales: pd.DataFrame) -> dict:
    return {
        "dates": [str(d.date()) for d in sales.index],
        "items": {name: sales[name].astype(float).tolist() for name in sales},
    }


def typical_sample(model: ChainModel, sales: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Four weeks to upload and the one after, from the latest week that went as the median did.

    Every week of the restaurant is forecast from the 28 days before it, and scored by how many
    of its amounts fell in the likely range.
    """
    inside = {}
    for end in range(len(sales) - HORIZON, SAMPLE_DAYS - 1, -HORIZON):
        plan = forecast_next_week(model, sales.iloc[end - SAMPLE_DAYS : end])
        sold = sales.iloc[end : end + HORIZON]
        inside[end] = sum(
            sold[item].between(plan.loc[item, 0.1], plan.loc[item, 0.9]).sum() for item in sales
        )
    middle = sorted(inside.values())[len(inside) // 2]
    end = next(end for end, count in inside.items() if count == middle)
    history = sales.iloc[end - SAMPLE_DAYS : end].rename_axis("date")
    return history, {
        "sold": table_to_json(sales.iloc[end : end + HORIZON]),
        "weeks": len(inside),
        "inside": round(float(sum(inside.values())) / (len(inside) * HORIZON * sales.shape[1]), 4),
    }


def made_up_kitchens() -> list[pd.DataFrame]:
    """Kitchens of every length and size, with shut days, new dishes, old dishes and jumps."""
    rng = np.random.default_rng(7)
    out = []
    for days in [7, 8, 13, 14, 20, 28, 29, 45, 56, 57, 90, 120, 200, 363, 364, 365, 500]:
        for size in (2, 40, 900):
            dates = pd.date_range("2025-01-01", periods=days) + pd.Timedelta(
                days=int(rng.integers(0, 700))
            )
            week = rng.uniform(0.5, 1.6, 7)
            level = np.exp(np.where(rng.random(days) < 0.02, rng.normal(0, 0.5, days), 0).cumsum())
            busy = size * week[dates.day_of_week] * level
            menu = {"main": rng.poisson(busy), "side": np.round(busy * rng.uniform(0, 1, days), 1)}
            if days > 20:
                menu["new dish"] = np.where(np.arange(days) >= days - 9, rng.poisson(busy), 0)
                menu["too new"] = np.where(np.arange(days) >= days - 4, 5, 0)
            if days > 100:
                menu["old dish"] = np.where(np.arange(days) < 30, 12, 0)
            frame = pd.DataFrame(menu, index=dates).astype(float)
            shut = rng.integers(0, 7)
            if size == 40:
                frame.loc[frame.index.day_of_week == shut] = 0
            out.append(frame)
    return out


def write(path: Path, content: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, separators=(",", ":"), allow_nan=False))
    print(f"{path.relative_to(ROOT)} {path.stat().st_size / 1000:.0f} kB")


if __name__ == "__main__":
    model = fit_anywhere(load_panel())
    # hundreds of tiny forecasts from here on, which go faster without splitting each one up
    threadpool_limits(1)
    write(ROOT / "web" / "model.json", pack_model(model))

    history, after = typical_sample(model, load_restaurant()[SAMPLE_ITEMS])
    history.to_csv(ROOT / "web" / "sample.csv")
    write(ROOT / "web" / "sample.json", after)

    summary = pd.read_csv(ROOT / "results" / "summary.csv")
    scores = relative_cost(pd.read_csv(ROOT / "results" / "test.csv"))
    last_week = scores[scores["method"] == "last week"].groupby(["quantile", "days"])["relative"]
    summary = summary.join(last_week.mean().rename("last_week"), on=["quantile", "days"])
    site = pd.read_csv(ROOT / "results" / "site_model.csv").set_index(["quantile", "days"])
    summary = summary.join(site["own_days_needed"].rename("site"), on=["quantile", "days"])
    write(ROOT / "web" / "results.json", json.loads(summary.to_json(orient="records")))

    cases = []
    for sales in made_up_kitchens():
        plan = forecast_next_week(model, sales)
        items = {
            item: [[None if np.isnan(v) else v for v in row] for row in plan.loc[item].to_numpy()]
            for item in sales
        }
        cases.append({"sales": table_to_json(sales), "plan": items})
    write(ROOT / "tests" / "site" / "expected.json", cases)
