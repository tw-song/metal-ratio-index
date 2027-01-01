"""
forecast.py: predict how much a price (or ratio) will move between date x and date y.

The idea in 4 steps:
1. RETURNS: we look at daily % changes, ln(today / yesterday), not raw prices.
   Prices trend; daily changes behave much more like random noise, which we can measure.
2. DAILY σ: how big a typical daily change is. Two ways to measure it:
   - "historical": plain σ of the last N days (every day counts the same)
   - "ewma":       Exponentially Weighted Moving Average (recent days count more,
                   λ = 0.94 is the classic RiskMetrics setting). Reacts faster to calm/panic.
3. SQUARE-ROOT-OF-TIME: if days are independent, their variances add up, so
       σ over h days = daily σ × √h
   (2 days → ×1.41, 4 days → ×2, 25 days → ×5)
4. RANGE: price on day y is likely (≈68%) inside  current × e^(±1σ),  ≈95% inside ±2σ.

A forecast is only useful if we check it, so `backtest` replays history:
"if we'd used this method every day in the past, how often was the real move inside ±1σ?"
If the method works, the answer is about 68%.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR = 252
MIN_RETURNS = 20


def log_returns(series: pd.Series) -> pd.Series:
    """Daily log returns: ln(price today / price yesterday). 0.01 ≈ +1%."""
    return np.log(series).diff().dropna()


def daily_sigma_series(returns: pd.Series, model: str = "ewma",
                       lookback: int = 60, lam: float = 0.94) -> pd.Series:
    """Daily σ estimate for EVERY day, using only data up to that day (no peeking ahead)."""
    if model == "historical":
        return returns.rolling(lookback, min_periods=lookback).std()
    if model == "ewma":
        variance = (returns ** 2).ewm(alpha=1 - lam, adjust=False).mean()
        return np.sqrt(variance).iloc[MIN_RETURNS:]  # skip the shaky first days
    raise ValueError("model must be 'ewma' or 'historical'")


def trading_days_between(x: date, y: date) -> int:
    """Weekdays from x up to y (weekends skipped; holidays are ignored for simplicity)."""
    return int(np.busday_count(pd.Timestamp(x).date(), pd.Timestamp(y).date()))


@dataclass
class Forecast:
    series: str
    model: str
    x: str                      # start of the forecast window
    y: str                      # end of the forecast window
    as_of: str                  # last day of data the forecast used
    anchor_value: float         # price/ratio on that day
    trading_days: int           # x → y
    daily_sigma: float          # typical daily move (log return)
    annualized_sigma: float     # daily σ × √252: the usual "volatility" number
    horizon_sigma: float        # predicted σ of the move from x to y
    days_to_y: int              # as_of → y (the range below covers this)
    range_1sigma: tuple         # ≈68% likely range on day y
    range_2sigma: tuple         # ≈95% likely range on day y
    actual_value: float | None = None          # only if y is in the past
    actual_move: float | None = None
    actual_within_1sigma: bool | None = None
    realized_sigma: float | None = None        # σ that really happened between x and y

    def to_dict(self) -> dict:
        return asdict(self)


def forecast_sigma(series: pd.Series, x, y, model: str = "ewma",
                   lookback: int = 60, lam: float = 0.94) -> Forecast:
    """Predict the standard deviation of the move from date x to date y.

    Uses only data up to x, so if x is in the past you can see how the
    forecast would have done.
    """
    x, y = pd.Timestamp(x), pd.Timestamp(y)
    if y <= x:
        raise ValueError("The end date (y) must be after the start date (x).")

    history = series[series.index <= x].dropna()
    returns = log_returns(history)
    if len(returns) < max(MIN_RETURNS, lookback if model == "historical" else 0) + 1:
        raise ValueError("Not enough price history before x to measure σ.")

    daily = float(daily_sigma_series(returns, model, lookback, lam).iloc[-1])
    as_of = history.index[-1]
    anchor = float(history.iloc[-1])
    h_xy = max(trading_days_between(x, y), 1)
    h_anchor = max(trading_days_between(as_of, y), 1)
    spread = daily * math.sqrt(h_anchor)

    result = Forecast(
        series=str(series.name), model=model,
        x=str(x.date()), y=str(y.date()), as_of=str(as_of.date()),
        anchor_value=anchor, trading_days=h_xy,
        daily_sigma=daily, annualized_sigma=daily * math.sqrt(TRADING_DAYS_PER_YEAR),
        horizon_sigma=daily * math.sqrt(h_xy), days_to_y=h_anchor,
        range_1sigma=(anchor * math.exp(-spread), anchor * math.exp(spread)),
        range_2sigma=(anchor * math.exp(-2 * spread), anchor * math.exp(2 * spread)),
    )

    # If y has already happened, compare the forecast with reality.
    if y <= series.index[-1]:
        actual = float(series[series.index <= y].iloc[-1])
        move = math.log(actual / anchor)
        result.actual_value = actual
        result.actual_move = move
        result.actual_within_1sigma = abs(move) <= spread
        window = log_returns(series[(series.index > x - pd.Timedelta(days=1)) & (series.index <= y)])
        if len(window) >= 5:
            result.realized_sigma = float(window.std() * math.sqrt(h_xy))
    return result


def cone(fc: Forecast, center: pd.Series | None = None) -> pd.DataFrame:
    """The 'cone' for the chart: ±1σ and ±2σ bands that widen with √(days ahead).
    Centred on a flat line at today's value, or on `center` (a most-likely path) if given."""
    dates = pd.bdate_range(fc.as_of, fc.y)
    t = np.arange(len(dates))
    s = fc.daily_sigma * np.sqrt(t)
    a = fc.anchor_value if center is None else center.reindex(dates).to_numpy()
    return pd.DataFrame({"center": a, "lo1": a * np.exp(-s), "hi1": a * np.exp(s),
                         "lo2": a * np.exp(-2 * s), "hi2": a * np.exp(2 * s)}, index=dates)


