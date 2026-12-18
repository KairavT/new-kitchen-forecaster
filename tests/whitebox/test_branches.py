"""The branches ordinary use rarely reaches: missing files, odd inputs, options left at default."""

import hashlib
import io

import numpy as np
import pandas as pd
import pytest

from new_kitchen import data, experiment
from new_kitchen.chain import ChainModel, Windows
from new_kitchen.data import make_panel
from new_kitchen.experiment import established, run, run_store
from new_kitchen.own import boosted_trees, design, last_week, ridge


def test_download_fetches_a_missing_file_once(tmp_path, monkeypatch):
    calls = []

    def fake_open(url, **_):
        calls.append(url)
        return io.BytesIO(b"sales")

    monkeypatch.setattr(data.urllib.request, "urlopen", fake_open)
    monkeypatch.setattr(data, "FILES", {"a.csv": hashlib.sha256(b"sales").hexdigest()})
    data.download(tmp_path / "new")
    data.download(tmp_path / "new")
    assert (tmp_path / "new" / "a.csv").read_bytes() == b"sales"
    assert calls == [data.URL + "a.csv"]


def test_store_facts_must_agree_between_products(frame):
    frame.loc[frame["product"] == 109, "rain"] += 1
    with pytest.raises(ValueError, match="rain differs"):
        make_panel(frame)


def test_ridge_of_a_product_that_never_sold_is_zero(panel):
    days = np.arange(100, 128)
    known = design(panel, 0, 0, days)
    out = ridge(np.zeros(28), known, known[:7], np.ones(28, bool), [0.5, 0.9])
    assert out.shape == (7, 2) and not out.any()


def test_last_week_on_a_day_never_seen_open_uses_the_average():
    history, is_open = np.array([10.0, 20, 30, 40, 50, 60, 0]), np.array([True] * 6 + [False])
    out = last_week(history, is_open, [0.5])
    assert out[6, 0] == 35


def test_boosted_trees_follow_the_weekday(panel):
    days, ahead = np.arange(50, 414), np.arange(414, 421)
    known, known_next = design(panel, 4, 0, days), design(panel, 4, 0, ahead)
    history, is_open = panel.demand[4, 0, days], panel.is_open[4, days]
    out = boosted_trees(history, known, known_next, is_open, [0.5, 0.9])
    saturday = np.flatnonzero(panel.weekday[ahead] == 5)[0]
    assert out[:, 0].argmax() == saturday
    assert out[:, 1].mean() > out[:, 0].mean()


@pytest.fixture
def short_period(monkeypatch):
    monkeypatch.setitem(experiment.PERIODS, "tune", ("2017-02-01", "2017-04-01"))


def trained_on(monkeypatch, panel, **options) -> list[int]:
    seen = []
    real = ChainModel

    def spy(panel, train, cutoff, **kwargs):
        seen.extend(train)
        assert cutoff == panel.day("2017-02-01")
        return real(panel, train, cutoff, **kwargs)

    monkeypatch.setattr(experiment, "ChainModel", spy)
    options = {"quantiles": [0.5], "episodes": 5, "iterations": 3, **options}
    run_store(2, panel, "tune", {}, [7], **options)
    return sorted(int(s) for s in seen)


def test_the_new_store_never_trains_its_own_model(panel, short_period, monkeypatch):
    assert trained_on(monkeypatch, panel) == [0, 1, 3, 4]


def test_a_store_that_opens_later_is_not_a_teacher(frame, short_period, monkeypatch):
    late = (frame["store"] == 2) & (frame["date"] < "2016-09-01")
    frame.loc[late, "demand"] = 0
    panel = make_panel(frame)
    assert list(established(panel)) == [0, 2, 3, 4]
    assert trained_on(monkeypatch, panel) == [0, 3, 4]


def test_donors_limits_the_teachers_and_repeats(panel, short_period, monkeypatch):
    first = trained_on(monkeypatch, panel, donors=2)
    assert len(first) == 2 and 2 not in first
    monkeypatch.undo()
    monkeypatch.setitem(experiment.PERIODS, "tune", ("2017-02-01", "2017-04-01"))
    assert trained_on(monkeypatch, panel, donors=2) == first


def test_parallel_run_equals_one_store_at_a_time(panel):
    """On the real period names, because worker processes do not see a patched one."""
    dates = pd.date_range("2017-01-01", periods=500)
    panel.dates = dates
    panel.__dict__.pop("weekday", None)
    options = {"days": [7, 28], "quantiles": [0.5], "with_chain": False}
    together = run(panel, "tune", workers=2, **options)
    methods = experiment.OWN_METHODS
    alone = [run_store(s, panel, "tune", methods, **options) for s in range(5)]
    pd.testing.assert_frame_equal(together, pd.concat(alone, ignore_index=True))


def test_pattern_reads_the_right_month(frame):
    """Sales that double every July must be forecast to do so by the other stores' pattern."""
    july = frame["date"].dt.month == 7
    frame.loc[july, "demand"] *= 2
    panel = make_panel(frame)
    model = ChainModel(panel, [0, 1, 2, 3], cutoff=400)
    month = panel.dates.month.to_numpy()
    size = model.pattern[4, 0]
    assert size[month == 7].mean() > 1.7 * size[month == 8].mean()
    assert size[month == 7].mean() > 1.7 * size[month == 6].mean()


def test_training_weights_make_stores_of_every_size_count_the_same(panel):
    model = ChainModel(panel, [0, 1, 2, 3], cutoff=400, episodes=200)
    w = model.training_windows()
    keep = panel.is_open[w.store[:, None], w.origin[:, None] + np.arange(7)]
    store = np.broadcast_to(w.store[:, None], keep.shape)[keep]
    _, multiple, weight, days = model._training_rows()
    normal = [(weight * multiple)[store == s].mean() for s in range(4)]
    # weight times multiple is demand over the store's normal day, so it averages 1 everywhere
    np.testing.assert_allclose(normal, 1, atol=0.05)
    # and with no history a big store is far more than one typical store, so it weighs less
    first = weight[(days == 0) & (store == 3)].mean() / weight[(days == 0) & (store == 0)].mean()
    assert first < 0.2


def test_recent_level_follows_a_change(panel):
    """A store that halves its sales in the last 7 days shows it in the 7-day feature only."""
    panel.demand = panel.demand.copy()
    panel.demand[4, 0, 413:420] /= 2
    model = ChainModel(panel, [0, 1, 2, 3], cutoff=400)
    w = Windows(np.array([4]), np.array([0]), np.array([420]), np.array([364]))
    features = model.features(w)[0, 0]
    busy_7, busy_28, busy_364 = features[3:6]
    assert busy_7 == pytest.approx(0.53, abs=0.06)
    assert busy_7 < busy_28 < busy_364
    assert busy_364 == pytest.approx(1.05, abs=0.06)
