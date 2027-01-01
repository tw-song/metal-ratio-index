# 10. App map: the whole application on one page

This is the "map" of the app. One file covers the folders, the page from top to bottom, what runs in the
background, every function, every formula, and what was added when. The other docs (01–09) explain each
part slowly; come here when you want to find something fast or see how it all fits together.

Last updated: 23 Dec 2026.

---

## 1. The app in one paragraph

**Metal Ratio Index** is a web dashboard for gold, silver, platinum, palladium and copper. It downloads
prices (metal futures or their ETFs), shows them on graphs, divides one metal by another to get a
**ratio** (e.g. Gold/Silver), and applies one rule from the original notes: **BUY when a value is more
than 1σ below its average, SELL when it's more than 1σ above** (σ, sigma, the standard deviation = how
far a value usually strays from its average). It also **forecasts σ between two dates x and y**: how far
the price could move by then. Everything refreshes by itself: live prices every 5 s and graphs every 30 s.

---

## 2. Folder hierarchy

```
metal-ratio-index/
├── app.py                 # the dashboard: page layout, controls, graphs, pop-up windows (Streamlit)
├── api.py                 # the web API (FastAPI): forecasts, signals, live prices as JSON
├── requirements.txt       # libraries to install (pip install -r requirements.txt)
├── README.md              # quick start
├── .streamlit/
│   └── config.toml        # Streamlit settings: the dark Draftor-style theme; Deploy button hidden
├── src/                   # the "engine": no page layout in here, just data and maths
│   ├── __init__.py        # marks src/ as a package, so `from src import ...` works
│   ├── data_sources.py    # downloads prices (Yahoo Finance, gold-api.com, Swissquote) and caches them
│   ├── ratios.py          # metal ÷ metal, and "start at 100" curves
│   ├── stats.py           # average, σ, z-score, BUY/HOLD/SELL
│   ├── forecast.py        # σ forecast x → y, calm/stormy paths, backtest
│   ├── source_compare.py  # every price source per metal: gap %, spread %, ETF tracking gap
│   ├── lookback.py        # "then vs now": price 24 h / 30 d / 6 mo / 1 y / 5 y / 20 y ago
│   ├── live.py            # background recorder (spot price every 10 s) + the board's numbers
│   ├── live_panel.py      # HTML + JavaScript for the board and the live window (they update themselves)
│   ├── live_feed.py       # sends new prices to the board and live window through the page itself
│   ├── visitor_theme.py   # a separate light/dark choice for every visitor
│   ├── explain.py         # every "hover to learn" explanation (six parts, σ always defined)
│   └── references.py      # the Sources box: every data source with clickable links
├── assets/icons/          # small flat SVG pictures
│   ├── gold.svg, silver.svg, platinum.svg, palladium.svg, copper.svg   # one ingot per metal
│   ├── board.svg, compare.svg, ratio.svg, forecast.svg, live.svg,
│   │   info.svg, controls.svg, history.svg                              # one per window title
│   ├── logo.svg / logo.png                                              # top-left logo
│   ├── favicon.svg / favicon.png                                        # browser-tab icon (3 ores)
│   ├── about.svg                                                        # About Me icon (from Draftor)
│   └── sun.svg, moon.svg                                                # light/dark button
├── data/                  # created automatically; safe to delete (it re-downloads)
│   ├── futures_prices.csv # daily closes, futures (cache, 15 min)
│   ├── etf_prices.csv     # daily closes, ETFs (cache, 15 min)
│   ├── live_ticks.csv     # spot readings recorded every 10 s (last 7 days)
│   └── check_ticks.csv    # Swissquote cross-check readings every 30 s (last 7 days)
├── tests/
│   └── test_core.py       # 21 automatic checks (run: .venv/bin/pytest)
├── docs/                  # these explanations (01–11)
└── .venv/                 # the project's private Python + libraries (not part of the code)
```

**Why `src/` is separate from `app.py`:** the maths in `src/` doesn't know a web page exists. That's why
the tests can check it without opening a browser, and why `api.py` can reuse exactly the same functions.

---

## 3. What runs when you start the app

Command: `.venv/bin/streamlit run app.py` → open http://localhost:8501