def volatility_scenarios(series: pd.Series, fc: Forecast, model: str = "ewma", lookback: int = 60,
                         lam: float = 0.94, years: int = 5, low_q: float = 0.10,
                         high_q: float = 0.90) -> dict:
    """What the x -> y range would be if markets were calm (low σ) or stormy (high σ).

    Why: today's σ is only an estimate, and volatility itself changes. So we look at every
    daily σ over the past `years` years and take a typical calm day (10th percentile) and a
    typical stormy day (90th percentile). Each gives its own "most likely ± 1σ" lines.
    The middle line (most likely) is the same in all three: with no reliable trend, the best
    single guess for a price on day y is where it is now.
    """
    returns = log_returns(series[series.index <= pd.Timestamp(fc.as_of)])
    daily = daily_sigma_series(returns, model, lookback, lam).dropna()
    daily = daily[daily.index > daily.index[-1] - pd.DateOffset(years=years)]
    out = {}
    for name, d in (("low", float(daily.quantile(low_q))), ("current", fc.daily_sigma),
                    ("high", float(daily.quantile(high_q)))):
        h = d * math.sqrt(max(fc.trading_days, 0))
        out[name] = {"daily_sigma": d, "horizon_sigma": h,
                     "lo1": fc.anchor_value * math.exp(-h), "hi1": fc.anchor_value * math.exp(h),
                     "lo2": fc.anchor_value * math.exp(-2 * h), "hi2": fc.anchor_value * math.exp(2 * h)}
    return out


def scenario_lines(fc: Forecast, daily_sigma: float, center: pd.Series | None = None) -> pd.DataFrame:
    """Upper/lower ±1σ lines from as_of to y for a chosen daily σ (widen with √days),
    around a flat line at today's value or around `center` (that scenario's most-likely path)."""
    dates = pd.bdate_range(fc.as_of, fc.y)
    s = daily_sigma * np.sqrt(np.arange(len(dates)))
    mid = fc.anchor_value if center is None else center.reindex(dates).to_numpy()
    return pd.DataFrame({"mid": mid, "lo": mid * np.exp(-s), "hi": mid * np.exp(s)}, index=dates)


def fit_regimes(series: pd.Series, model: str = "ewma", lookback: int = 60, lam: float = 0.94,
                window: int = 252, years: int = 10) -> dict:
    """Learn how the series behaves on CALM days and on STORMY days.

    For every past day we know:
      dev  = how stretched the price is from its rolling average, in log terms: ln(price ÷ average)
      move = the NEXT day's move, ln(tomorrow ÷ today)
      σ    = that day's daily volatility (same method as the forecast)
    Days with σ below the median are "calm", the rest "stormy". For each group we fit a straight line
        move ≈ drift + pull × dev
      drift: a steady push up (+) or down (−) per day
      pull:  negative = it tends to snap back toward its average (mean reversion), the bigger the
             stretch the harder the snap; positive = stretches tend to keep going (momentum)
    """
    logp = np.log(series)
    dev = logp - np.log(series.rolling(window, min_periods=window).mean())
    move_next = logp.diff().shift(-1)
    sig = daily_sigma_series(log_returns(series), model, lookback, lam)
    df = pd.DataFrame({"dev": dev, "move": move_next, "sig": sig}).dropna()
    df = df[df.index > df.index[-1] - pd.DateOffset(years=years)]
    if len(df) < 100:
        raise ValueError("Not enough history to learn calm/stormy behaviour (need ~1.5 years).")
    cut = float(df["sig"].median())
    fits = {}
    for name, part in (("calm", df[df["sig"] <= cut]), ("stormy", df[df["sig"] > cut])):
        pull, drift = np.polyfit(part["dev"], part["move"], 1)
        fits[name] = {"drift": float(drift), "pull": float(min(pull, 0.0)), "days": int(len(part))}
        # pull is capped at 0: a fitted "momentum" pull would make the path run away exponentially.
    fits["median_sigma"] = cut
    return fits


