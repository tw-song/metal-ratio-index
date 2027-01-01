# 1. Overview

## The idea
The project started from this idea:

> Gold is trading 86x of what silver is. Track the gold-to-silver ratio.
> If it falls more than 1 standard deviation below average → **buy**. More than 1 above → **sell**.

The app turns that idea into software. It:

1. **Downloads prices** for five metals (gold, silver, platinum, palladium, copper), from two kinds of market:
   futures and ETFs.
2. **Compares metals**: their curves on one chart, plus a scatter plot showing whether two metals move together.
3. **Builds a ratio** (e.g. Gold/Silver) and measures how unusual today's value is (the **z-score**).
4. **Gives a signal**: BUY, HOLD or SELL, using the 1σ rule from the notes.
5. **Predicts the standard deviation** of the move between any two dates **x** and **y**, and checks that
   prediction against history (a **backtest**).
6. Offers all of this as a **web API**, so other programs can use it too.

## How the pieces fit together

```
            Yahoo Finance            gold-api.com
           (years of history)        (live spot price)
                   │                        │
                   ▼                        ▼
           ┌──────────────── src/data_sources.py ────────────────┐
           │  daily history (15-min cache) + 1-minute bars (60 s)  │
           └──────────────────────────┬──────────────────────────┘
               src/live.py: background thread recording spot every 10 s
                                      ▼
                             src/ratios.py
                  (Gold ÷ Silver, curves rescaled to 100)
                         │                     │
                         ▼                     ▼
                  src/stats.py           src/forecast.py
              (average, σ, z-score,   (daily σ, √time rule, x→y
               BUY/HOLD/SELL)          prediction, backtest)
                         │                     │
                         └──────────┬──────────┘
                     ┌──────────────┴──────────────┐
                     ▼                             ▼
                 app.py                         api.py
           (dashboard for people)        (JSON for programs)
```

## Why it's split into files
Each file has **one job**. This is called *separation of concerns*, and it pays off three ways:

- **Finding bugs:** if a price is wrong, look in `data_sources.py`. If σ is wrong, look in `stats.py`.
- **Reusing code:** the dashboard and the API both call the same `src/` functions, so they always agree.
- **Testing:** the math can be checked without opening a browser (see [08-testing.md](08-testing.md)).

The `src/` files never import Streamlit or FastAPI. They're plain Python that "knows the math".
`app.py` and `api.py` are thin layers on top that show the results to people or to programs.

## Libraries used

| Library | Why we need it |
|---|---|
| `yfinance` | Downloads price history from Yahoo Finance |
| `requests` | Fetches the live spot price from gold-api.com |
| `pandas` | Tables of data (like Excel in code): dates in rows, metals in columns |
| `numpy` | Fast math on whole columns at once (logs, square roots) |
| `streamlit` | Turns a Python script into a web dashboard |
| `plotly` | Interactive charts (hover, zoom) |
| `fastapi` + `uvicorn` | Build and run the web API (the dashboard starts it in the background) |
| plotly.js (from the CDN) | Draws the live panel's charts in the browser and appends new points |
| `pytest` + `httpx` | Run the automatic tests |
| `beautifulsoup4` | Installed for a planned HTML scraper (not used yet; see [03-data-sources.md](03-data-sources.md)) |
