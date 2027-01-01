"""
lookback.py: "what did each metal cost back then, and how much has it changed since?"

For every metal we look up the price at six moments in the past (24 hours, 30 days, 6 months,
1 year, 5 years, 20 years ago) and compare it with the price now:

    change % = (price now − price then) ÷ price then × 100

So +100 % means the price doubled since then, −50 % means it halved.

Where each "then" price comes from:
  - 24 hours ago: the 1-minute bars (src/data_sources.get_intraday), so it's the price at that exact minute.
    If there are no minute bars (e.g. the download failed), we fall back to the previous daily close.
  - Everything older: the daily closes. If that day was a weekend or holiday, we use the last
    trading day before it (pandas calls this "as of").
  - If the date is before the data starts (e.g. the copper ETF only began in 2011), the answer is
    "no data", never a made-up number.
"""
from __future__ import annotations

import pandas as pd

# (label, how far back). DateOffset understands calendar months/years (Feb 29 etc. handled for us).
PERIODS = [
    ("24 hours ago", pd.Timedelta(hours=24)),
    ("30 days ago", pd.Timedelta(days=30)),
    ("6 months ago", pd.DateOffset(months=6)),
    ("1 year ago", pd.DateOffset(years=1)),
    ("5 years ago", pd.DateOffset(years=5)),
    ("20 years ago", pd.DateOffset(years=20)),
]


def change_pct(now: float, then: float) -> float:
    """Percent change from `then` to `now`. Example: then 50, now 75 → +50.0."""
    return (now - then) / then * 100


def latest(daily: pd.Series, intraday: pd.Series | None) -> tuple[float, pd.Timestamp] | None:
    """The newest price and its time: the last minute bar if we have one, else the last daily close."""
    candidates = []
    if intraday is not None and len(intraday.dropna()):
        s = intraday.dropna()
        candidates.append((s.index[-1], float(s.iloc[-1])))
    d = daily.dropna()
    if len(d):
        candidates.append((d.index[-1], float(d.iloc[-1])))
    if not candidates:
        return None
    when, price = max(candidates, key=lambda c: c[0])  # whichever is newer
    return price, when


def price_at(daily: pd.Series, intraday: pd.Series | None, when: pd.Timestamp) -> tuple[float, pd.Timestamp] | None:
    """The price at (or just before) the moment `when`. None if `when` is before the data starts."""
    if intraday is not None:
        s = intraday.dropna()
        if len(s) and s.index[0] <= when:           # the minute bars reach back far enough
            before = s[s.index <= when]
            return float(before.iloc[-1]), before.index[-1]
    d = daily.dropna()
    before = d[d.index <= when.normalize()]           # daily rows are dated at midnight
    if before.empty:
        return None
    return float(before.iloc[-1]), before.index[-1]


def lookbacks(daily: pd.DataFrame, intraday: pd.DataFrame | None = None) -> dict[str, dict]:
    """For every metal column: the price now, and one entry per PERIOD.

    Returns {"Gold": {"now": 4290.1, "now_time": Timestamp,
                      "rows": [{"label": "24 hours ago", "price": 4301.2, "date": Timestamp,
                                "change": -0.26}, ...]}, ...}
    A row's price/date/change are None when that date is before the data starts.
    """
    out = {}
    for metal in daily.columns:
        minute = intraday[metal] if intraday is not None and metal in getattr(intraday, "columns", []) else None
        now = latest(daily[metal], minute)
        if now is None:
            continue
        now_price, now_time = now
        rows = []
        for label, back in PERIODS:
            target = now_time - back
            # 24 h back: use minute bars. Further back: daily closes only, and never today's row.
            hit = price_at(daily[metal], minute if label == "24 hours ago" else None, target)
            if hit is None:
                rows.append({"label": label, "price": None, "date": None, "minute": False, "change": None,
                             "target": target})
            else:
                price, date = hit
                from_minutes = label == "24 hours ago" and minute is not None and date in minute.dropna().index
                rows.append({"label": label, "price": price, "date": date, "minute": bool(from_minutes),
                             "change": change_pct(now_price, price), "target": target})
        first = daily[metal].first_valid_index()
        out[metal] = {"now": now_price, "now_time": now_time, "first": first, "rows": rows}
    return out


# ------------------------------------------------------------------ breakdown: the path from "then" to now
# Clicking a then-vs-now card opens a window that lists every step between that moment and now:
#   24 hours ago -> hour by hour    30 days ago -> day by day
#   6 months / 1 year ago -> month by month    5 / 20 years ago -> year by year
STEPS = {"24 hours ago": "hour", "30 days ago": "day", "6 months ago": "month",
         "1 year ago": "month", "5 years ago": "year", "20 years ago": "year"}


def _period_key(index: pd.DatetimeIndex, step: str):
    """Which hour / day / month / year each time belongs to (e.g. Jun 3 and Jun 30 -> "2026-06")."""
    if step == "hour":
        return index.floor("h")
    if step == "day":
        return index.normalize()
    return index.to_period("M" if step == "month" else "Y")


def _last_of_each(s: pd.Series, step: str) -> pd.Series:
    """Keep the last price of every hour / day / month / year (the "close" of that period)."""
    return s.groupby(_period_key(s.index, step)).tail(1)


def breakdown(daily: pd.Series, intraday: pd.Series | None, label: str) -> dict:
    """Every step from the then-vs-now card `label` up to now, oldest first.

    Each row: {"time", "price", "kind" ("then" / "step" / "now"),
               "chg_prev" (% vs the row before), "chg_now" (% from this row to now)}.
    """
    if label not in STEPS:
        raise ValueError(f"Unknown period {label!r}. Choose from {list(STEPS)}")
    step = STEPS[label]
    now = latest(daily, intraday)
    if now is None:
        raise ValueError("No prices")
    now_price, now_time = now
    target = now_time - dict(PERIODS)[label]
    minute = intraday.dropna() if intraday is not None else None
    use_minutes = step == "hour" and minute is not None and len(minute) and minute.index[0] <= target

    then = price_at(daily, minute if use_minutes else None, target)
    note = None
    if then is None:  # before the data starts: begin at the first price we have
        first = daily.dropna()
        then = (float(first.iloc[0]), first.index[0])
        note = f"The data only starts on {first.index[0]:%b %-d, %Y}, so the list starts there."
    then_price, then_time = then

    source = minute if use_minutes else daily.dropna()
    after = source[source.index > then_time]
    steps = _last_of_each(after, step) if len(after) else after
    # The "now" row stands for the current hour/day/month/year, so drop that period's own (unfinished) step.
    current = _period_key(pd.DatetimeIndex([now_time]), step)[0]
    steps = steps[_period_key(steps.index, step) != current] if len(steps) else steps
    points = [(then_time, then_price, "then")] + [(t, float(p), "step") for t, p in steps.items()]
    if now_time > points[-1][0]:
        points.append((now_time, now_price, "now"))
    else:  # the last step is the newest price
        points[-1] = (points[-1][0], points[-1][1], "now" if points[-1][2] == "step" else points[-1][2])

    rows, prev = [], None
    for t, p, kind in points:
        rows.append({"time": t, "price": p, "kind": kind,
                     "chg_prev": None if prev is None else change_pct(p, prev),
                     "chg_now": change_pct(now_price, p)})
        prev = p
    return {"label": label, "step": step, "now": now_price, "now_time": now_time,
            "then": then_price, "then_time": then_time, "note": note, "rows": rows}