def likely_paths(series: pd.Series, fc: Forecast, model: str = "ewma", lookback: int = 60,
                 lam: float = 0.94, window: int = 252, scen: dict | None = None) -> pd.DataFrame:
    """Most-likely path from x to y in a calm market, a stormy market, and the blend for today.

    Each path starts at today's value and, day by day, adds drift + pull × (how stretched it is now).
    The blend weight comes from where today's σ sits between a calm σ and a stormy σ:
      weight_stormy = (today's σ − calm σ) ÷ (stormy σ − calm σ), kept between 0 and 1.
    """
    history = series[series.index <= pd.Timestamp(fc.as_of)]
    fits = fit_regimes(history, model, lookback, lam, window)
    scen = scen or volatility_scenarios(history, fc, model, lookback, lam)
    lo, hi = scen["low"]["daily_sigma"], scen["high"]["daily_sigma"]
    w = float(np.clip((fc.daily_sigma - lo) / (hi - lo), 0, 1)) if hi > lo else 0.5
    dates = pd.bdate_range(fc.as_of, fc.y)
    d0 = float(np.log(history.iloc[-1] / history.iloc[-window:].mean()))
    out = {}
    for name in ("calm", "stormy"):
        a, b = fits[name]["drift"], fits[name]["pull"]
        d, logs = d0, [0.0]
        for _ in range(len(dates) - 1):
            step = a + b * d
            d += step
            logs.append(logs[-1] + step)
        out[name] = fc.anchor_value * np.exp(np.array(logs))
    out["likely"] = np.exp((1 - w) * np.log(out["calm"]) + w * np.log(out["stormy"]))
    paths = pd.DataFrame(out, index=dates)
    paths.attrs.update(weight_stormy=w, fits=fits, stretch=d0)
    return paths


def path_accuracy(series: pd.Series, horizon: int, model: str = "ewma", lookback: int = 60,
                  years: int = 5, step: int = 10) -> dict:
    """Would the calm/stormy path have beaten the flat "most likely" line in the past?

    Walk forward through the last `years` years, every `step` trading days. On each start day we
    fit the model using ONLY the data up to that day (no peeking at the future), predict
    `horizon` trading days ahead, then compare both guesses with what really happened.
    """
    series = series.dropna()
    horizon = max(int(horizon), 1)
    starts = series.index[-(years * 252):-horizon][::step]
    flat_err, path_err = [], []
    for start in starts:
        hist = series[series.index <= start]
        end = (start + pd.tseries.offsets.BDay(horizon)).date()
        try:
            fc = forecast_sigma(hist, start.date(), end, model, lookback)
            guess = float(likely_paths(hist, fc, model, lookback)["likely"].iloc[-1])
        except (ValueError, IndexError):
            continue
        real = float(series[series.index <= pd.Timestamp(end)].iloc[-1])
        flat_err.append(abs(math.log(real / fc.anchor_value)))
        path_err.append(abs(math.log(real / guess)))
    if not flat_err:
        return {"n": 0}
    flat, path = np.array(flat_err), np.array(path_err)
    return {"n": int(len(flat)), "flat_error": float(flat.mean()), "path_error": float(path.mean()),
            "path_closer_share": float((path < flat).mean())}


def backtest(series: pd.Series, horizon: int, model: str = "ewma",
             lookback: int = 60, lam: float = 0.94) -> tuple[pd.DataFrame, dict]:
    """Replay the forecast on every past day and compare it with what really happened.

    Returns (table, summary). The table has, for each day t:
      predicted_sigma: σ we would have predicted for the next `horizon` trading days
      actual_move:     the real log move from t to t + horizon
    """
    horizon = max(int(horizon), 1)
    sig = daily_sigma_series(log_returns(series), model, lookback, lam) * math.sqrt(horizon)
    logp = np.log(series)
    actual = logp.shift(-horizon) - logp  # the future move, lined up with day t
    table = pd.DataFrame({"predicted_sigma": sig, "actual_move": actual}).dropna()
    if table.empty:
        return table, {"n": 0}
    hits1 = (table["actual_move"].abs() <= table["predicted_sigma"]).mean()
    hits2 = (table["actual_move"].abs() <= 2 * table["predicted_sigma"]).mean()
    summary = {
        "n": int(len(table)),
        "horizon_days": horizon,
        "within_1sigma": float(hits1),   # should be ≈ 0.68
        "within_2sigma": float(hits2),   # should be ≈ 0.95
        "avg_predicted_sigma": float(table["predicted_sigma"].mean()),
        "realized_sigma": float(np.sqrt((table["actual_move"] ** 2).mean())),
    }
    return table, summary
