# 3. Data sources (`src/data_sources.py`)

## Two kinds of data

| Kind | From | Used for |
|---|---|---|
| **History**: years of daily closing prices | Yahoo Finance, through the `yfinance` library | All charts, statistics and forecasts |
| **Live spot**: the price right now | gold-api.com, a free JSON price API | The live price cards at the top, as a cross-check |
| **Second live spot**: backup + cross-check | Swissquote's free public quote feed (bid/ask) | Used when gold-api.com fails; compared with it every 30 s |

## Two "sources" of history
In the Controls window you choose **Futures** or **ETFs**. Each source is a dictionary that maps a metal to a ticker symbol:

| Metal | Futures ticker | Unit | ETF ticker | Unit |
|---|---|---|---|---|
| Gold | `GC=F` | $/oz | `GLD` | $/share |
| Silver | `SI=F` | $/oz | `SLV` | $/share |
| Platinum | `PL=F` | $/oz | `PPLT` | $/share |
| Palladium | `PA=F` | $/oz | `PALL` | $/share |
| Copper | `HG=F` | **$/lb** | `CPER` | $/share |

- **Futures** are contracts that track the metal itself. They're the closest free stand-in for the spot price.
- **ETFs** (Exchange-Traded Funds) are shares of a fund that holds the metal. One GLD share ≈ 1/10 oz of gold,
  and one SLV share ≈ 1 oz of silver, so the GLD/SLV ratio is about 10× smaller than the spot ratio.
  It still moves the same way, which is the point of comparing them.

## The main function: `get_history(source)`

```python
prices = get_history("futures")
```

returns a pandas **DataFrame**, a table with one row per date and one column per metal:

```
Date         Gold     Silver  Platinum  Palladium  Copper
2026-12-18   3677.9   42.75   1321.1    908.1      5.38
2026-12-21   3635.9   41.92   1316.2    903.9      5.42
```

What happens inside, step by step:

1. **Check the cache.** Is there a file `data/futures_prices.csv` less than 15 minutes old? If so, read it and stop.
2. **Download** all five tickers at once with `yf.download(..., period="max")`, which gets all available history.
3. **Clean up:** keep only the `Close` column, rename tickers to metal names (`GC=F` → `Gold`),
   remove time zones from dates, and drop rows where every price is missing.
4. **Save** the table to the CSV file, for next time.
5. **If the download fails** but an old CSV exists, use the old one. Old data is better than a crash.
   With no CSV at all, it raises `DataUnavailable`, and the dashboard shows a friendly error.

### Why cache?
Downloading 25 years of prices takes a few seconds. Without a cache, every click in the dashboard would
download again. The cache makes the app fast, and it's polite to Yahoo's servers. The dashboard also keeps
its own copy in memory (`@st.cache_data`, see [06-dashboard.md](06-dashboard.md)).

`data/*.csv` is listed in `.gitignore`, so these files are never saved to git: anyone can download them again.

## Live prices: `get_live_spot(metals)`

```python
get_live_spot(["Gold", "Silver"])
# {"Gold": {"price": 3604.40, "updated": "2026-12-23T02:52:37Z"}, "Silver": {...}}
```

It calls `https://api.gold-api.com/price/XAU` (gold), `XAG` (silver), `XPT`, `XPD` and `HG`.
If gold-api.com fails for a metal, the same call tries **Swissquote** instead (`"via": "Swissquote"`).
If both fail, its value is `None`, and the dashboard shows "unavailable" instead of crashing.
**Rule: an extra data source must never be able to break the app.**

## The second live source: Swissquote

Swissquote is a Swiss bank. Its public quote feed
(`https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/XAU/USD`, also `XAG`, `XPT`, `XPD`)
answers without an account. It has **no copper**.

- **`swissquote_price(metal)`** reads one metal. The answer lists several price tiers, each with a
  **bid** (what a buyer would pay you) and an **ask** (what a seller would charge you). We take the tier with
  the smallest gap and use the middle: **mid = (bid + ask) ÷ 2**.
