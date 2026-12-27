import numpy as np
import pytest

from new_kitchen.data import DATA_DIR, download, load_panel, load_restaurant, make_panel


def test_values_land_in_the_right_cell_whatever_the_row_order(frame):
    panel = make_panel(frame.sample(frac=1, random_state=1))
    row = frame[(frame.store == 3) & (frame["product"] == 109)].iloc[40]
    assert panel.demand[2, 1, 40] == row.demand
    assert panel.rain[2, 40] == row.rain


def test_weekday_comes_from_the_date(panel):
    assert panel.dates[0].day_name() == "Saturday"
    assert panel.weekday[0] == 5


def test_a_day_with_no_sales_is_closed(panel):
    assert not panel.is_open[:, panel.day("2016-12-25")].any()
    assert panel.is_open.sum() == panel.is_open.size - 5


def test_missing_rows_are_refused(frame):
    with pytest.raises(ValueError, match="one row per"):
        make_panel(frame.iloc[1:])


def test_changed_file_is_refused(tmp_path):
    (tmp_path / "bakery_data.csv").write_text("not the data")
    with pytest.raises(ValueError, match="not the expected file"):
        download(tmp_path)


@pytest.mark.skipif(not (DATA_DIR / "bakery_data.csv").exists(), reason="data not downloaded")
def test_real_data_is_what_the_readme_says():
    panel = load_panel()
    assert panel.demand.shape == (35, 3, 1215)
    late = panel.first_open > 10
    assert list(panel.stores[late]) == [5, 22]
    opened = [str(d.date()) for d in panel.dates[panel.first_open[late]]]
    assert opened == ["2018-05-03", "2018-06-07"]
    # the dates are right: the holiday flag falls on Christmas and nothing is sold
    christmas = panel.day("2018-12-25")
    assert panel.holiday[:, christmas].all() and np.all(panel.demand[:, :, christmas] == 0)


@pytest.mark.skipif(not (DATA_DIR / "yaz_target.csv").exists(), reason="data not downloaded")
def test_restaurant_days_follow_each_other():
    restaurant = load_restaurant()
    assert restaurant.shape == (765, 7)
    assert (np.diff(restaurant.index) == np.timedelta64(1, "D")).all()
