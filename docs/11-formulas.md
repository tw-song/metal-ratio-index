# 11. Every formula, explained

This page lists **every calculation the app makes** and goes through each one in four parts:

- **What it's for:** the question the formula answers, and where you see the answer in the app.
- **The formula:** written out in plain symbols.
- **How it works:** the steps, and why it's built that way.
- **Example:** real numbers worked through by hand.

The code location is under each heading, so you can open the file and see the same thing in Python.
[10-app-map.md](10-app-map.md) has the one-line summary table. This page explains each line of it.

Last updated: 23 Dec 2026.

---

## Symbols used on this page

| Symbol | Read as | Meaning |
|---|---|---|
| P, Pₜ | "price", "price on day t" | A metal's price (or a ratio) |
| N | "N" | How many values are in a window (e.g. 252 trading days ≈ 1 year) |
| Σ | "sum of" | Add up everything that follows |
| √ | "square root" | √25 = 5 |
| ln | "natural log" | The opposite of eˣ: ln(e) = 1, ln(1) = 0 |
| e | "e" | 2.71828…, the base of natural logs |
| σ | "sigma" | Standard deviation: how far values usually stray from their average |
| μ, mean | "mu", "mean" | The average |
| z | "z" | How many σ a value is from its average |
| λ | "lambda" | The EWMA memory setting (0.94) |
| k | "k" | How many σ wide a band is (1 or 2) |
| h | "h" | A number of trading days ahead (the horizon) |

---

## Part A: Building the numbers you look at

### A1. Ratio
*Code: `ratios.compute_ratio`. Also used in the live window (`ratioPoints` in `src/live_panel.py`) and
the minute-by-minute ratio graph in `app.py`.*

**What it's for:** Tells you how many units of metal B one unit of metal A buys. The whole BUY/SELL
idea is applied to this number.

**The formula**
```
ratio = price(A) ÷ price(B)
```

**How it works**
1. Keep only the days where **both** metals have a price, so that days with a missing price are never
   divided.
2. Divide the two columns row by row.

The units don't matter: Gold/Copper is ($/oz) ÷ ($/lb), a strange-looking number, but a ratio is only
ever compared with **its own past**, so the units cancel out in every comparison.

**Example**
```
Gold $3,604, Silver $41.59 → 3,604 ÷ 41.59 = 86.66
→ one ounce of gold buys about 87 ounces of silver.
```

---

### A2. Start-at-100 curve (index)
*Code: `ratios.index_to_100`. The live window does the same in JavaScript (`spotY`, `barY`) when it
shows more than one metal.*

**What it's for:** Lets you compare metals on one graph even though gold is about $3,600 and copper about $5.
Every line starts at 100, so the graph shows **% change since the start** instead of dollars.

**The formula**
```
index(t) = P(t) ÷ P(first day) × 100
```

**How it works:** Every column is divided by its own first real price. A value of 110 means "up 10 %
since the start of the graph" and 95 means "down 5 %".

**Example**
```
Gold: first price 3,600, today 3,960 → 3,960 ÷ 3,600 × 100 = 110   (up 10 %)
Copper: first price 5.00, today 4.75 → 4.75 ÷ 5.00 × 100 = 95      (down 5 %)
```

---

### A3. Percent change (then vs now, 24 h change, 1-hour arrow)
*Code: `lookback.change_pct`, `live._latest_spot`, `live._latest_etf`, `live.etf_hour_change`,
`source_compare.change_24h`.*

**What it's for:** Shows how much a price moved between two moments. You see it in the board's 24 h
change, the ETF ▲/▼ 1-hour arrow, and the six then-vs-now cards (24 h, 30 d, 6 mo, 1 y, 5 y, 20 y).

**The formula**
```
change % = (price now − price then) ÷ price then × 100
         = (price now ÷ price then − 1) × 100        (the same thing, written the way the code does it)
```

**How it works**
- **"Then":** the price at (or just before) the target moment. A weekend or holiday uses the last
  trading day before it. "24 hours ago" uses 1-minute bars, so it's the price at that exact minute.
  If the date is before the data starts, the answer is "no data", never an invented number.