```
Your computer
│
├── Streamlit server (port 8501): runs app.py top to bottom for each browser tab
│   │
│   ├── thread 1: FastAPI web API (port 8000)       started once by start_api() in app.py
│   │                └── for OTHER programs on this computer: /live/board, /live/spot, /live/sources, /live/compare, /live/bars, /forecast, ...
│   │
│   └── thread 2: Recorder (src/live.py)            asks gold-api.com for spot prices every 10 s (Swissquote as backup; Swissquote cross-check every 30 s)
│                    └── appends to data/live_ticks.csv
│
└── Browser tab
    ├── the Streamlit page (Python decides what's on it)
    ├── hidden boxes       ← price_feed() refills one every 5 s, history_feed() the other every 60 s
    ├── board iframe       → JavaScript reads the boxes
    └── live-window iframe → JavaScript reads the price box
```

**Why the board and live window are iframes with JavaScript:** a normal Streamlit element only changes
when Python re-runs. The JavaScript inside an iframe can pick up new prices and add them to the graph
(Plotly `extendTraces`) without re-drawing anything else, so the page never flickers or jumps.

---

## 4. The page, top to bottom

| # | Section (CSS key) | Drawn by | Updates | What it shows |
|---|---|---|---|---|
| 1 | Top bar (`topbar`) | `app.py` (top-bar block) | on click | Sticky bar at the very top (Streamlit's own bar with Deploy is hidden): **METAL RATIO INDEX** on the left, **About Me** link and sun/moon **theme button** on the right, edges aligned with the page. The switch is one cross-fade (View Transitions script at the bottom of `app.py`) |
| 2 | Title | `app.py` | — | Page title and a one-line explanation (σ defined) |
| 3 | Controls (`controls`) | `app.py` | on change | Sticky header: price source, metals, date span, ratio, average window, BUY/SELL threshold, custom dates |
| 4 | Board (`win_board`) | `live_panel.build_board_html` + `live.board_snapshot` | every 5 s (JS) | One card per metal: price, 24 h change, ETF 1-hour arrow, BUY/HOLD/SELL. **Hover** → the card glows and a strip slides open with that metal's price now + 24 h … 20 y ago (nothing shows when no card is hovered). **Click** → card highlighted + animated drop-down menu with the six then-vs-now cards and the signal breakdown. **Click one of those six** → a window over the whole page listing every hour / day / month / year from then to now (chart, table, Download) |
| 5 | Sources (`win_sources`) | `references.build_html` | — | Every data source with links; rows in use are highlighted |
| 6 | Live prices (`win_live`) | `live_panel.build_html` + `live_seed()` | 5 s spot / 30 s bars (JS) | Streaming lines of the picked metals + the live ratio |
| 7 | Compare metals (`win_compare`) | `dashboard()` | every 30 s (fragment) | Price graphs, % curves (start at 100), scatter of daily moves |
| 8 | Ratio and signal (`win_ratio`) | `dashboard()` | every 30 s | Ratio with average ± threshold·σ bands, BUY/SELL marks, z-score graph |
| 9 | Forecast σ (`win_forecast`) | `dashboard()` + `backtest_section()` | every 30 s | σ x → y, cone (±1σ/±2σ), calm/stormy paths, accuracy check, backtest |
| 9b | Compare sources (`win_srccompare`) | `sources_window()` | every 30 s | Summary per metal (gaps, spread, agree), one metal in detail, gap-over-time chart |
| 10 | Pop-up window | `show_window()` → `window_body()` | while open | Hour-by-hour view of a clicked day, or any "Open … table" |

**Fragments:** `st.fragment(run_every=30)` re-runs *only that function* every 30 s, so the graphs
recalculate without reloading the page or touching the controls.

**Pop-up windows:** clicking a day on a graph (`day_clicked`) or an "Open … table" button (`data_table`)
stores what to show in `st.session_state.window`; `show_window()` then opens an `st.dialog`, styled
like the biography site's Resume window (red dot = close, green dot, Download on the right).

---

## 5. How the data flows

```
Yahoo Finance (yfinance) ──► data_sources.get_history(source) ──► data/<source>_prices.csv (15-min cache)
                         └─► data_sources.get_intraday(source)   (1-minute bars, last 5 days, 60 s cache)
                         └─► data_sources.get_hourly(source, day) (hourly bars for a clicked day)
gold-api.com ───────────► data_sources.get_live_spot(metals) ──► live.Recorder ──► data/live_ticks.csv

daily + intraday ──► data_sources.merge_latest   (today's row = newest minute price)
                 ├─► ratios.get_series("Gold/Silver")  ──► stats.rolling_stats ──► stats.signal
                 │                                     └─► forecast.forecast_sigma ──► cone / scenarios / paths / backtest
                 ├─► ratios.index_to_100 (curves)
                 ├─► source_compare.compare_metal (every source at the same moment) ──► Compare sources window
                 └─► lookback.lookbacks (then vs now) ──► live._board_stats ──► board hover strip + drop-down
                                     ▼
                              app.py draws it (Plotly / HTML)
```

**One price source drives everything.** "Metal price (spot & futures)" uses futures (GC=F, SI=F, PL=F,
PA=F, HG=F) and the live gold-api.com spot price. "ETF share price" uses only ETFs (GLD, SLV, PPLT, PALL,
CPER), on every graph and on the board (including its then-vs-now menu).

---

## 6. Every function, by file

### `src/data_sources.py`: getting prices
| Name | What it does |
|---|---|
| `METALS`, `SOURCES`, `LIVE_SYMBOLS` | The five metals; for each source its ticker per metal and units; gold-api.com codes |
| `DataUnavailable` | Error raised when prices can't be fetched (the page shows a warning instead of crashing) |
| `get_history(source)` | Daily closes for every metal; uses the 15-min CSV cache, falls back to an old cache if offline |
| `_download`, `_clean`, `_read_cache` | Helpers: call yfinance, keep the Close column, rename tickers → metal names |
| `_first_answer(...)` | Asks Yahoo in different ways until one request gets an answer |
| `get_intraday(source, days=5)` | 1-minute bars, New York time |
| `get_hourly(source, day)` | One price per hour for one day (Yahoo keeps ~2 years) |
| `merge_latest(daily, intraday)` | Puts the newest minute price into today's daily row |
| `get_prices_with_latest(source)` | `get_history` + `merge_latest`, safe if minute data fails |
| `get_live_spot(metals)` | Current spot prices from gold-api.com; Swissquote for any metal gold-api.com doesn't answer |
| `swissquote_price(metal)`, `get_swissquote_spot(metals)` | Swissquote's live price: mid = (bid + ask) ÷ 2 of the tightest tier; no copper |

### `src/ratios.py`: building the series
| Name | What it does |
|---|---|
| `compute_ratio(prices, num, den)` | num ÷ den on days both have a price |
| `get_series(prices, "Gold/Silver")` | Text → a metal's prices or a ratio |
| `index_to_100(prices)` | Rescale each column to start at 100 (for the curves graph) |

### `src/stats.py`: the BUY/SELL rule
| Name | What it does |
|---|---|
| `population_std(values)` | σ by hand, step by step (the tests compare pandas against it) |
| `rolling_stats(series, window)` | For every day: average, σ, z-score of the last `window` days |
| `signal(z, threshold)` | BUY / HOLD / SELL / NOT ENOUGH DATA |

### `src/forecast.py`: predicting σ
| Name | What it does |
|---|---|
| `log_returns(series)` | ln(today ÷ yesterday) |
| `daily_sigma_series(returns, model, lookback, lam)` | Daily σ on every day ("historical" or "ewma"), no peeking ahead |
| `trading_days_between(x, y)` | Weekdays from x to y |
| `Forecast` (class) | Holds one forecast's numbers (daily σ, horizon σ, ranges, ...) |
| `forecast_sigma(series, x, y, ...)` | The main forecast: σ from x to y and the ±1σ/±2σ price ranges |
| `cone(fc)` | The widening ±1σ/±2σ bands for the chart |
| `volatility_scenarios(series, fc)` | Ranges if markets are calm (10th-percentile σ) or stormy (90th) |
| `scenario_lines(fc, daily_sigma)` | The ±1σ lines for one scenario |
| `fit_regimes(series, ...)` | Learns drift and "pull back to average" separately for calm and stormy days |
| `likely_paths(series, fc, ...)` | Calm path, stormy path, and their blend for today's σ |
| `path_accuracy(series, horizon, ...)` | Honest test: did the paths beat the flat line in the past? |
| `backtest(series, horizon, ...)` | Replays the forecast on past days: how often reality fell inside ±1σ / ±2σ |

### `src/source_compare.py`: how far apart are the sources?
| Name | What it does |
|---|---|
| `SOURCES`, `SAME_MOMENT`, `AGREE_PCT` | The four sources (gold-api.com, Swissquote, futures, ETF); 3 min counts as "the same moment"; ±0.5% = agree |
| `gather(metal, recorder, futures_bars, etf_bars)` | One metal's price series from every source |
| `series_from_ticks(ticks, metal)`, `series_from_bars(bars, metal)` | Recorded readings or 1-minute bars → one time-sorted price series |
| `value_near(s, t)`, `change_24h(s, t)` | The reading nearest a time; % change over the 24 h before it |
| `compare_metal(metal, series, now)` | Per source: price, time, gap = (source − gold-api at the same moment) ÷ gold-api × 100, 24h change, tracking gap (ETF 24h % − yardstick 24h %); plus spread % = max gap − min gap |
| `gap_history(series)` | Swissquote and futures gap % over time, 5-minute averages |

### `src/lookback.py`: then vs now
| Name | What it does |
|---|---|
| `PERIODS` | The six look-backs: 24 hours, 30 days, 6 months, 1 year, 5 years, 20 years |
| `change_pct(now, then)` | (now − then) ÷ then × 100 |
| `latest(daily, intraday)` | Newest price and its time (minute bar if newer than the daily close) |
| `price_at(daily, intraday, when)` | The price at or just before a moment; `None` if before the data starts |
| `STEPS`, `breakdown(daily, intraday, label)` | For one card: every step from then to now (24 h → hours, 30 d → days, 6 mo/1 y → months, 5 y/20 y → years), with % vs previous row and % to now |
| `_period_key`, `_last_of_each` | Helpers: which hour/day/month/year a time is in; keep each period's last price |
| `lookbacks(daily, intraday)` | For every metal: price now + one row per period (price, date, % change, `minute` = read from 1-minute bars) |

### `src/live.py`: background recording and the board
| Name | What it does |
|---|---|
| `Recorder`, `get_recorder()` | Background thread: spot prices every 10 s → `live_ticks.csv`, keeps 7 days; Swissquote every 30 s → `check_ticks.csv` (`check_ticks()`) |
| `source_series(metal)`, `compare_sources(metals)` | Feed `src/source_compare.py` from the recorder and the minute-bar caches |
| `now_et()` | Current New York time |
| `_board_stats(window, source)` | Rolling average and σ per metal, plus its then-vs-now rows (recomputed at most once a minute) |
| `_futures_bars()`, `_minute_bars(source)`, `_lookback_json(info)` | 1-minute bars for "24 hours ago"; then-vs-now turned into JSON-friendly text |
| `_etf_bars()`, `etf_hour_change(bars, now)`, `_etf_hour_stats()` | ETF 1-minute bars and each ETF's % change over the last hour |
| `_latest_spot`, `_latest_etf` | Newest price per metal + 24 h change, for each source |
| `cross_check(price, other)` | Difference % = (our price − Swissquote) ÷ Swissquote × 100, and whether they agree |
| `board_snapshot(window, threshold, source)` | Everything one board card needs: price, z, signal, 1-hour arrow, then-vs-now (`lookback`) |

### `src/live_panel.py`: the self-updating parts (HTML + JS)
| Name | What it does |
|---|---|
| `THEME_CSS` | Shared colours (dark + light), the colour fades and the (i) hover-box style |
| `THEME_JS` | `watchTheme()`: each frame follows the page's `--mri-theme` live and re-colours itself (live window: also its graphs); `__mriThemeCheck` lets the page say "switch now" |
| `FEED_JS` | `readFeed()` / `watchFeed()`: read the hidden boxes that `app.py` refills; `isOnline()` |
| `tip(parts)` | An (i) icon whose hover box shows an explanation |
| `build_html(seed)` / `TEMPLATE` | The live window: Plotly graphs that read the price box and extend their lines |
| `build_board_html(seed)` / `BOARD` | The board cards; new numbers from the price box every 5 s. JS inside: `render()` cards, `hoverOn()`/`hoverOff()` + `explain()` + `mini()` hover strip (slides open, now + past), `panel()` drop-down menu, `srcNote()` its "price from … / cross-check" line, `toggle()` open/close (also Esc), `fit()` resizes the frame while the menu slides, `cardTip()` signal breakdown, `openHistory()` / `closeHistory()` / `histChart()` the step-by-step window drawn on the main page |

### `src/live_feed.py`: new prices through the page
| Name | What it does |
|---|---|
| `since_time(last_push, now)` | How far back to send: 15 minutes, or back to before a pause (at most 24 h) |
| `prices(...)` | The board, spot readings and minute bars, from the same functions as the API |
| `histories(source)` | Every then-vs-now list |
| `box(name, data)` | The hidden box itself, with the data as safe text |

### `src/visitor_theme.py`: one theme per visitor
| Name | What it does |
|---|---|
| `choose(mode, colors)` | Remembers this visitor's theme |
| `paint(theme_msg, session_id)` | Writes their colours into the message Streamlit sends them |
| `install()` | Hooks `paint` into Streamlit (a private part, so the version is pinned in `requirements.txt`) |

### `src/explain.py`: hover explanations
Every function returns the same six parts: **What it shows · Formula · Right now · Why it matters ·
Why you'd use it · How to read it**. `_card()` assembles them and adds the σ definition (`SIGMA`)
whenever σ appears. One function per thing you can hover: `board`, `curves`, `scatter`, `ratio_chart`,
`ratio_value`, `average`, `sigma`, `zscore`, `signal`, `z_chart`, `forecast_chart`, `trading_days`,
`daily_sigma`, `horizon_sigma`, `range68`, `scenarios`, `backtest`, `live_window`, `hour_by_hour`,
`lookback`.

### `src/references.py`: the Sources box
| Name | What it does |
|---|---|
| `groups(source)` | The source list as data (platform → what it's used for → links; `in_use` flag) |
| `problem(group)` | What isn't working about a source right now (from `data_sources.is_working`) |
| `build_html(source)` | The Sources box as HTML; only working sources are highlighted |

### `api.py`: the web API (http://127.0.0.1:8000/docs)
| Endpoint | Function | Returns |
|---|---|---|
| `GET /` | `home` | List of endpoints |
| `GET /series` | `series` | Daily values of a metal or ratio |
| `GET /signal` | `signal` | Today's z-score and BUY/HOLD/SELL |
| `GET /forecast` | `predict` | σ forecast from x to y |
| `GET /backtest` | `backtest` | How often past forecasts were right |
| `GET /live/spot` | `live_spot` | Recorded spot readings |
| `GET /live/sources` | `live_sources` | gold-api.com and Swissquote side by side, with the difference % |
| `GET /live/compare` | `live_compare` | Every source per metal at the same moment: gaps, spread, tracking gap |
| `GET /live/bars` | `live_bars` | 1-minute bars |
| `GET /live/board` | `live_board` | The board's data (`source=futures` or `etf`) |
| `GET /live/history` | `live_history` | Step-by-step list for one then-vs-now card (`metal`, `source`, `period`) |

### `app.py`: the page
| Group | Functions |
|---|---|
| Theme | `PALETTES`, `apply_theme(mode)`; `THEME`, `P` and colour names (BG, CARD, TEXT, ...); `--mri-theme` CSS marker; the flush-switch script (bottom of the file) |
| Startup | `start_api()` (API thread, once per server) |
| Live feed | `price_feed()` (every 5 s), `history_feed()` (every 60 s), `history_box()` |
| Cached loaders | `load_daily` (15 min), `load_intraday` (60 s), `load_hourly` (10 min), `path_check` (6 h), `icon_uri` |
| Drawing helpers | `heading`, `style`, `add_halo`, `clickable`, `curves_chart`, `hour_chart`, `price_columns`, `age_text`, `chart_key` |
| Pop-up windows | `open_window`, `close_window`, `window_body`, `show_window`, `day_clicked`, `clicked_day`, `data_table`, `hourly_table`, `day_view` |
| Frames | `stable_seed(name, key, build)`: keeps a frame's starting data until a control it depends on changes, so a theme switch doesn't reload it |
| Sections | `live_seed` (live window), `dashboard` (compare / ratio / forecast), `backtest_section`, `sources_window` (compare sources) (the board and its then-vs-now menu are drawn by `src/live_panel.py`) |

---

## 7. Every formula

Each line is explained step by step, with a worked example, in [11-formulas.md](11-formulas.md).

| Name | Formula | Where |
|---|---|---|
| Ratio | ratio = price(metal A) ÷ price(metal B) | `ratios.compute_ratio` |
| Start-at-100 curve | index = price ÷ first price × 100 | `ratios.index_to_100` |
| Average (rolling mean) | mean = (sum of last N values) ÷ N | `stats.rolling_stats` |
| σ, standard deviation | σ = √( Σ(value − mean)² ÷ N ) (population σ, ddof = 0) | `stats.rolling_stats`, `population_std` |
| z-score | z = (value − mean) ÷ σ | `stats.rolling_stats` |
| Signal | BUY if z < −threshold; SELL if z > +threshold; else HOLD | `stats.signal` |
| Log return | r = ln(price today ÷ price yesterday) (0.01 ≈ +1 %) | `forecast.log_returns` |
| Historical daily σ | σ = standard deviation of the last `lookback` returns | `forecast.daily_sigma_series` |
| EWMA daily σ | σ²(today) = λ·σ²(yesterday) + (1 − λ)·r²(today), λ = 0.94 | `forecast.daily_sigma_series` |
| Yearly σ | σ_year = σ_day × √252 | `forecast.forecast_sigma` |
| Square-root-of-time rule | σ(x → y) = σ_day × √(trading days from x to y) | `forecast.forecast_sigma` |
| Expected range | low/high = price × e^(∓k·σ_h), k = 1 (≈68 %) or 2 (≈95 %) | `forecast.forecast_sigma`, `cone` |
| Calm / stormy σ | 10th / 90th percentile of daily σ over 5 years | `forecast.volatility_scenarios` |
| Stretch | dev = ln(price ÷ rolling average) | `forecast.fit_regimes` |
| Regime model | next move ≈ drift + pull × dev (fit by least squares; pull capped at ≤ 0) | `forecast.fit_regimes` |
| Blend weight | w_stormy = (σ_today − σ_calm) ÷ (σ_stormy − σ_calm), clipped to 0…1 | `forecast.likely_paths` |
| Blended path | ln(path) = (1 − w)·ln(calm) + w·ln(stormy) | `forecast.likely_paths` |
| Scatter | r = correlation of daily % moves; slope from a straight-line fit | `app.dashboard` |
| ETF 1-hour change | (price now − price 60 min ago) ÷ price 60 min ago × 100 | `live.etf_hour_change` |
| **Then vs now** | change % = (price now − price then) ÷ price then × 100 | `lookback.change_pct` |
| Step list: change vs previous | (price − previous row's price) ÷ previous row's price × 100 | `lookback.breakdown` |
| Step list: change to now | (price now − this row's price) ÷ this row's price × 100 | `lookback.breakdown` |
| Then-vs-now worth | $1,000 then → $1,000 × price now ÷ price then today | `calc()` in the board's JS (hover text) |
| Swissquote mid | mid = (bid + ask) ÷ 2 of the tightest tier | `data_sources.swissquote_price` |
| Cross-check | diff % = (our price ÷ Swissquote − 1) × 100; agree if within ±0.5 % | `live.cross_check` |
| Source gap | gap % = (source ÷ gold-api at the same moment − 1) × 100; spread = max gap − min gap | `source_compare.compare_metal` |
| Tracking gap | source 24h % − gold-api 24h % (percentage points) | `source_compare.compare_metal` |
| Backtest hit rate | share of days with \|actual move\| ≤ k × predicted σ (target ≈ 68 % / 95 %) | `forecast.backtest` |
| Path accuracy | average \|ln(real ÷ guess)\|, flat line vs likely path | `forecast.path_accuracy` |

---

## 8. Refresh and cache timings

| What | How often | Set in |
|---|---|---|
| Spot price recorder | every 10 s | `live.POLL_SECONDS` |
| Board cards | every 5 s | `FEED_SECONDS` in `app.py` |
| Live window: spot and minute bars | every 5 s | `FEED_SECONDS` in `app.py` |
| Then-vs-now lists | every 60 s | `HISTORY_SECONDS` in `app.py` |
| Graphs | every 30 s | `GRAPH_REFRESH_SECONDS` |
| Swissquote cross-check | every 30 s | `live.CHECK_SECONDS` |
| Then-vs-now numbers | worked out once a minute, delivered with the board every 5 s | `live._board_stats` |
| Daily history cache | 15 min | `data_sources.CACHE_MAX_AGE_SECONDS` |
| Minute bars cache | 60 s | `data_sources.INTRADAY_MAX_AGE_SECONDS` |
| Hourly bars (clicked day) | 10 min | `load_hourly` |
| Path accuracy check | 6 h | `path_check` |
| Recorded spot history kept | 7 days | `live.KEEP_DAYS` |

---

## 9. Controls and what they change

| Control | Changes |
|---|---|
| Price source | Every price on the page: futures + live spot, or ETFs only |
| Metals | Which metals appear on the graphs and live window (the order you pick sets the ratio choices) |
| Date span | How much history the graphs show (1D/5D use 1-minute bars) |
| Ratio | Which pair is divided (only pairs of the metals you picked) |
| Average over (trading days) | The window N for the average and σ (board, ratio, signal) |
| BUY/SELL at ± σ | The threshold for the signal |
| Metals → Forecast what? | The forecast offers only the metals you picked (plus their ratio); none picked = no forecast graph |
| Forecast dates x, y | The period the σ forecast covers |
| Theme button | Dark (Draftor) or light (biography) colours, only for you; kept on reload |

The board (and its then-vs-now menu) always shows **all five metals** (not just the ones you picked), so you can compare them.

---

## 10. What was added, in order (changelog)

1. **Core:** daily prices (futures + ETFs), ratios, average/σ/z-score, BUY/SELL rule, σ forecast x → y, backtest, web API, tests, docs 01–09.
2. **Live:** background spot recorder (10 s), 1-minute bars, live window that updates without refreshing.
3. **One page:** no sidebar; controls in a sticky header that follows you down; all graphs as windows on one page.
4. **Board:** all metals with price and BUY/HOLD/SELL, ingot icons, green pulsing "latest" dot on graphs.
5. **ETF 1-hour arrow** next to each board price.
6. **Readability:** coloured sliders, readable text, proper capitalised table headers.
7. **Click a day → hour by hour** (1:00 AM, 2:00 AM, ...).
8. **High/low σ forecast lines** (calm and stormy scenarios); calm/stormy paths tested honestly against the flat line (the flat line stayed the main forecast).
9. **Auto-recalculating graphs** every 30 s (the "Re-calculate" button removed).
10. **Draftor look** (dark charcoal, blue accent, system font); "Chart style" control removed.
11. **Hover to learn:** six-part explanations everywhere, σ always defined, "Why you'd use it" in each.
12. **Ratio follows your metals** (e.g. Platinum/Silver), **Sources box** with links, **one price source drives everything**.
13. **Pop-up windows** like the biography Resume window for tables and hour-by-hour views.
14. **Top bar:** About Me link, light/dark button, transparent three-ore browser-tab icon.
15. **Then vs now:** every metal's price 24 h, 30 d, 6 mo, 1 y, 5 y and 20 y ago with ▲/▼ % change (`src/lookback.py`, test `test_lookback_prices_and_changes`), and this app map.
16. **Then vs now moved into the board:** hover a card → its then-vs-now row; click → the card lights up and an animated menu drops down with the six cards and the signal breakdown (Esc / × / click again closes). The separate window was removed; the board's frame now grows and shrinks with its content.
17. **Cleaner hover:** the always-visible hint text was removed. Hovering a card makes it glow and slides open a strip with its price now and its six past prices; it slides shut when you move away.
18. **Click a then-vs-now card → step-by-step window:** the six cards in the menu glow on hover; clicking one opens a window over the whole page listing every hour (24 h), day (30 d), month (6 mo, 1 y) or year (5 y, 20 y) up to now, with a chart, both % changes and a Download button (`lookback.breakdown`, `GET /live/history`, test `test_lookback_breakdown_steps`).
19. **Top bar and a flush theme switch:** Streamlit's bar (Deploy, ⋮) is hidden; one sticky bar at the very top holds METAL RATIO INDEX on the left and About Me + the light/dark button on the right, lined up with the page edges. Switching light/dark is now a single 0.45 s cross-fade of the whole page; the board and live window are no longer reloaded.
20. **Forecast follows your metals:** the σ forecast's *Forecast what?* list holds only the metals you picked (and their ratio). Pick only Silver → Silver's σ; pick none → no graph, a note asks you to pick a metal. Works the same for every metal.
21. **A second live source, Swissquote:** backup when gold-api.com fails, and a cross-check every 30 s. The board's click-open menu says where the price came from and how far the two sources are apart (✓ within 0.5%); new `GET /live/sources`; Swissquote added to the Sources box; test `test_swissquote_price_and_backup`. LBMA, Stooq, FRED and the key-based APIs were tested and left out (see docs/03-data-sources.md).
22. **Compare sources window:** every source side by side for each metal, measured at the same moment: Swissquote gap %, futures gap % (contango/backwardation), ETF tracking gap, spread %, agree ✓/⚠; one metal in detail; gap-over-time chart. Swissquote readings now saved to `data/check_ticks.csv`. New `src/source_compare.py`, `GET /live/compare`, test `test_source_compare_same_moment`.
23. **Git repository:** the project is now tracked with git (branch `main`). `test_recorder_keeps_only_new_readings` now uses a fixed date; before, it failed once its sample prices were more than 7 days old. The app itself did not change.
24. **Ready to be public:** the About Me link and its icon, personal links and personal folder paths were removed from the app and docs.
25. **Ready for the web:** new prices reach the board, live window and then-vs-now lists through Streamlit's own connection (`src/live_feed.py`) instead of `127.0.0.1:8000`, so they also work for visitors on a public website. Light/dark is now separate for each visitor (`src/visitor_theme.py`) and kept on reload. Dates and the "page updated" time use New York time. Streamlit pinned to 1.69.0. Three new tests (19 in total).
26. **About Me is back, and honest source highlights:** the About Me link is in the top bar again, left of the light/dark button. The Sources box highlights a source only while it's really answering; otherwise it loses the highlight and says what isn't working (checked every 30 s, `report()` / `is_working()` in `src/data_sources.py`). One new test (20 in total).
27. **Live prices fixed for Metal price mode:** Yahoo returned nothing for "the last 5 days" of futures although it had the data, so the 1-minute graph, live ratio and hour-by-hour windows were empty. The app now asks a second way when a request comes back empty (`_first_answer()` in `src/data_sources.py`). One new test (21 in total).

---

## 11. Where to change common things

| I want to... | Change |
|---|---|
| Add a look-back period (e.g. 10 years) | Add a line to `PERIODS` in `src/lookback.py` (and a short name in `SHORT` in the board's JS); the cards wrap by themselves |
| Change the menu animation | `#drop` / `.anim .tc` / `@keyframes rise` in `BOARD` (`src/live_panel.py`) |
| Make graphs refresh faster/slower | `GRAPH_REFRESH_SECONDS` in `app.py` |
| Change a colour | `PALETTES` in `app.py` (page), `THEME_CSS` in `src/live_panel.py` (board + live window) |
| Change an explanation | The matching function in `src/explain.py` |
| Change what counts as "agree" or "the same moment" | `AGREE_PCT`, `SAME_MOMENT` in `src/source_compare.py` |
| Add a data source link | `groups()` in `src/references.py` |
| Add another live price source | A reader function in `src/data_sources.py` (like `swissquote_price`), call it in `get_live_spot` (backup) or `Recorder.poll_once` (cross-check), and add it to `groups()` in `src/references.py` |
| Add a metal | `METALS`, `SOURCES`, `LIVE_SYMBOLS` in `src/data_sources.py`, plus an icon in `assets/icons/` and a colour in `METAL_COLORS` |
| Check nothing broke | `.venv/bin/pytest` (should say 21 passed) |
