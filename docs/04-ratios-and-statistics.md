# 4. Ratios and statistics (`src/ratios.py`, `src/stats.py`)

## Ratios

A **ratio** divides one price by another:

```
Gold/Silver = 3604 ÷ 41.59 ≈ 86.7   → one ounce of gold buys ~87 ounces of silver
```

```python
ratio = compute_ratio(prices, "Gold", "Silver")
```

It keeps only the days where **both** metals have a price (`dropna()`), then divides the two columns.
pandas divides every row at once. This is called *vectorized* math: no loop needed.

**Units don't matter.** Gold/Copper divides $/oz by $/lb, which gives a strange-looking number.
That's fine, because a ratio is only ever compared with **its own history**.

### `get_series(prices, "Gold/Silver")`
A small helper that turns text into data: `"Gold"` gives the gold price, and `"Gold/Silver"` gives the ratio.
Matching ignores upper/lower case. Both the dashboard and the API use it, so they understand the same names.

### `index_to_100(prices)`: comparing curves
Gold is ~$3,600 and copper is ~$5. Drawn on the same axis, copper would be a flat line at the bottom.
So every column is divided by its own first value and multiplied by 100:

```
day 1: 100   day 50: 112   → up 12% since the start
```

Now all metals share one axis and show **% change**. (We deliberately avoid charts with two y-axes:
they're easy to misread.)

## Statistics

### Average (mean)
Add up the values and divide by how many there are.

### Standard deviation (σ, "sigma")
How spread out the values are around the average. Worked by hand in `population_std`:

```
values:              2  4  4  4  5  5  7  9
1. average:          40 ÷ 8 = 5
2. distance², each:  9  1  1  1  0  0  4  16
3. average of those: 32 ÷ 8 = 4          ← the "variance"
4. square root:      √4 = 2              ← σ
```

For data that's roughly bell-shaped: **~68%** of values fall within ±1σ of the average, and **~95%** within ±2σ.

### Rolling statistics: `rolling_stats(series, window)`
The average of *all* history isn't very useful. The gold/silver ratio averaged ~50 decades ago and is much
higher now. So we use a **rolling window**: for each day, the average and σ of the previous `window` days
(for example 252 trading days ≈ 1 year). The window slides forward one day at a time, so the average adapts.

The function returns a table with four columns: `value`, `mean`, `std`, `z`.
The first `window − 1` rows are empty (NaN), because there isn't enough history yet.

> The dashboard computes this on **all** history and only then cuts it to the dates you picked.
> That way, the first day you see already has a full year of history behind its average.

### z-score

```
z = (today − average) ÷ σ
```

"How many standard deviations from normal is today?"
Example from the live data: ratio 86.85, average 66.96, σ 8.68 → z = (86.85 − 66.96) ÷ 8.68 ≈ **+2.29**.

### The signal: `signal(z, threshold)`
The rule from the notes, with an adjustable threshold (a slider in the Controls window, default 1):

| z | Signal | Meaning for Gold/Silver |
|---|---|---|
| below −threshold | **BUY** | Ratio unusually low: gold is cheap compared to silver |
| between | **HOLD** | Normal range |
| above +threshold | **SELL** | Ratio unusually high: silver is cheap compared to gold |
| not enough data | NOT ENOUGH DATA | The window isn't full yet |

**Important limitation:** this rule assumes the ratio tends to return to its average (*mean reversion*).
That often happens, but it isn't guaranteed, and a ratio can stay "unusual" for years.
