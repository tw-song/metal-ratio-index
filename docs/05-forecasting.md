# 5. Forecasting σ from date x to date y (`src/forecast.py`)

**The question:** how big a move should we expect in a price or ratio between date **x** and date **y**?
The answer is a standard deviation, plus a likely range for the value on date y.

## Step 1: daily returns
We don't measure σ of the prices themselves, because prices trend (gold went from $300 to $3,600).
Instead we look at **daily changes**:

```
log return = ln(price today ÷ price yesterday)      0.01 ≈ +1%
```

`log_returns(series)` computes these. Daily changes behave much more like random noise,
and noise is something we can measure.

**Why the natural log (ln)?** Log returns add up over time: the 3-day move is the sum of three daily moves.
Ordinary percentages don't (+10% then −10% isn't 0%). That property is what makes step 3 work.

## Step 2: daily σ, two methods
`daily_sigma_series(returns, model, lookback)` estimates the typical daily move **for every day**,
using only data up to that day (no peeking into the future).

| Method | How | Behavior |
|---|---|---|
| **Historical** | Plain σ of the last `lookback` days | Every day counts the same; slow to react |
| **EWMA** | Exponentially Weighted Moving Average of squared returns, λ = 0.94 | Recent days count more; reacts quickly to calm or panic |

EWMA in one line: *today's variance = 0.94 × yesterday's variance + 0.06 × (today's return)²*.
λ = 0.94 is the classic setting from RiskMetrics, a widely used method for measuring market risk.

## Step 3: the square-root-of-time rule
If daily moves are independent, their **variances add up**. Over h days the variance is h × daily variance, so:

```
σ over h days = daily σ × √h
```

| Days ahead | Multiply daily σ by |
|---|---|
| 1 | 1.00 |
| 4 | 2.00 |
| 22 (~1 month) | 4.69 |
| 252 (~1 year) | 15.87 (this is "annualized volatility") |

`trading_days_between(x, y)` counts weekdays from x to y (weekends skipped; holidays ignored, for simplicity).

## Step 4: `forecast_sigma(series, x, y, model, lookback)`
It returns a `Forecast` object with these fields:

| Field | Meaning |
|---|---|
| `as_of`, `anchor_value` | The last day of data on or before x, and the value that day |
| `trading_days` | Weekdays from x to y |
| `daily_sigma` | Typical daily move |
| `annualized_sigma` | daily σ × √252 |
| `horizon_sigma` | **The answer:** predicted σ of the move from x to y |
| `range_1sigma` | ≈68% likely range on day y: anchor × e^(±σ) |
| `range_2sigma` | ≈95% likely range on day y: anchor × e^(±2σ) |
| `actual_value`, `actual_move`, `actual_within_1sigma`, `realized_sigma` | Filled in only if y is in the past: what really happened |

**Why e^(±σ), not ±σ?** Because σ is measured in log returns. Converting back with `exp` keeps the range
realistic: a price can rise 50%, but it can never fall below zero.

**Pick an x in the past** to test the method. The forecast only uses data up to x, so you can compare it
with what actually happened afterwards.

### `volatility_scenarios(series, fc, ...)` and `scenario_lines(fc, daily_sigma)`
"What would the range be in a **calm** market, or a **stormy** one?"
1. Work out the daily σ for every day of the last 5 years (same method as the forecast).
2. Take the **10th percentile** (a calm day: only 10% of days were quieter) and the **90th percentile**
   (a stormy day: only 10% were jumpier).
3. For each, plus today's σ, apply the same √time rule: `σ for x → y = daily σ × √(trading days)`, and the
   ranges `value × e^(±1σ)` and `e^(±2σ)`.

`scenario_lines` turns one daily σ into the upper and lower lines drawn on the chart, widening day by day.
The **most likely** value is the same in every case, today's value: the forecast predicts *how far* the
price may move, not *which way*.

### Is the flat "most likely" line really a prediction?
Yes. It's the forecast of the **random walk** idea: prices go up or down about as often as a coin flips, so the
single most accurate guess for a future price is today's price. What can be predicted reliably is **how far**
prices move, which is σ.

We tested a smarter-looking alternative, built from calm and stormy markets (below), and checked it honestly.

### `fit_regimes(series, ...)` and `likely_paths(series, fc, ...)`: calm and stormy paths
1. For every past day, measure how **stretched** the price is from its rolling average: `dev = ln(price ÷ average)`,
   and that day's σ. Days with σ below the median are **calm**, the rest **stormy**.
2. For each group, fit a straight line: `next day's move ≈ drift + pull × dev`.
   - **drift**: a steady push up or down per day.
   - **pull**: negative = the price tends to snap back toward its average (mean reversion). Capped at 0, because
     a "keep going" pull would make the path run away.
3. Starting from today, step forward one trading day at a time with each group's drift and pull: that's the
   **calm path** and the **stormy path**.
4. The **blend** mixes them by how stormy today is:
   `weight_stormy = (today's σ − calm σ) ÷ (stormy σ − calm σ)`, kept between 0 and 1.

Example, Dec 22, 2026: Gold/Silver was 26% above its 1-year average. Stormy days have historically snapped back, so
the stormy path fell from 87.3 to 83.9 in a month; calm days drifted up, to 88.0. Today was halfway: blend 85.9.

### `path_accuracy(series, horizon, ...)`: did the paths beat the flat line?
For every 10th trading day over 5 years, fit the paths using **only the data available that day** (no peeking),
forecast 22 trading days ahead, and compare both guesses with what really happened.

Our test (Dec 2026, 7 series): the blended path beat the flat line on only **1 of 7** series (Gold/Silver, by 0.05
points), and called the direction right 40–56% of the time, about a coin flip. Versions with only the snap-back,
or only the drift, also won on just 2 of 7. That's why the flat line stays the main forecast, and the paths are
shown alongside it with this check under the graph, run live for whichever series you pick.

### `cone(fc)`
Builds the shaded "cone" on the chart: the ±1σ and ±2σ bands for every business day from `as_of` to y.
They widen with √(days ahead): uncertainty grows, but more and more slowly.

## Step 5: does it work? `backtest(series, horizon, model, lookback)`
A forecast you never check is just a guess. The backtest replays history:

1. For **every past day t**: what σ would we have predicted for the next `horizon` days? (`predicted_sigma`)
2. What move actually happened from t to t + horizon? (`actual_move`)
3. Count how often |actual move| ≤ predicted σ.

| Result inside ±1σ | Meaning |
|---|---|
| ≈ 68% | The method is well calibrated |
| much less | It **underestimated** risk: real moves were bigger than predicted |
| much more | It overestimated risk: too cautious |

Example from live data (Gold/Silver, EWMA, 22-day horizon, last year): **70% inside ±1σ, 94% inside ±2σ**.
That's close to the ideal 68% / 95%.

## Limitations (be honest about them)
- Markets have **fat tails**: big crashes happen more often than the bell curve predicts.
- σ says how **big** a move will probably be, **not which direction**.
- Holidays aren't removed from the trading-day count.
- A possible next step: a GARCH model (the `arch` library), a more advanced version of EWMA.