- **`get_swissquote_spot(metals)`** reads several; copper and failures come back as `None`.
- **Backup:** `get_live_spot` uses it only when gold-api.com doesn't answer.
- **Cross-check:** every 30 s the recorder asks Swissquote on its own (`Recorder.check`), and
  `live.cross_check(price, other)` works out **difference % = (our price − Swissquote's) ÷ Swissquote's × 100**.
  Two good live sources usually agree within about 0.1%; the board shows ✓ within 0.5%, ⚠ beyond that.

**Why two sources?** Any single source can freeze, lag or send a wrong number. If two independent sources
agree, you can trust the price; if they disagree, you know to look closer. That's the same idea as checking
a sum two different ways.

## Comparing all the sources (`src/source_compare.py`)
The **Compare sources** window (and `GET /live/compare`) puts every source side by side for each metal:
gold-api.com spot, Swissquote spot, Yahoo futures and Yahoo ETF. Each source's newest price is compared with
gold-api.com's price **at the same moment** (`value_near`, within 3 minutes), so a delayed source isn't
blamed for the price having moved.

| Function | What it does |
|---|---|
| `gather(metal, recorder, futures_bars, etf_bars)` | Collects one metal's price series from every source |
| `compare_metal(metal, series, now)` | Each source's price, time, gap ($ and %), 24h change, tracking gap; plus spread % and agree |
| `gap_history(series)` | Swissquote's and the futures' gap % over time, in 5-minute steps |
| `value_near(s, t)`, `change_24h(s, t)` | Helpers: the reading nearest a time; % change over the 24 hours before it |

The recorder now also saves every Swissquote reading to `data/check_ticks.csv` (7 days), so the gap can be drawn over time.

## Sources we tested and didn't add (Dec 2026)

| Source | What it offers | Why it isn't in the app |
|---|---|---|
| LBMA (London benchmark prices) | The official daily gold/silver/platinum/palladium prices, back to 1968 | Its site blocks programs with a "prove you're a browser" check; we don't get around that |
| Stooq | Free daily spot history (XAUUSD…) | Same: a browser check blocks programs |
| FRED (St. Louis Fed) | Monthly copper price (IMF) | Didn't answer from this computer (timed out) |
| Alpha Vantage | Gold/silver spot and history, copper monthly | Needs a free account key (about 25 calls a day) |
| metals.dev, goldapi.io, metalpriceapi.com | Live and historical spot for many metals | Need a free account key; free plans allow about 100 calls a month, too few for live updates |

The key-based ones could still be added as a once-a-day extra cross-check if you sign up for a key.

## Keeping it as recent as possible

| Data | Function | Delay | Refreshed |
|---|---|---|---|
| Live spot (gold-api.com) | `get_live_spot` via `src/live.py` | **seconds** (source updates ~every 30 s) | recorder checks every 10 s; browser every 5 s |
| Cross-check spot (Swissquote) | `get_swissquote_spot` via `src/live.py` | **seconds** | every 30 s |
| 1-minute bars, futures | `get_intraday` | **~10 min** (the exchange delays free futures data) | every 60 s |
| 1-minute bars, ETFs | `get_intraday` | near real-time, but **only 9:30–16:00 ET, Mon–Fri** | every 60 s |
| Daily history | `get_history` | last close | every 15 min |
| Hour-by-hour (one day you click) | `get_hourly` | last ~2 years only | cached 10 min |

Three functions join these together:

- **`get_intraday(source, days=5)`** downloads 1-minute bars for the last 5 days; if Yahoo sends nothing for
  that, it asks for 7 days instead (the most Yahoo allows). On 1 Jan 2027 only the second request worked.
  It converts the times to New York time (ET). It keeps them in memory for 60 seconds, because a new
  1-minute bar only appears once a minute.
- **`merge_latest(daily, intraday)`** writes each metal's newest minute price into **today's row** of the
  daily table. So every daily graph, the ratio, the z-score and the forecast end at "now", not at yesterday's close.
- **The spot recorder** (`src/live.py`) is a background **thread**: a second line of work inside the program
  that loops forever. It asks gold-api.com for all five metals every **10 seconds**, keeps each *new*
  reading in memory, and appends it to `data/live_ticks.csv` (7 days are kept). gold-api.com publishes
  a new price about every 30 s, so each one is caught within seconds. The recorder runs whether or not
  a browser is open, so the live line has no gaps while the dashboard or API is running.

Why we don't put the spot price straight into the futures graphs: futures trade slightly **above**
spot (about +0.3% for gold today). Splicing a spot price onto a futures line would create a fake drop.
So the live spot gets its own line, and the futures graphs continue with futures minute bars.

## About web scraping
The original plan included scraping an HTML page with BeautifulSoup. Before scraping, we checked each
candidate site's `robots.txt` (the file where a site says what automated programs may read):

- stooq.com: blocks all bots except search engines.
- monex.com: protected by a bot challenge page.
- kitco.com: `robots.txt` allows it, but we haven't checked its terms of use yet.

So the live cross-check uses gold-api.com, which is **made** for programs to read. Scraping
remains a possible learning exercise. If we add it, it'll follow the same rule: if it fails, the app carries on.
