# 7. The web API (`api.py`)

## What is an API?
An **API** (Application Programming Interface) lets **other programs** ask your app questions over the web.
The dashboard is made for people; the API is made for programs (a phone app, a spreadsheet, another script).
Answers come back as **JSON**, structured text that every programming language can read.

The API calls the same `src/` functions as the dashboard, so both always give the same numbers.

## Running it

```bash
source .venv/bin/activate
uvicorn api:app --reload
```

- `uvicorn` is the web server. `api:app` means "in the file api.py, use the object called app".
- Open **http://127.0.0.1:8000/docs**: FastAPI builds interactive docs automatically, and you can
  try every endpoint there with the **Try it out** button.

## Endpoints

All parameters are optional and have sensible defaults.
`source` is `futures` or `etf`. `series` is a metal (`Gold`) or a ratio (`Gold/Silver`), not case-sensitive.

### `GET /`
A welcome message, the list of metals and the list of sources.

### `GET /series`: daily values
| Parameter | Default | Meaning |
|---|---|---|
| `series` | `Gold/Silver` | Metal or ratio |
| `source` | `futures` | |
| `start`, `end` | all history | Dates, `YYYY-MM-DD` |

```
/series?series=Gold&start=2026-12-01
→ {"series": "Gold", "dates": ["2026-12-01", ...], "values": [3650.1, ...]}
```

### `GET /signal`: today's BUY / HOLD / SELL
| Parameter | Default | Meaning |
|---|---|---|
| `series` | `Gold/Silver` | |
| `window` | `252` | Rolling window in trading days (min 5) |
| `threshold` | `1.0` | Signal threshold, in σ |

```
→ {"series": "Gold/Silver", "date": "2026-12-22", "value": 86.85, "mean": 66.96,
   "std": 8.68, "z": 2.29, "signal": "SELL"}
```

### `GET /forecast`: predict σ from x to y ⭐
| Parameter | Default | Meaning |
|---|---|---|
| `series` | `Gold/Silver` | |
| `x` | last trading day | Start date |
| `y` | x + 30 days | End date |
| `model` | `ewma` | `ewma` or `historical` |
| `lookback` | `60` | Days for the historical model (5–1000) |

```
/forecast?series=Gold/Silver&x=2026-12-22&y=2027-01-22
→ {"series": "Gold/Silver", "model": "ewma", "x": "2026-12-22", "y": "2027-01-22",
   "trading_days": 23, "daily_sigma": 0.0165, "annualized_sigma": 0.262,
   "horizon_sigma": 0.079, "range_1sigma": [80.2, 94.0], "range_2sigma": [74.1, 101.8],
   "actual_value": null, ...}
```
`horizon_sigma` 0.079 means: expect a move of about ±7.9% (1σ) between x and y.
The `actual_*` fields are filled in when y is in the past. Every field is explained in [05-forecasting.md](05-forecasting.md).

### `GET /backtest`: how good is the method?
| Parameter | Default | Meaning |
|---|---|---|
| `series` | `Gold/Silver` | |
| `horizon` | `21` | Days ahead (1–504) |
| `model`, `lookback` | `ewma`, `60` | |

```
→ {"n": 6560, "horizon_days": 21, "within_1sigma": 0.682, "within_2sigma": 0.911,
   "avg_predicted_sigma": 0.058, "realized_sigma": 0.063}
```
Over all history: 68.2% of real moves landed inside ±1σ (spot on), but only 91% inside ±2σ (the ideal is 95%).
That gap is the "fat tails" effect: big surprise moves happen more often than the bell curve predicts.

> The `start` parameter is accepted, but it doesn't filter the backtest yet: it always runs on all history.

### `GET /live/spot`: recorded spot prices
| Parameter | Default | Meaning |
|---|---|---|
| `metals` | `Gold,Silver` | Comma-separated |
| `since` | none | Only readings after this time (New York time), e.g. `2026-12-22T22:00:00` |

```
→ {"server_time": "2026-12-22T22:24:42",
   "ticks": [{"t": "2026-12-22T22:24:37", "metal": "Gold", "price": 3604.56}, ...]}
```
Use `since` = your newest reading to receive only what's new.

### `GET /live/bars`: 1-minute bars
| Parameter | Default | Meaning |
|---|---|---|
| `metals` | `Gold,Silver` | |
| `source` | `futures` | |
| `since` | last 24 h | Only bars after this time (ET) |

```
→ {"times": ["2026-12-22T22:12:00", "2026-12-22T22:13:00"], "series": {"Gold": [3617.2, 3617.5], "Silver": [...]}}
```

### `GET /live/board`: every metal's price and signal
| Parameter | Default | Meaning |
|---|---|---|
| `window` | `252` | Rolling-average window, trading days |
| `threshold` | `1.0` | Signal threshold, in σ |
| `source` | `futures` | `futures` = live spot prices + futures averages; `etf` = 1-minute ETF prices + ETF averages |