- **ETF 1-hour arrow:** compares the newest 1-minute bar with the bar one hour before it. ETFs only
  trade 9:30–16:00 New York time, so at night this is the market's last open hour. A move smaller than
  ±0.005 % is shown as flat (■) instead of ▲/▼.

**Example**
```
then $50, now $75 → (75 − 50) ÷ 50 × 100 = +50 %
then $80, now $60 → (60 − 80) ÷ 80 × 100 = −25 %
```
Percent changes are **not symmetric**: −50 % followed by +50 % does not get you back where you started
(100 → 50 → 75). This is one reason the forecast uses log returns (B1) instead.

---

### A4. Step list: change vs the previous row and change to now
*Code: `lookback.breakdown`. You see it when you click one of the six then-vs-now cards.*

**What it's for:** The window that opens lists every hour, day, month or year from "then" to now. Each
row gets two numbers.

**The formulas**
```
change vs previous = (this row's price − previous row's price) ÷ previous row's price × 100
change to now      = (price now − this row's price) ÷ this row's price × 100
```

**How it works**
1. Pick the step size: 24 h → hours, 30 d → days, 6 mo and 1 y → months, 5 y and 20 y → years.
2. For each hour/day/month/year, keep its **last** price, which is that period's "close".
3. The current period hasn't finished, so its partial step is dropped and replaced by the "now" row.
4. Work out both changes for every row. The first row has no "previous", so that cell is empty.

**Example** (yearly steps)
```
Year   Price   vs previous                         to now (now = 4,300)
2021   1,800   —                                   (4,300 − 1,800) ÷ 1,800 × 100 = +138.9 %
2022   1,820   (1,820 − 1,800) ÷ 1,800 × 100 = +1.1 %   +136.3 %
...
```

---

### A5. "$1,000 then would be worth…"
*Code: `calc()` in the board's JavaScript (`src/live_panel.py`). It's in the hover text on a then-vs-now card.*

**What it's for:** Turns a % change into money that's easier to picture.

**The formula**
```
worth today = $1,000 × price now ÷ price then
```

**How it works:** $1,000 bought (1,000 ÷ price then) ounces or shares. That amount is worth
(1,000 ÷ price then) × price now today. Fees, storage and ETF costs are ignored.

**Example**
```
Gold 5 years ago $1,800, now $4,300 → 1,000 × 4,300 ÷ 1,800 = $2,389
```

---

## Part B: The BUY / HOLD / SELL rule

### B1. Average (rolling mean)
*Code: `stats.rolling_stats` (pandas `rolling(window).mean()`).*

**What it's for:** Gives the "normal" level for a price or ratio. The board, the ratio graph and the
signal all compare today with it.

**The formula**
```
mean = (P₁ + P₂ + … + P_N) ÷ N        over the last N trading days (including today)
```

**How it works:** "Rolling" means the window slides forward one day at a time. Each day, the oldest day
drops out and the newest comes in, so the average follows the market slowly. N comes from the
**Average over (trading days)** control (252 ≈ one year). Until there are N days of data, the answer is
empty, which shows as "NOT ENOUGH DATA".

**Example** (N = 5)
```
84, 86, 88, 90, 92 → (84 + 86 + 88 + 90 + 92) ÷ 5 = 440 ÷ 5 = 88
```

---

### B2. Standard deviation σ (population)
*Code: `stats.rolling_stats` (pandas `std(ddof=0)`) and `stats.population_std`, which does it by hand
so the tests can check pandas.*

**What it's for:** Measures how far values usually stray from their average, which tells you what
counts as "unusual".

**The formula**
```
σ = √( Σ (value − mean)² ÷ N )
```

**How it works**
1. Find the mean (B1).
2. Subtract the mean from each value. These are the **deviations**: some are positive, some negative.
3. **Square** each deviation. Squaring makes every deviation positive and makes big ones count more.
4. Average the squares. This is the **variance**.
5. Take the square root. This turns the variance back into the units of the price.

Dividing by **N** gives the *population* σ (`ddof = 0`). Dividing by **N − 1** gives the *sample* σ, which
the forecast's "historical" model uses (C2). With 252 days the two differ by only 0.2 %.

If values are roughly bell-shaped, about **68 %** of them fall within ±1σ of the mean and about **95 %**
within ±2σ. That's why "more than 1σ away" is a sensible meaning of "unusual".

