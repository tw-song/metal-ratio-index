"""
source_compare.py: how far apart are the price sources, metal by metal?

The app gets each metal's price from up to four places:

    gold-api.com spot      the main live price            ($/oz, copper $/lb)   every ~30 s
    Swissquote spot (mid)  a Swiss bank's live quote      ($/oz, no copper)     checked every 30 s
    Yahoo futures          1-minute bars, ~10 min delayed ($/oz, copper $/lb)   once a minute
    Yahoo ETF              1-minute bars of a fund share  ($/share!)            market hours only

THE FAIRNESS RULE: compare prices from the SAME MOMENT.
Futures bars are ~10 minutes behind. Comparing a 10-minute-old futures price with this second's
spot price would mix "the sources disagree" with "the price moved in 10 minutes". So for every
source we take its newest price, then look up what gold-api.com said at (nearly) that same time.

THE MEASURES (all in %, so gold at $3,600 and silver at $41 can be compared):
    gap %          = (source price − gold-api price at the same moment) ÷ gold-api price × 100
    spread %       = biggest gap − smallest gap, counting gold-api itself as 0
                     "how far apart are ALL the sources for this metal?"
    24h change     = (price now − price 24 h earlier) ÷ price 24 h earlier × 100, for each source
    tracking gap   = a source's 24h change − gold-api's 24h change over the same 24 hours
                     (in percentage points). This is the only fair way to compare an ETF, whose
                     price is per share, not per ounce: does it move by the same %?
                     Until the app has recorded 24 hours of gold-api prices, the futures' 24h change
                     stands in as the yardstick (and the row says "vs futures").
"""
from __future__ import annotations

import pandas as pd

from src import data_sources

# How far apart two readings may be and still count as "the same moment".
SAME_MOMENT = pd.Timedelta(minutes=3)
# For a 24-hour-ago price we allow more slack: ETFs and futures pause, so "24 h ago" may be a gap.
DAY_AGO_SLACK = pd.Timedelta(minutes=45)
AGREE_PCT = 0.5   # gaps within ±0.5% count as "agree"

SOURCES = [  # (key, name shown, what it is)
    ("spot", "gold-api.com spot", "The main live price; every other source is measured against it."),
    ("swissquote", "Swissquote spot (mid)", "A Swiss bank's live quote: mid = (bid + ask) ÷ 2."),
    ("futures", "Yahoo futures (1-min)", "Futures contracts, delayed ~10 min. Usually a little ABOVE spot "
                                         "(contango: metal for later delivery costs storage and interest); BELOW "
                                         "spot (backwardation) means the metal is scarce right now."),
    ("etf", "Yahoo ETF (1-min)", "A fund share, priced per share (not per ounce), so only its % moves compare."),
]


def series_from_ticks(ticks: pd.DataFrame, metal: str) -> pd.Series:
    """Recorded readings (time, metal, price) → one time-indexed price series for one metal."""
    mine = ticks[ticks["metal"] == metal] if len(ticks) else ticks
    if mine is None or mine.empty:
        return pd.Series(dtype=float)
    s = pd.Series(mine["price"].astype(float).values, index=pd.DatetimeIndex(mine["time"]))
    return s[~s.index.duplicated(keep="last")].sort_index()


def series_from_bars(bars: pd.DataFrame, metal: str) -> pd.Series:
    if bars is None or bars.empty or metal not in bars.columns:
        return pd.Series(dtype=float)
    return bars[metal].dropna().astype(float).sort_index()


def value_near(s: pd.Series, t: pd.Timestamp, slack: pd.Timedelta = SAME_MOMENT) -> float | None:
    """The reading closest to time t, if one is within `slack`; otherwise None."""
    if s.empty:
        return None
    i = s.index.get_indexer([t], method="nearest")[0]
    return float(s.iloc[i]) if abs(s.index[i] - t) <= slack else None


def change_24h(s: pd.Series, t: pd.Timestamp) -> float | None:
    """% change from 24 hours before t to t (both read with value_near)."""
    now, then = value_near(s, t), value_near(s, t - pd.Timedelta(hours=24), DAY_AGO_SLACK)
    return None if now is None or not then else (now / then - 1) * 100


