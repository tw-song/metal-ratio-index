# 8. Testing (`tests/test_core.py`)

## Why tests?
A test is a small program that checks other code gives the right answer. Run all of them with:

```bash
pytest
```

A green `20 passed` means the math still works. Run the tests after **every change**: if you break
something by accident, you'll find out in seconds, not weeks later from a wrong chart.

## Made-up data (a "fixture")
The tests don't use the internet. A **fixture** called `fake_prices` creates 600 weekdays of
random-walk prices for all five metals, with daily moves of about 1%. A fixed random seed (`42`)
means it's the same "random" data every time, so the results are repeatable.
Because we *know* the true daily σ is 1%, we can check that the forecast finds it.

## What each test checks

| Test | Checks that... |
|---|---|
| `test_std_matches_hand_calculation` | σ of `[2,4,4,4,5,5,7,9]` is exactly 2 (the textbook example), both by hand and in pandas; z of the last value = (9−5)/2 |
| `test_signal_rule` | z −1.5 → BUY, +1.5 → SELL, 0.3 → HOLD, NaN → NOT ENOUGH DATA |
| `test_ratio_and_series` | Gold/Silver is really gold ÷ silver; rescaled curves start at 100; an unknown metal raises an error |
| `test_sqrt_time_rule` | 28 calendar days = 20 trading days; horizon σ = daily σ × √20; the estimated daily σ is close to the true 1% |
| `test_backtest_coverage_near_68_percent` | On random-walk data, between 55% and 80% of real moves land inside ±1σ |
| `test_recorder_keeps_only_new_readings` | The recorder saves new spot readings, ignores repeats, writes them to disk, and reloads them after a restart; it keeps Swissquote's cross-check prices, leaving out metals Swissquote lacks (uses a temporary folder and fake readings) |
| `test_live_endpoints` | `/live/spot` returns readings; `/live/bars` returns only bars after `since`; an unknown metal gives 400 |
| `test_board_signals` | A metal 2σ below its average shows BUY with z = −2; one at its average shows HOLD; a metal with no live price falls back to its last close; each card says which source gave its price and carries the cross-check; every card carries its six then-vs-now rows (20 years ago = no data, because the fake prices start in 2024) |
| `test_etf_hour_change_open_and_closed` | A GLD that falls from 100 to 98.4 in the last hour shows −1.6%; the same bars viewed at night are labelled "market closed" |
| `test_volatility_scenarios_order_and_lines` | Calm σ < today's σ < stormy σ, so the calm lines sit inside today's and the stormy lines outside; the lines start at today's value and widen |
| `test_board_etf_mode_uses_only_etf_prices` | In ETF mode the board uses the ETF's minute price and ETF history, never the spot recorder; a 3-hour-old bar is not "live" |
| `test_lookback_prices_and_changes` | Then vs now: the newest minute price counts as "now"; 24 hours ago is read from the minute bars at the exact minute; 30 days back from a Sunday uses the Friday before; a fund that started later shows "no data" for 5 years ago instead of a made-up price; (75 − 50) ÷ 50 = +50 % |
| `test_lookback_breakdown_steps` | The step-by-step lists: 24 hours ago gives about one row per hour; 6 months ago gives the last trading day of each month (Jun–Nov, December being "now"); 20 years ago gives one row per year 2006–2025; the % columns use the same formula as the cards; a fund that started later begins at its first price with a note; `/live/history` answers 200, and 400 for an unknown metal |
| `test_swissquote_price_and_backup` | Swissquote's price is the middle of the tightest bid/ask (3601 and 3602 → 3601.5); its millisecond timestamp becomes a UTC time; when gold-api.com is down, gold comes from Swissquote; copper (which Swissquote lacks) stays empty; the cross-check difference % = (3610 − 3600) ÷ 3600 × 100 |
| `test_source_compare_same_moment` | With a spot price rising $1 a minute and futures 10 minutes behind at a +0.4% premium, the futures gap comes out exactly +0.4% (against the newest spot price it would look ~0.7% too low); Swissquote +0.1%; an ETF (per share) gets no price gap but a 0 tracking gap; spread = 0.4; copper's Swissquote row says why it's empty; the gap-over-time lines and `/live/compare` give the same numbers |
| `test_api_forecast` | `/forecast` answers 200 with a positive σ; `/signal` returns BUY/SELL/HOLD; a bad series gives 400 |

## Monkeypatching
`test_api_forecast` uses `monkeypatch` to temporarily replace `data_sources.get_history` with a function
that returns the fake prices. The API then runs normally, without internet, on known data.
`TestClient` calls the API directly, without starting a real server.

## Checking the JavaScript
The live panel's JavaScript was run with macOS's built-in JavaScript engine (JavaScriptCore), using stand-ins
for the browser and Plotly. Checked: the charts are created from the seed; only data newer than
the newest point is added; new points are appended to all three charts; the cards, the "seconds ago" counter and the
live BUY/SELL badge update.

## Checking it with two visitors
The app was opened in Chrome by two separate visitors at once, with every browser request to port 8000 blocked (as it
would be on a public website). Checked: prices keep arriving, the then-vs-now window opens, switching one visitor to
light leaves the other dark, and the choice survives a reload.

## Checking the dashboard
The dashboard was also run headless (without a browser) using Streamlit's `AppTest` tool, with real data:
it loaded with no exceptions, and still had none after switching to 4 metals, ETFs and "Lines + points".