**Example** (same five values, mean 88)
```
deviations:   −4, −2, 0, +2, +4
squared:      16,  4, 0,  4, 16      sum = 40
variance:     40 ÷ 5 = 8
σ:            √8 = 2.83
```

---

### B3. z-score
*Code: `stats.rolling_stats` (the z column), `live.board_snapshot` (board cards) and `ratioBadge` in the
live window's JavaScript.*

**What it's for:** Says how many σ today is from normal, in one number. It's the number the signal
is based on.

**The formula**
```
z = (value − mean) ÷ σ
```

**How it works:** Subtracting the mean gives "how far from normal". Dividing by σ turns that distance
into σ-units. That makes it comparable across anything: z = +2 means the same "unusually high" for
Gold/Silver as for copper.
- On the **board**, *value* is the live price, and mean and σ come from the daily history (worked out
  once a minute).
- On the **ratio graph**, *value* is the ratio on that day.

**Example**
```
value 92, mean 88, σ 2.83 → (92 − 88) ÷ 2.83 = +1.41
```

---

### B4. Signal
*Code: `stats.signal`.*

**What it's for:** The rule from the original notes, turned into a label.

**The formula**
```
z < −threshold  → BUY    (unusually low: cheap compared with its own past)
z > +threshold  → SELL   (unusually high: expensive compared with its own past)
otherwise       → HOLD
no σ yet        → NOT ENOUGH DATA
```
The threshold comes from the **BUY/SELL at ± σ** control (default 1).

**For a ratio A/B:** BUY means A is cheap compared with B, and SELL means A is expensive compared with B.

**Example**
```
z = +1.41, threshold 1 → 1.41 > 1 → SELL
z = −0.60, threshold 1 → inside ±1 → HOLD
```

---

### B5. BUY/SELL bands on the ratio graph
*Code: `app.dashboard` (ratio window).*

**What it's for:** The dashed and dotted lines around the ratio. The line in the middle is the average.
Above the top line is SELL, below the bottom line is BUY.

**The formula**
```
SELL line = mean + threshold × σ
BUY line  = mean − threshold × σ
```

**How it works:** This is B4 written as prices instead of z-scores. The ratio crosses the SELL line at
exactly the moment its z goes above +threshold.

**Example**
```
mean 88, σ 2.83, threshold 1 → SELL above 90.83, BUY below 85.17
```

---

## Part C: Forecasting σ from date x to date y

The forecast answers this question: **how far could the price move between x and y?** It doesn't try to
say *which way* the price will go. Experience and the accuracy check show that a flat line is
hard to beat (see C12). Instead, it gives a likely range.

### C1. Log return
*Code: `forecast.log_returns`.*

**What it's for:** Turns prices into daily moves. All of the forecast's maths uses these.

**The formula**
```
r(t) = ln( P(t) ÷ P(t − 1) )
```

**How it works:** For small moves, a log return is almost the % change: 0.01 ≈ +1 %. Log returns are
used instead of % changes for three reasons:
- **They add up:** the log return over 5 days is the sum of the five daily log returns. This is what
  makes the square-root-of-time rule (C5) work.
- **They are symmetric:** +0.1 then −0.1 gets you exactly back to the start.
- **The range never goes below zero:** P × e^(−σ) is always positive, however big σ is.

Prices trend, but daily returns behave much more like random noise, and noise can be measured.

**Example**
```
100 → 101: ln(101 ÷ 100) = ln(1.01) = 0.00995   (≈ +1 %)
101 → 100: ln(100 ÷ 101) = −0.00995              (exactly the opposite)
```

---

### C2. Daily σ: the "historical" model
*Code: `forecast.daily_sigma_series(model="historical")`.*

**What it's for:** Measures how big a typical daily move is right now.

**The formula**
```
σ_day = sample standard deviation of the last `lookback` daily log returns   (lookback = 60)
      = √( Σ (r − mean r)² ÷ (lookback − 1) )
```

**How it works:** This is the same idea as B2, applied to the last 60 daily returns instead of prices.
Every one of the 60 days counts the same, and the 61st day back counts not at all. It works it out for
every past day using only data up to that day, so there's no peeking ahead.

---