def compare_metal(metal: str, series: dict[str, pd.Series], now: pd.Timestamp) -> dict:
    """Every source's newest price for one metal, and how far it is from gold-api.com.

    `series` maps a source key (see SOURCES) to its price series. Returns the rows for a table
    plus the summary measures (spread, agree).
    """
    spot = series.get("spot", pd.Series(dtype=float))
    rows, gaps = [], []
    for key, name, about in SOURCES:
        s = series.get(key, pd.Series(dtype=float))
        unit = data_sources.SOURCES["etf" if key == "etf" else "futures"]["units"][metal]
        row = {"key": key, "source": name, "about": about, "unit": unit, "price": None, "time": None,
               "age_s": None, "ref_price": None, "gap": None, "gap_pct": None,
               "change_24h": None, "tracking_gap_pp": None, "tracking_vs": None}
        if s.empty:
            row["missing"] = ("Swissquote doesn't quote copper" if key == "swissquote" and metal == "Copper"
                              else "no prices yet")
            rows.append(row)
            continue
        t, price = s.index[-1], float(s.iloc[-1])
        row.update(price=price, time=t.strftime("%Y-%m-%dT%H:%M:%S"), age_s=max(0.0, (now - t).total_seconds()))
        row["change_24h"] = change_24h(s, t)
        ref_change, ref_name = change_24h(spot, t), "gold-api.com"
        if ref_change is None and key not in ("spot", "futures"):  # not 24 h of recordings yet
            ref_change, ref_name = change_24h(series.get("futures", pd.Series(dtype=float)), t), "futures"
        if key != "spot" and row["change_24h"] is not None and ref_change is not None:
            row.update(tracking_gap_pp=row["change_24h"] - ref_change, tracking_vs=ref_name)
        if row["change_24h"] is None and key in ("spot", "swissquote"):
            row["note_24h"] = f"needs 24 h of recordings (started {s.index[0]:%b %d %H:%M} ET)"
        if key == "spot":
            row.update(ref_price=price, gap=0.0, gap_pct=0.0)
            gaps.append(0.0)
        elif key != "etf":  # same units as spot, so the prices themselves can be compared
            ref = value_near(spot, t)
            if ref:
                row.update(ref_price=ref, gap=price - ref, gap_pct=(price / ref - 1) * 100)
                gaps.append(row["gap_pct"])
        rows.append(row)
    spread = (max(gaps) - min(gaps)) if len(gaps) > 1 else None
    live_gap = next((r["gap_pct"] for r in rows if r["key"] == "swissquote"), None)
    return {"metal": metal, "rows": rows, "spread_pct": spread,
            "spot_agree": None if live_gap is None else abs(live_gap) <= AGREE_PCT,
            "futures_premium_pct": next((r["gap_pct"] for r in rows if r["key"] == "futures"), None),
            "etf_tracking_gap_pp": next((r["tracking_gap_pp"] for r in rows if r["key"] == "etf"), None)}


def gap_history(series: dict[str, pd.Series], step: str = "5min") -> pd.DataFrame:
    """Gap % of Swissquote and of futures against gold-api.com over time, one point per `step`.

    Each source's readings are matched with the gold-api reading nearest in time (within
    SAME_MOMENT), then averaged into `step` buckets so the line is readable.
    """
    spot = series.get("spot", pd.Series(dtype=float))
    out = {}
    if spot.empty:
        return pd.DataFrame()
    right = spot.rename("ref").rename_axis("time").reset_index()
    for key, label in (("swissquote", "Swissquote"), ("futures", "Futures")):
        s = series.get(key, pd.Series(dtype=float))
        if s.empty:
            continue
        left = s.rename("price").rename_axis("time").reset_index()
        m = pd.merge_asof(left.sort_values("time"), right.sort_values("time"), on="time",
                          direction="nearest", tolerance=SAME_MOMENT).dropna()
        if m.empty:
            continue
        gap = (m["price"] / m["ref"] - 1) * 100
        out[label] = pd.Series(gap.values, index=m["time"]).resample(step).mean().dropna()
    return pd.DataFrame(out)


def gather(metal: str, recorder, futures_bars: pd.DataFrame, etf_bars: pd.DataFrame) -> dict[str, pd.Series]:
    """Collect one metal's price series from every source the app already keeps."""
    return {"spot": series_from_ticks(recorder.ticks([metal]), metal),
            "swissquote": series_from_ticks(recorder.check_ticks(metal), metal),
            "futures": series_from_bars(futures_bars, metal),
            "etf": series_from_bars(etf_bars, metal)}
