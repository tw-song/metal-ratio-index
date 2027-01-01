"""
ratios.py: turn prices into ratios and comparable curves.

A RATIO divides one price by another. Gold/Silver = 86 means one ounce of gold
buys 86 ounces of silver. We compare a ratio only with its OWN history, so the
units don't matter (Gold/Copper is $/oz ÷ $/lb: a big number, and that's fine).
"""
from __future__ import annotations

import pandas as pd


def compute_ratio(prices: pd.DataFrame, numerator: str, denominator: str) -> pd.Series:
    """numerator ÷ denominator, on the days where both have a price."""
    if numerator == denominator:
        raise ValueError("Pick two different metals for a ratio.")
    both = prices[[numerator, denominator]].dropna()
    ratio = both[numerator] / both[denominator]  # pandas divides every row at once
    ratio.name = f"{numerator}/{denominator}"
    return ratio


def get_series(prices: pd.DataFrame, spec: str) -> pd.Series:
    """Turn text like "Gold" or "Gold/Silver" into a price or ratio series.

    The dashboard and the API both use this, so they always agree.
    """
    lookup = {c.lower(): c for c in prices.columns}  # match names case-insensitively
    parts = [p.strip().lower() for p in spec.split("/")]
    missing = [p for p in parts if p not in lookup]
    if missing or len(parts) not in (1, 2):
        raise ValueError(f"Can't understand {spec!r}. Use e.g. 'Gold' or 'Gold/Silver'. "
                         f"Known metals: {list(prices.columns)}")
    if len(parts) == 1:
        s = prices[lookup[parts[0]]].dropna()
        return s.rename(lookup[parts[0]])
    return compute_ratio(prices, lookup[parts[0]], lookup[parts[1]])


def index_to_100(prices: pd.DataFrame) -> pd.DataFrame:
    """Rescale every column so it starts at 100.

    Why: gold is ~$3,600 and copper ~$5. On one chart, copper would be a flat line
    at the bottom. Starting everything at 100 shows % change instead:
    110 means "up 10% since the start".
    """
    first_valid = prices.bfill().iloc[0]  # the first real price of each column
    return prices / first_valid * 100
