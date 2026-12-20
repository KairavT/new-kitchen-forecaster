# New Kitchen Forecaster

How many days of sales does a new kitchen need before its forecasts are good, and how much of that wait can other kitchens' data remove?

Tested on 35 real bakery stores. With 7 days of its own sales and a model trained on the other stores, a new store forecasts the coming week as well as it would after 20 days on its own (95 percent interval 16 to 25). The advantage shrinks as the store builds its own history: 9 percent at 7 days, 2 percent at 3 months, nothing by 6 months.

![Forecast error against days of history for three methods](figures/history_length.png)

## How It Works

Each of the 33 stores that were open throughout takes a turn as the new one. The model trains on the other 32, then gets 0, 7, 14, 28, 56, 91, 182 or 364 days of the new store's sales and forecasts each of the next 7 days, for 3 products, every second week of the test year.

Stores differ in size far more than in shape. The largest sells 59 times as much as the smallest, but Saturdays are busy nearly everywhere. The model uses that in two steps:

1. The pattern. A ridge regression on the other stores learns how busy each day is relative to a normal day, from the weekday, month, holidays, promotions and weather. Multiplied by the new store's own level, it is already a forecast.
2. The adaptive model. Gradient boosting trains on about 9,600 pretend openings, made by cutting the other stores' histories short at random dates. It sees the pattern forecast, how the new store has differed from it so far, what a model of the store alone would say, and how many days of history there are. From that it learns how far to trust the store's own few days.

The rival is a ridge regression that sees only the new store's history, tuned on the same earlier period. Gradient boosting on the store's own history was worse at every length tested.

Forecasts are scored two ways. The error is the total miss as a share of sales. The cost prices the two kinds of miss differently, because running out usually loses more than throwing out: at 3 to 1, a missed sale costs 3 times as much as a wasted item, and the model prepares for the 75th percentile of demand instead of the middle. The ratios are assumptions, since the data has no prices.

## Results

Test year, May 2018 to April 2019. Models trained only on earlier days. Lower is better.

| Days of history | Same day last week | Own history only | With the other stores | Change | Stores where it is better |
|---|---|---|---|---|---|
| 7 | 31.4% | 29.0% | 26.4% | -9% | 31 of 33 |
| 14 | 31.4% | 27.3% | 25.2% | -7% | 31 of 33 |
| 28 | 31.4% | 25.7% | 24.2% | -6% | 31 of 33 |
| 56 | 31.4% | 24.7% | 23.8% | -4% | 29 of 33 |
| 91 | 31.4% | 24.2% | 23.6% | -2% | 30 of 33 |
| 182 | 31.4% | 23.3% | 23.5% | +1% | 17 of 33 |
| 364 | 31.4% | 23.8% | 23.6% | -1% | 20 of 33 |

The last two rows are ties: their 95 percent intervals include zero.

The gain is larger when running out costs more than waste. Days a store would need on its own to match the model:

| Days of history with the other stores | Error | Cost at 3 to 1 | Cost at 9 to 1 |
|---|---|---|---|
| 7 | 20 (16 to 25) | 28 (24 to 37) | 44 (26 to 94) |
| 14 | 38 (27 to 52) | 49 (38 to 69) | 83 (37 to 142) |

At 3 to 1, the model with 7 days of history cuts the cost by 17 percent (13 to 22) against the store's own history alone.

With no sales at all, no method works. The error is 129 percent of sales, because nothing in the data says how big the new store will be. One week of sales fixes most of that.

### How Many Other Stores It Takes

The same test with fewer stores to learn from, picked at random for each new store:

| Other stores | Error at 7 days | Error at 28 days |
|---|---|---|
| None, own history only | 29.0% | 25.7% |
| 2 | 31.3% | 30.1% |
| 4 | 27.9% | 26.2% |
| 8 | 27.0% | 25.0% |
| 16 | 26.6% | 24.5% |
| 32 | 26.4% | 24.2% |

Two stores are worse than none. Eight give most of the benefit. Fewer stores also means fewer pretend openings to train on, so part of the difference may be the amount of training data.

### Two Real Openings

Two stores in the data have no sales until partway through the test year, so they look like real openings. They were left out of everything above. Error by how much history the store had, forecasting once a week from the first day with sales:

| Store | Days of history | Same day last week | Own history only | With the other stores |
|---|---|---|---|---|
| 5 | 7 to 28 | 77.1% | 69.6% | 55.6% |
| 5 | 35 to 84 | 48.7% | 40.5% | 35.7% |
| 22 | 7 to 28 | 32.4% | 31.3% | 28.4% |
| 22 | 35 to 84 | 32.9% | 25.9% | 25.8% |

Both point the same way, but two stores prove little. Store 5 sold for one day, shut for ten, then opened for good, which is why its first weeks are so hard to forecast.

### Checks

- The model is given the actual weather, which nobody knows a week ahead. Trained without weather it scores the same, 26.3% at 7 days.
- Two other sets of random pretend openings also give 26.3%.
- Weighting stores by items sold instead of counting them equally, 7 days with the other stores matches 23 days without, instead of 20. By product it ranges from 12 to 32 days.

## Limitations

- The 33 main openings are pretend ones. An established store with its history hidden has no opening rush and no slow start. Only the two real openings have those.
- All stores belong to one bakery chain with 3 products. Kitchens with different menus or in different chains will have less to teach each other, and this does not measure how much less.
- The data records sales, so a day that sold out looks like a day of lower demand. The dataset calls it demand and does not say whether that was corrected.
- Holidays and promotions are treated as known in advance, and so is whether a store will be open.
- The test year was scored twice. The first run showed that the store-only rival was being handicapped at short histories by a correction estimated from too few days. The fix was chosen on the tuning period, and it helped the rival: the headline went from 22 days to 20.

## Data

The bakery dataset from [ddop](https://github.com/d3group/ddop): daily sales of 3 products in 35 stores, January 2016 to April 2019, with weather, holidays and promotions. Two things to know about it:

- Its weekday column is one day behind on every row. The dates are right, since the holiday flags fall on the real holidays and nothing sells on Christmas Day, so the weekday is computed from the date here.
- Closed days are recorded as zero sales. A day on which a store sold none of the 3 products is treated as closed and left out.

## Files

- `src/new_kitchen/data.py` downloads and loads the data
- `src/new_kitchen/own.py` forecasts from a store's own history
- `src/new_kitchen/chain.py` the pattern and the adaptive model
- `src/new_kitchen/experiment.py` runs every store as the new one
- `src/new_kitchen/metrics.py` cost, intervals and days saved
- `scripts/` one script per result, `results/` their output
- `tests/` include checks that no forecast can see the days it predicts, or more history than it was given

## Tech Stack

- Python, NumPy, pandas
- scikit-learn for the gradient boosting
- Matplotlib for the chart
- pytest

## How to Run

Needs Python 3.12 or newer.

```bash
python3 -m venv venv
source venv/bin/activate
pip install -e .
python scripts/download.py
python scripts/run_experiment.py --period test
python scripts/summarize.py
python scripts/real_openings.py
```

The experiment takes a few minutes on a laptop. `scripts/run_checks.py` runs the extra checks, and `pip install pytest` then `pytest` runs the tests.
