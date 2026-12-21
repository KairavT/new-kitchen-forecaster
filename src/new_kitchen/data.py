"""Download the bakery dataset and load it as arrays indexed by store, product and day."""

import hashlib
import ssl
import urllib.request
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import certifi
import numpy as np
import pandas as pd

COMMIT = "fad8f7f319ad1afb96fe7962cd146cb423d178be"
URL = f"https://raw.githubusercontent.com/d3group/ddop/{COMMIT}/ddop/datasets/data/"
FILES = {
    "bakery_data.csv": "7561736117e885503cf285bcd0744e8814777a4ed03749f268862511ebb6a62b",
    "bakery_target.csv": "525f7b30912ce29eebb123c5708196514081640ffb496ab940c325bddced99ab",
    "yaz_data.csv": "fc857e32e4338817a7c184d157cd884f63866347d2efc02dd96c8cd2877d75d9",
    "yaz_target.csv": "961f9202379aacb941ccc480a9ca33d56682646518a70a78e6bdf361e306b657",
}
DATA_DIR = Path(__file__).resolve().parents[2] / "data"
STORE_COLUMNS = ["is_holiday", "is_holiday_next2days", "is_schoolholiday", "rain", "temperature"]
PRODUCT_COLUMNS = ["promotion_currentweek", "promotion_lastweek"]


def download(data_dir: Path = DATA_DIR) -> None:
    """Fetch the files (7 MB) from a fixed commit and check they are the ones we audited."""
    data_dir.mkdir(parents=True, exist_ok=True)
    context = ssl.create_default_context(cafile=certifi.where())
    for name, digest in FILES.items():
        path = data_dir / name
        if not path.exists():
            with urllib.request.urlopen(URL + name, context=context, timeout=60) as response:
                path.write_bytes(response.read())
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{path} is not the expected file, delete it and download again")


@dataclass
class Panel:
    """Daily sales and what is known about each day before it happens.

    demand and promo are (store, product, day), the rest are (store, day) or (day,).
    """

    stores: np.ndarray
    products: np.ndarray
    dates: pd.DatetimeIndex
    demand: np.ndarray
    is_open: np.ndarray
    promo: np.ndarray
    promo_last: np.ndarray
    holiday: np.ndarray
    holiday_soon: np.ndarray
    school_holiday: np.ndarray
    rain: np.ndarray
    temperature: np.ndarray

    @cached_property
    def weekday(self) -> np.ndarray:
        """0 is Monday. From the dates, because the file's own weekday column is a day behind."""
        return self.dates.day_of_week.to_numpy()

    @property
    def first_open(self) -> np.ndarray:
        """Index of the first day each store sold anything."""
        return self.is_open.argmax(axis=1)

    def day(self, date: str) -> int:
        return int(self.dates.get_loc(pd.Timestamp(date)))


def make_panel(frame: pd.DataFrame) -> Panel:
    frame = frame.sort_values(["store", "product", "date"])
    stores = np.sort(frame["store"].unique())
    products = np.sort(frame["product"].unique())
    dates = pd.DatetimeIndex(np.sort(frame["date"].unique()))
    shape = (len(stores), len(products), len(dates))
    if len(frame) != np.prod(shape) or frame.duplicated(["store", "product", "date"]).any():
        raise ValueError("expected exactly one row per store, product and day")

    def cube(column: str) -> np.ndarray:
        return frame[column].to_numpy(dtype=float).reshape(shape)

    demand = cube("demand")
    by_store = {}
    for column in STORE_COLUMNS:
        values = cube(column)
        if (values != values[:, :1]).any():
            raise ValueError(f"{column} differs between products of the same store and day")
        by_store[column] = values[:, 0]
    return Panel(
        stores=stores,
        products=products,
        dates=dates,
        demand=demand,
        # a day on which nothing at all was sold is a closed day, not a day of zero demand
        is_open=(demand > 0).any(axis=1),
        promo=cube(PRODUCT_COLUMNS[0]),
        promo_last=cube(PRODUCT_COLUMNS[1]),
        holiday=by_store["is_holiday"],
        holiday_soon=by_store["is_holiday_next2days"],
        school_holiday=by_store["is_schoolholiday"],
        rain=by_store["rain"],
        temperature=by_store["temperature"],
    )


def load_panel(data_dir: Path = DATA_DIR) -> Panel:
    frame = pd.read_csv(data_dir / "bakery_data.csv", parse_dates=["date"])
    frame["demand"] = pd.read_csv(data_dir / "bakery_target.csv")["demand"]
    return make_panel(frame)


def load_restaurant(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Portions of 7 main ingredients sold each day at YAZ, a restaurant in Stuttgart."""
    dates = pd.read_csv(data_dir / "yaz_data.csv", parse_dates=["date"])["date"]
    return pd.read_csv(data_dir / "yaz_target.csv").set_index(pd.DatetimeIndex(dates))
