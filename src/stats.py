"""
stats.py: average, standard deviation, z-score and the BUY/SELL rule from your notes.

STANDARD DEVIATION (σ, "sigma") measures how spread out numbers are around their average.
  - Small σ: values stay close to the average.
  - Big σ: values swing a lot.
About 68% of values usually fall within ±1σ of the average, and about 95% within ±2σ.

Z-SCORE = (today - average) / σ  says "how many σ away from normal is today?"
  z = +1.5 → today is 1.5 standard deviations ABOVE average.
"""
from __future__ import annotations

import math

import pandas as pd


def population_std(values: list[float]) -> float:
    """σ worked out by hand, step by step (used to check pandas in the tests).

    1. find the average   2. measure each value's distance from it, squared
    3. average those squares (the "variance")   4. square-root it
    """
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    return math.sqrt(variance)


def rolling_stats(series: pd.Series, window: int) -> pd.DataFrame:
    """For every day: the average and σ of the previous `window` days, and the z-score.

    "Rolling" = a window that slides forward one day at a time, so the average
    adapts as markets change. ddof=0 means "population σ", the same as population_std.
    """
    roll = series.rolling(window, min_periods=window)
    mean = roll.mean()
    std = roll.std(ddof=0)
    return pd.DataFrame({
        "value": series,
        "mean": mean,
        "std": std,
        "z": (series - mean) / std,
    })


def signal(z: float, threshold: float = 1.0) -> str:
    """Your rule: more than `threshold` σ below average → BUY, above → SELL."""
    if z is None or pd.isna(z):
        return "NOT ENOUGH DATA"
    if z < -threshold:
        return "BUY"
    if z > threshold:
        return "SELL"
    return "HOLD"
