# Metal Ratio Index: Documentation

This folder explains the whole application: what it does, how each part works, and why it was built that way.
It's written for someone learning to program, so every idea is explained before the code that uses it.

## Read in this order

| # | File | What you'll learn |
|---|---|---|
| 1 | [01-overview.md](01-overview.md) | What the app does, and how the pieces fit together |
| 2 | [02-setup.md](02-setup.md) | Installing and running it; the terminal commands explained |
| 3 | [03-data-sources.md](03-data-sources.md) | Where prices come from, and how caching works |
| 4 | [04-ratios-and-statistics.md](04-ratios-and-statistics.md) | Ratios, average, standard deviation, z-score, the BUY/SELL rule |
| 5 | [05-forecasting.md](05-forecasting.md) | Predicting σ from date x to date y, and the backtest |
| 6 | [06-dashboard.md](06-dashboard.md) | The Streamlit UI: controls, tabs, charts |
| 7 | [07-api.md](07-api.md) | The web API: every endpoint, with examples |
| 8 | [08-testing.md](08-testing.md) | How the tests prove the math is right |
| 9 | [09-glossary.md](09-glossary.md) | Every term in one place |
| 10 | [10-app-map.md](10-app-map.md) | **The whole app on one page:** folders, page layout, every function, every formula, timings, changelog |
| 11 | [11-formulas.md](11-formulas.md) | **Every formula explained:** what it's for, how it works, a worked example |

## The project at a glance

```
metal-ratio-index/
├── app.py               # the dashboard (what you see in the browser)
├── api.py               # the web API (what other programs talk to)
├── src/
│   ├── data_sources.py  # downloads prices and caches them
│   ├── ratios.py        # ratios and "start at 100" curves
│   ├── stats.py         # average, σ, z-score, BUY/SELL signal
│   ├── forecast.py      # σ forecast from x to y, plus the backtest
│   ├── source_compare.py # every price source per metal: gaps, spread, tracking
│   ├── lookback.py      # then vs now: price 24 h ... 20 years ago and the % change
│   ├── explain.py       # hover-to-learn explanations
│   ├── references.py    # the Sources box (links)
│   ├── live.py          # background thread that records spot prices every 10 s
│   ├── live_feed.py     # sends new prices to the live panel through the page
│   ├── visitor_theme.py # a separate light/dark choice for every visitor
│   └── live_panel.py    # the live panel (HTML + JavaScript) that streams new prices
├── tests/test_core.py   # automatic checks of the math
├── data/                # cached price files (created automatically)
├── docs/                # you are here
├── requirements.txt     # the list of libraries to install
└── README.md            # quick start
```

> Educational project. This is not financial advice.
