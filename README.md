# Metal Ratio Index

A dashboard and API that track metal prices and ratios (starting with the **gold-to-silver ratio**),
flag BUY / HOLD / SELL when a ratio is more than 1σ from its average, and **predict the standard
deviation (σ) of moves between two dates**.

> Educational project. This is not financial advice.

**Want the whole app on one page?** Read [docs/10-app-map.md](docs/10-app-map.md): folder hierarchy, the page
from top to bottom, every function, every formula, refresh timings and a changelog. Full explanations: [docs/](docs/README.md).

## Run it
```bash
cd metal-ratio-index
source .venv/bin/activate          # use the project's own Python
streamlit run app.py               # dashboard → opens http://localhost:8501
uvicorn api:app --reload           # API (in a 2nd terminal) → http://127.0.0.1:8000/docs
pytest                             # check the math
```

## Files
| File | Job |
|---|---|
| `app.py` | The dashboard: one page, a sticky controls header, windows for each graph |
| `api.py` | The web API: `/series`, `/signal`, `/forecast`, `/backtest` |
| `src/data_sources.py` | Downloads prices (Yahoo Finance history + gold-api.com live spot, Swissquote backup/cross-check), caches them in `data/` |
| `src/ratios.py` | Ratios (Gold ÷ Silver) and "start at 100" curves |
| `src/stats.py` | Average, σ, z-score, BUY/SELL rule |
| `src/forecast.py` | Predicts σ from date x to y, calm/stormy paths, and backtests both |
| `src/source_compare.py` | Compares every price source per metal at the same moment: gap %, spread %, ETF tracking gap, gaps over time |
| `src/lookback.py` | Then vs now: each metal's price 24 h, 30 d, 6 mo, 1 y, 5 y, 20 y ago and the % change |
| `src/explain.py` | The "hover to learn" text for every graph and number |
| `src/references.py` | The Sources list: every data source, with links |
| `src/live.py` | Records live spot prices; builds the all-metals board |
| `src/live_panel.py` | The self-updating board and live window (HTML + JavaScript) |
| `src/live_feed.py` | Sends new prices to the board and live window through the page itself |
| `src/visitor_theme.py` | A separate light/dark choice for every visitor |
| `.streamlit/config.toml` | The page's colours and font (Draftor style) |
| `tests/test_core.py` | Checks the math with made-up prices |

## Glossary
| Term | Meaning |
|---|---|
| **Ratio** | One price ÷ another. GSR 86 = one ounce of gold buys 86 ounces of silver. |
| **σ (standard deviation)** | How spread out values are. ~68% within ±1σ of the average, ~95% within ±2σ. |
| **z-score** | (today − average) ÷ σ: how many σ away from normal today is. |
| **Log return** | ln(today ÷ yesterday), roughly the daily % change. |
| **EWMA** | Exponentially Weighted Moving Average: recent days count more. |
| **√time rule** | Risk over h days ≈ daily risk × √h. |
| **Backtest** | Replaying a method on past data to see how often it was right. |
| **Futures / ETF** | Futures track the metal itself; ETFs (GLD, SLV…) are fund shares that hold it. |
| **API** | A way for other programs to request data over the web, answered as JSON. |
| **Cache** | A saved copy of data so we don't download it again (here: 15 minutes). |
| **Virtual environment (.venv)** | A private folder of libraries for this project. |