```
→ {"window": 252, "threshold": 1.0, "metals": [
    {"metal": "Gold", "price": 3598.98, "price_source": "live spot", "age_s": 14,
     "change_24h": -0.004, "mean": 4411.85, "std": 413.15, "z": -1.97, "signal": "BUY",
     "etf_hour": {"etf": "GLD", "pct": 0.0017, "from": "2026-12-22T14:59",
                  "to": "2026-12-22T15:59", "market_open": false}}, ...]}
```
If there's no live price yet, `price` is the last daily close and `price_source` is `"last close"`.
`etf_hour` is the ETF's change over its last hour of trading (`pct` 0.0017 = +0.17%); `market_open` is
false when the newest ETF bar is more than 5 minutes old. It is `null` if Yahoo has no ETF minute data.
Each metal also has `lookback`: its price now and 24 hours / 30 days / 6 months / 1 year / 5 years / 20 years
ago, with the % change (`price` and `change` are `null` before the data starts). The board shows it on hover and
in the click-open menu.

### `GET /live/sources`: the two live sources side by side
No parameters. For each metal: `main` (the newest recorded price, its time, and which source gave it:
`gold-api.com`, or `Swissquote` if it was the backup) and `check` (Swissquote's latest price, bid, ask, and
`diff_pct` = (main − Swissquote) ÷ Swissquote × 100, with `agree` = true within 0.5%).
`check` is `null` for copper, which Swissquote doesn't quote. In futures mode, `/live/board` rows carry the
same `via` and `check`.

```json
{"metal": "Gold", "main": {"price": 3600.94, "time": "2026-12-23T02:28:07", "source": "gold-api.com"},
 "check": {"source": "Swissquote", "price": 3602.68, "bid": 3602.42, "ask": 3602.93, "diff_pct": -0.048, "agree": true}}
```

### `GET /live/compare`: every source side by side
| Parameter | Default | Meaning |
|---|---|---|
| `metal` | (all five) | One metal, e.g. `Palladium` |
| `history` | `false` | `true` also returns `gap_history`: the Swissquote and futures gap % in 5-minute steps |

Each metal has `rows` (one per source: `price`, `unit`, `time`, `gap`, `gap_pct`, `change_24h`,
`tracking_gap_pp`, `tracking_vs`, or `missing` when a source has nothing) and the summary `spread_pct`,
`spot_agree`, `futures_premium_pct` and `etf_tracking_gap_pp`. All gaps are measured against gold-api.com
at the same moment. Unknown metal → 400.

### `GET /live/history`: every step from a then-vs-now card to now
| Parameter | Default | Meaning |
|---|---|---|
| `metal` | `Gold` | Gold, Silver, Platinum, Palladium or Copper |
| `source` | `futures` | `futures` or `etf` |
| `period` | `30 days ago` | Which card: `24 hours ago` (hour by hour), `30 days ago` (day by day), `6 months ago` / `1 year ago` (month by month), `5 years ago` / `20 years ago` (year by year) |

```
→ {"label": "6 months ago", "step": "month", "then": 4149.4, "then_time": "2026-06-23T00:00",
   "now": 3599.5, "now_time": "2026-12-23T00:11", "note": null, "unit": "$/oz", "rows": [
     {"time": "2026-06-23T00:00", "price": 4149.4, "kind": "then", "chg_prev": null, "chg_now": -13.25},
     {"time": "2026-06-30T00:00", "price": 4038.5, "kind": "step", "chg_prev": -2.67, "chg_now": -10.87}, ...,
     {"time": "2026-12-23T00:11", "price": 3599.5, "kind": "now", ...}]}
```
`chg_prev` = % change from the row before; `chg_now` = % change from this row to now. Rows are oldest first.
An unknown metal gives 400; an unknown period gives 422.

### CORS
Browsers block a page from calling a different address unless that address allows it. The API allows
every page with `CORSMiddleware(allow_origins=["*"])`, so you can use it from your own web pages. (The dashboard itself
doesn't need this any more: see "Live streaming" in [06-dashboard.md](06-dashboard.md).) That's fine for an app that only runs on your own computer.

### Background recorder
When the API starts, its `lifespan` function starts the spot recorder (`src/live.py`). So running
`uvicorn api:app` alone also keeps recording prices. When you run the dashboard, it starts the API for you.

## Errors

| Status code | When | Example |
|---|---|---|
| `400 Bad Request` | You asked for something invalid | `series=Unobtainium`, or y before x |
| `422 Unprocessable` | A parameter has the wrong type | `x=yesterday` instead of a date |
| `503 Service Unavailable` | Prices couldn't be downloaded | No internet and no cache |

## Calling it from Python

```python
import requests
r = requests.get("http://127.0.0.1:8000/forecast",
                 params={"series": "Gold/Silver", "x": "2026-12-22", "y": "2027-03-22"})
print(r.json()["horizon_sigma"])
```

`NaN` (not-a-number) values are turned into `null` before sending, because JSON has no NaN.