### C3. Daily σ: the "EWMA" model (the default)
*Code: `forecast.daily_sigma_series(model="ewma")`.*

**What it's for:** The same job as C2, but it reacts faster when markets suddenly calm down or panic.

**The formula** (EWMA = Exponentially Weighted Moving Average)
```
σ²(today) = λ × σ²(yesterday) + (1 − λ) × r²(today)        λ = 0.94
σ_day     = √σ²(today)
```

**How it works**
- Each day, the new estimate is **94 % yesterday's estimate + 6 % today's squared move**.
- Old days never fully drop out. Their weight shrinks by ×0.94 every day: a day from 1 week (5 trading
  days) ago counts 0.94⁵ ≈ 73 % as much as today, and one from 12 weeks (60 days) ago only 2 %.
- λ = 0.94 is the classic RiskMetrics setting for daily data.
- The first 20 estimates are thrown away, because the formula needs some history to settle down.

**Example**
```
yesterday σ = 0.010 (1 %), so σ² = 0.0001
today r = 0.020 (a 2 % day), so r² = 0.0004
σ²(today) = 0.94 × 0.0001 + 0.06 × 0.0004 = 0.000094 + 0.000024 = 0.000118
σ(today)  = √0.000118 = 0.01086   → one big day pushed σ from 1.00 % up to 1.09 %
```

---

### C4. Trading days between x and y
*Code: `forecast.trading_days_between` (NumPy `busday_count`).*

**What it's for:** Gives the h used in the square-root-of-time rule (C5). Markets don't move on weekends,
so only weekdays count.

**The formula**
```
h = number of weekdays from x up to (but not including) y
```
Holidays are ignored for simplicity. If x and y are the same day, h is set to 1.

**Example**
```
Monday → the next Monday = 5 trading days
```

---

### C5. Square-root-of-time rule (horizon σ)
*Code: `forecast.forecast_sigma`.*

**What it's for:** Turns "a typical daily move" into "a typical move over h days". This is the σ from x
to y.

**The formula**
```
σ(x → y) = σ_day × √h
```

**How it works:** If each day's move is independent of the others, their **variances add up**:
```
variance over h days = σ_day² + σ_day² + … (h times) = h × σ_day²
σ over h days        = √(h × σ_day²) = σ_day × √h
```
So σ grows with the **square root** of time, not in a straight line. Some up days and some down days
partly cancel out.

**Example**
```
σ_day = 1 %:   1 day → 1 %,   4 days → 2 %,   25 days → 5 %,   100 days → 10 %
```

---

### C6. Yearly σ (annualized volatility)
*Code: `forecast.forecast_sigma` (`annualized_sigma`).*

**What it's for:** Gives the "volatility" number that finance websites usually quote, so the app's numbers
can be compared with theirs.

**The formula**
```
σ_year = σ_day × √252        (252 ≈ trading days in a year)
```

**Example**
```
σ_day = 1 % → 1 % × 15.87 = 15.9 % a year
```

---

### C7. Expected range on day y (±1σ and ±2σ)
*Code: `forecast.forecast_sigma` (`range_1sigma`, `range_2sigma`).*

**What it's for:** The headline forecast: "the price on day y is probably between … and …".

**The formula**
```
σ_h  = σ_day × √(trading days from the last price to y)
low  = P_now × e^(−k × σ_h)
high = P_now × e^(+k × σ_h)          k = 1 (≈ 68 % likely), k = 2 (≈ 95 % likely)
```

**How it works**
- The range is in log terms (see C1), so it's **slightly lopsided** in dollars: the upside is a bit bigger
  than the downside, and the low can never go below zero.
- The middle of the range is **today's price**. With no reliable trend, the best single guess for the
  price on day y is where it is now.
- **This range counts from the last price, but σ(x → y) in C5 counts from x.** If x is in the future,
  these are two different numbers of days: the range covers everything between now and y.

**Example**
```
P_now = 100, σ_day = 1 %, 25 trading days → σ_h = 1 % × √25 = 5 % = 0.05
±1σ: 100 × e^(−0.05) = 95.12   to   100 × e^(0.05) = 105.13   (≈ 68 % likely)
±2σ: 100 × e^(−0.10) = 90.48   to   100 × e^(0.10) = 110.52   (≈ 95 % likely)
```

