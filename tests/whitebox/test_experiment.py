import numpy as np
import pytest

from new_kitchen import experiment
from new_kitchen.experiment import (
    OWN_METHODS,
    make_windows,
    own_forecasts,
    period,
    relative_cost,
    run_store,
    score,
)


@pytest.fixture(autouse=True)
def short_period(monkeypatch):
    monkeypatch.setitem(experiment.PERIODS, "tune", ("2017-02-01", "2017-04-01"))


def test_period_keeps_training_before_every_forecast(panel):
    cutoff, origins = period(panel, "tune")
    assert str(panel.dates[cutoff].date()) == "2017-02-01"
    assert origins[0] == cutoff and (np.diff(origins) == 14).all()
    assert panel.dates[origins[-1] + 6] < np.datetime64("2017-04-01")


def test_the_real_test_year_starts_where_tuning_stops():
    assert experiment.PERIODS["test"] == ("2018-05-01", "2019-05-01")


def test_a_shut_week_is_left_out_for_every_length_of_history(panel):
    panel.is_open[2, 393:400] = False
    w = make_windows(panel, 2, np.array([400, 414]), [0, 7, 28])
    assert set(w.origin) == {414} and set(w.days) == {0, 7, 28}


def test_score_ignores_closed_days_and_adds_up(panel):
    w = make_windows(panel, 1, np.array([420]), [7])
    panel.is_open[1, 421] = False
    ahead = np.arange(420, 427)
    zero = {"nothing": np.zeros((len(w), 7, 1))}
    table = score(panel, w, zero, [0.5]).set_index("product")
    expected = panel.demand[1, 0, ahead].sum() - panel.demand[1, 0, 421]
    assert table.loc[101, "cost"] == pytest.approx(expected)
    assert table.loc[101, "open_days"] == 6
    assert relative_cost(table.reset_index())["relative"].tolist() == [1.0]


def test_run_store_scores_every_method_on_the_same_days(panel):
    table = run_store(
        4, panel, "tune", OWN_METHODS, [0, 7, 28], quantiles=[0.5], episodes=20, iterations=20
    )
    seen = table[table["days"] > 0].groupby(["method", "days"])[["demand", "open_days"]].sum()
    assert set(table["method"]) == {*OWN_METHODS, "pattern", "adaptive"}
    assert seen["demand"].nunique() == 1 or np.ptp(seen["demand"]) < 1e-6
    assert seen["open_days"].nunique() == 1
    result = relative_cost(table).set_index(["method", "days"])["relative"]
    assert result["adaptive", 28] < 0.2 < result["adaptive", 0]
    assert np.isnan(result["own ridge", 0])


def test_own_forecasts_are_empty_without_history(panel):
    w = make_windows(panel, 1, np.array([420]), [0, 7])
    out = own_forecasts(panel, w, OWN_METHODS)
    for forecast in out.values():
        assert np.isnan(forecast[w.days == 0]).all() and np.isfinite(forecast[w.days == 7]).all()