---

### C8. The cone
*Code: `forecast.cone`, `forecast.scenario_lines`.*

**What it's for:** Draws the shaded bands on the forecast graph, which widen from today towards y.

**The formula** (for each trading day t = 0, 1, 2, … from today to y)
```
band(t) = centre(t) × e^(± k × σ_day × √t)
```

**How it works:** This is C7 worked out for every day along the way, not only day y. At t = 0 the width is
zero. It then widens quickly at first and more slowly later, because of √t. The centre is a flat line at
today's price, or a "likely path" (C11) if you pick one.

---

### C9. Calm and stormy σ (volatility scenarios)
*Code: `forecast.volatility_scenarios`.*

**What it's for:** Today's σ is only an estimate, and volatility itself changes. This shows what the range
would be **if the market turned calm** or **if it turned stormy**.

**The formula**
```
σ_calm   = 10th percentile of every daily σ over the last 5 years
σ_stormy = 90th percentile of every daily σ over the last 5 years
range    = C7 with σ_calm (or σ_stormy) in place of today's σ_day
```

**How it works:** A **percentile** sorts the values from smallest to largest and picks the one a given
share of the way along. The 10th percentile is lower than 90 % of all values, so it's "a typical calm
day". The 90th percentile is higher than 90 % of all values, so it's "a typical stormy day".

**Example**
```
σ_calm = 0.6 %, σ_stormy = 1.8 %, 25 days, P = 100
calm:   ±1σ = 100 × e^(∓0.03) → 97.04 to 103.05
stormy: ±1σ = 100 × e^(∓0.09) → 91.39 to 109.42
```

---

### C10. Stretch, and the calm/stormy regime model
*Code: `forecast.fit_regimes`.*

**What it's for:** Learns how the price *behaved* in the past on calm days and on stormy days: did it
drift, and did it snap back towards its average?

**The formulas**
```
stretch  dev(t)  = ln( P(t) ÷ 252-day rolling average )
next move m(t)   = ln( P(t + 1) ÷ P(t) )
model            m ≈ drift + pull × dev
```

**How it works**
1. For every day in the last 10 years, record how stretched the price was (`dev`), the next day's
   move (`m`) and that day's σ.
2. Split the days at the **median σ**: below it is "calm", above it is "stormy".
3. For each group, draw the straight line through the (dev, m) dots that fits best. "Best" means
   **least squares**: the line that makes the sum of (actual m − line's m)² as small as possible.
   - **drift** is where the line crosses dev = 0. It's the steady push per day when the price is at
     its average.
   - **pull** is the slope. A negative pull means a price stretched above its average tends to fall
     back, and the further it's stretched, the harder it falls (**mean reversion**).
4. **The pull is capped at 0.** A positive (momentum) pull would make the predicted path run away
   exponentially, so it's set to 0 instead.

This needs at least 100 usable days (about 1.5 years once the 252-day average exists).

**Example**
```
drift = +0.0002 a day, pull = −0.01, price 10 % above its average (dev = 0.10)
expected next move = 0.0002 + (−0.01 × 0.10) = 0.0002 − 0.0010 = −0.0008   (≈ −0.08 %, pulled back)
```

---

### C11. Likely paths and the blend
*Code: `forecast.likely_paths`.*

**What it's for:** Draws the "calm path", the "stormy path" and the "likely path" lines on the forecast
graph.

**The formulas**
```
each day:   step = drift + pull × dev
            dev  ← dev + step
            ln(path) ← ln(path) + step                    (the path starts at today's price)

blend weight   w = (σ_today − σ_calm) ÷ (σ_stormy − σ_calm),   kept between 0 and 1
likely path    ln(likely) = (1 − w) × ln(calm path) + w × ln(stormy path)
```

**How it works**
1. Start each path at today's price and today's stretch.
2. Each day, apply that regime's model (C10). The move shrinks the stretch, so the next day's pull is
   weaker. The path curves gently towards the average instead of shooting past it.
3. The weight w says how stormy today is. w = 0 means as calm as a calm day, w = 1 as stormy as a
   stormy day. If σ_stormy equals σ_calm, w is 0.5.
4. The likely path mixes the two paths in log terms. That's a weighted geometric average, so it stays
   positive and treats up and down moves fairly.

**Example**
```
σ_today = 1.2 %, σ_calm = 0.8 %, σ_stormy = 1.6 % → w = (1.2 − 0.8) ÷ (1.6 − 0.8) = 0.5
calm path ends at 104, stormy at 98 → likely = e^(0.5 × ln 104 + 0.5 × ln 98) = √(104 × 98) = 100.96
```

---

### C12. Path accuracy check
*Code: `forecast.path_accuracy` (re-run at most every 6 hours).*

**What it's for:** An honest test: **would the likely path have beaten the flat line** in the past? This
check is why the flat line is still the main forecast.

**The formulas**
```
error(flat) = | ln( real price on day y ÷ today's price ) |
error(path) = | ln( real price on day y ÷ likely path's end ) |
flat_error  = average of error(flat)      path_error = average of error(path)
closer share = share of start days where error(path) < error(flat)
```

**How it works:** Walk through the last 5 years, starting a new test every 10 trading days. On each start
day, fit the model using **only data up to that day**, predict h days ahead, then measure both errors
against what really happened. A path that's really better should have the smaller average error and
win more than half of the tests.

---

### C13. Backtest: how often did reality land inside the range?
*Code: `forecast.backtest`.*

**What it's for:** Checks whether the σ forecast is *well-sized*: neither too narrow nor too wide.

**The formulas**
```
predicted σ(t) = σ_day(t) × √h
actual move(t) = ln( P(t + h) ÷ P(t) )

within ±1σ = share of days where |actual move| ≤ predicted σ       target ≈ 68 %
within ±2σ = share of days where |actual move| ≤ 2 × predicted σ   target ≈ 95 %
realized σ = √( average of actual move² )
```

**How it works:** Pretend you made the forecast on every past day, then look up what really happened h
days later.
- **Inside ±1σ well below 68 %** means the forecast was too narrow: it underestimated risk.
- **Well above 68 %** means it was too wide: it was too cautious.
- **Realized σ** is the typical size of the moves that actually happened (their root-mean-square). It
  should be close to the average predicted σ.

**Example**
```
1,000 past days, 700 of them had |actual| ≤ predicted σ → 70 % inside ±1σ (close to 68 %: well-sized)
```

---

### C14. Forecast vs reality, when y is already in the past
*Code: the end of `forecast.forecast_sigma`.*

**What it's for:** If you pick an x and y that have already happened, the app compares the forecast with
what really happened.

**The formulas**
```
actual move     = ln( price on y ÷ price on the last day before x )
inside ±1σ?     = |actual move| ≤ σ_h            (σ_h from C7)
realized σ(x→y) = sample σ of the daily log returns from x to y × √h    (shown when there are ≥ 5 returns)
```

---

## Part D: Comparing metals with each other

### D1. Scatter: correlation r and the trend line
*Code: `app.dashboard` (Compare metals window).*

**What it's for:** Answers the question "do two metals move together?". Each dot is one day (or one minute
for the 1D/5D spans): metal X's move goes left to right and metal Y's move goes up and down.

**The formulas**
```
move (%)  = ln( P(t) ÷ P(t − 1) ) × 100        (rows where neither metal moved are dropped)

r         = Σ (x − x̄)(y − ȳ) ÷ √( Σ (x − x̄)² × Σ (y − ȳ)² )       (Pearson correlation)
slope     = Σ (x − x̄)(y − ȳ) ÷ Σ (x − x̄)²                          (least-squares line)
intercept = ȳ − slope × x̄
trend line: y = slope × x + intercept
```
(x̄ and ȳ are the averages of the x and y moves.)

**How it works**
- The top of both fractions is the **covariance**. It's positive when X and Y tend to be above their
  averages on the same days.
- **r** divides the covariance by both spreads, so it always lies between −1 and +1:
  - +1: the dots lie on a rising line, so the metals always move together.
  - 0: no straight-line relationship.
  - −1: they always move in opposite directions.
- **The slope** answers "when X moves 1 %, how much does Y move on average?". A slope of 1.5 means Y
  usually moves 1.5 times as much as X.

**Example**
```
slope 1.42, r 0.80 for Gold (X) vs Silver (Y):
"when gold moves 1 %, silver moves about 1.42 %, and they usually move together"
```

---

## Part E: Comparing price sources

### E1. Swissquote mid price
*Code: `data_sources.swissquote_price`.*

**What it's for:** Turns a bank's two-sided quote into one fair price. Swissquote is the second live
source: a backup and a cross-check.

**The formula**
```
mid = (bid + ask) ÷ 2         using the tier with the smallest (ask − bid)
```

**How it works:** A dealer quotes a **bid**, which is what they pay you, and an **ask**, which is what they
charge you. The true price lies between the two. Swissquote publishes several price tiers for different
customers. The tier with the tightest gap is closest to the real market, so that's the one used.

**Example**
```
bid 4,299.50, ask 4,300.10 → (4,299.50 + 4,300.10) ÷ 2 = 4,299.80
```

---

### E2. Cross-check difference (board menu)
*Code: `live.cross_check`.*

**What it's for:** Shows the "price from … / cross-check ✓" line in a board card's drop-down menu.

**The formula**
```
difference % = (our price ÷ Swissquote price − 1) × 100
agree ✓      = |difference %| ≤ 0.5
```

**How it works:** Two good live sources usually agree within about 0.1 %. Much more than 0.5 % means one of
them is stale or wrong.

---

### E3. Gap %, spread %, tracking gap (Compare sources window)
*Code: `source_compare.compare_metal`, `source_compare.gap_history`.*

**What it's for:** Measures how far apart the four sources are for each metal: gold-api.com, Swissquote,
futures and ETF.

**The formulas**
```
gap %          = (source price ÷ gold-api price at the same moment − 1) × 100
spread %       = largest gap − smallest gap        (gold-api counts as a gap of 0)
24h change     = (price now ÷ price 24 h earlier − 1) × 100        (each source on its own)
tracking gap   = source's 24h change − gold-api's 24h change       (percentage points)
agree ✓        = |Swissquote gap| ≤ 0.5 %
```

**How it works**
- **The same-moment rule:** futures bars are about 10 minutes behind. Comparing a 10-minute-old futures
  price with this second's spot price would mix up "the sources disagree" with "the price moved in 10
  minutes". So each source's newest price is compared with the gold-api.com reading **closest in time,
  within 3 minutes**. The 24-hour-ago reading may be up to 45 minutes off, because markets pause.
- **Futures gap:** a positive gap is **contango**: metal for later delivery costs more because of
  storage and interest. A negative gap is **backwardation**: the metal is scarce right now.
- **ETFs** are priced per *share*, not per ounce, so their price can't be compared with spot. Only the
  **% move** can, and that's what the tracking gap measures. Until 24 hours of gold-api.com readings
  exist, the futures' 24h change is used as the yardstick instead (the row says "vs futures").
- **Gap over time:** every Swissquote or futures reading is paired with the nearest gold-api.com reading
  (within 3 minutes) and the gaps are averaged in 5-minute buckets, so the line is readable.

**Example**
```
gold-api 4,300.00; Swissquote 4,301.00; futures 4,317.20 (at the same moment)
Swissquote gap = (4,301.00 ÷ 4,300 − 1) × 100 = +0.023 %
futures gap    = (4,317.20 ÷ 4,300 − 1) × 100 = +0.400 %   (contango)
spread         = 0.400 − 0 = 0.400 %      (gold-api's 0 is the smallest gap)

GLD +1.10 % in 24 h, gold-api +1.25 % in the same 24 h → tracking gap = −0.15 points
```

---

## Which formula feeds which part of the page

| On the page | Formulas |
|---|---|
| Board card: price, 24 h change, ▲/▼ 1 h | A3 |
| Board card: BUY/HOLD/SELL | B1, B2, B3, B4 |
| Board hover strip and then-vs-now cards | A3, A5 |
| Step-by-step window | A4 |
| Board drop-down: cross-check | E1, E2 |
| Live prices window | A1, A2, B3, B4 |
| Compare metals: price, % curves, scatter | A2, D1 |
| Ratio and signal | A1, B1–B5 |
| Forecast σ | C1–C9, C11, C14 |
| Path accuracy and backtest | C10–C13 |
| Compare sources | E1, E3 |
