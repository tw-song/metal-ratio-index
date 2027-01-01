"""
data_sources.py: where the prices come from.

Two kinds of data:
1. HISTORY (years of daily closing prices) from Yahoo Finance, through the yfinance library.
   You can pick one of two "sources":
     - futures: contracts that track the metal itself (closest free proxy for spot price)
     - etf:     share prices of funds that hold the metal (GLD, SLV, ...)
2. LIVE SPOT prices (right now) from gold-api.com, a free public price API.
   We use these as a cross-check: does Yahoo's last price roughly agree?
3. A SECOND live spot source, Swissquote (a Swiss bank's free public quote feed: bid and ask
   for gold, silver, platinum and palladium; no copper). Two jobs:
     - backup: if gold-api.com doesn't answer for a metal, we use Swissquote's price instead
     - cross-check: two independent sources that agree make a price trustworthy

Why save to CSV?  Downloading 25 years of prices takes a few seconds. We keep a copy
in data/ and reuse it for 15 minutes. This is faster for us and polite to the data provider.
"""
from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

# The data/ folder sits next to src/. Path(__file__) is "this file".
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CACHE_MAX_AGE_SECONDS = 15 * 60  # 15 minutes

METALS = ["Gold", "Silver", "Platinum", "Palladium", "Copper"]

# A dictionary of dictionaries: for each source, the ticker symbol of each metal.
SOURCES = {
    "futures": {
        "label": "Metal price (spot & futures)",
        "about": "Yahoo Finance front-month futures: GC=F, SI=F, PL=F, PA=F, HG=F.",
        "tickers": {"Gold": "GC=F", "Silver": "SI=F", "Platinum": "PL=F",
                    "Palladium": "PA=F", "Copper": "HG=F"},
        "units": {"Gold": "$/oz", "Silver": "$/oz", "Platinum": "$/oz",
                  "Palladium": "$/oz", "Copper": "$/lb"},
    },
    "etf": {
        "label": "ETF share price",
        "about": "Yahoo Finance ETF share prices: GLD, SLV, PPLT, PALL, CPER.",
        "tickers": {"Gold": "GLD", "Silver": "SLV", "Platinum": "PPLT",
                    "Palladium": "PALL", "Copper": "CPER"},
        "units": {m: "$/share" for m in METALS},
    },
}

LIVE_SYMBOLS = {"Gold": "XAU", "Silver": "XAG", "Platinum": "XPT",
                "Palladium": "XPD", "Copper": "HG"}
# Swissquote quotes metals against currencies, like XAU/USD. It has no copper.
SWISSQUOTE_SYMBOLS = {"Gold": "XAU", "Silver": "XAG", "Platinum": "XPT", "Palladium": "XPD"}
SWISSQUOTE_URL = "https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/{}/USD"
USER_AGENT = "metal-ratio-index (learning app)"


class DataUnavailable(Exception):
    """Raised when we can't get prices (no internet, site down, ...)."""


# ------------------------------------------------------------------ is each source working?
# Every download below reports whether it worked. The Sources box uses this to highlight only working sources.
HEALTH_GRACE_SECONDS = 120   # one missed answer isn't an outage: allow 2 minutes since the last good one
_health: dict[str, dict] = {}   # e.g. {"futures_minute": {"ok": False, "last_ok": None}}


def report(feed: str, ok: bool):
    """Remember how the latest download from `feed` went."""
    last_ok = time.time() if ok else _health.get(feed, {}).get("last_ok")
    _health[feed] = {"ok": ok, "last_ok": last_ok}


def is_working(feed: str) -> bool | None:
    """True = working, False = not answering, None = not tried yet."""
    h = _health.get(feed)
    if h is None:
        return None
    return h["ok"] or (h["last_ok"] is not None and time.time() - h["last_ok"] < HEALTH_GRACE_SECONDS)


def get_history(source: str) -> pd.DataFrame:
    """Daily closing prices for every metal in `source`.

    Returns a table (DataFrame): one row per date, one column per metal.
    """
    if source not in SOURCES:
        raise ValueError(f"Unknown source {source!r}. Choose from {list(SOURCES)}")

    cache = DATA_DIR / f"{source}_prices.csv"
    cache_is_fresh = cache.exists() and time.time() - cache.stat().st_mtime < CACHE_MAX_AGE_SECONDS
    if cache_is_fresh:
        return _read_cache(cache)

    try:
        prices = _download(source)
        report(f"{source}_daily", not prices.empty)
    except Exception as err:
        report(f"{source}_daily", False)
        # Old data is better than no data: fall back to the cache, even if it's stale.
        if cache.exists():
            return _read_cache(cache)
        raise DataUnavailable(f"Could not download {source} prices: {err}") from err

    DATA_DIR.mkdir(exist_ok=True)
    prices.to_csv(cache)
    return prices


def _read_cache(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, index_col=0, parse_dates=True)


def _clean(raw: pd.DataFrame, tickers: dict) -> pd.DataFrame:
    """Keep the Close column and rename tickers to metal names (GC=F → Gold)."""
    if raw is None or raw.empty:
        raise DataUnavailable("Yahoo Finance returned no data")
    close = raw["Close"]
    close = close.rename(columns={t: metal for metal, t in tickers.items()})
    close = close[[m for m in tickers if m in close.columns]]
    close.index = pd.to_datetime(close.index)
    return close.dropna(how="all")


def _download(source: str) -> pd.DataFrame:
    tickers = SOURCES[source]["tickers"]  # e.g. {"Gold": "GC=F", ...}
    raw = yf.download(list(tickers.values()), period="max", interval="1d",
                      auto_adjust=True, progress=False, threads=False)
    close = _clean(raw, tickers)
    if close.index.tz is not None:
        close.index = close.index.tz_localize(None)
    close.index.name = "Date"
    return close


# ------------------------------------------------------------------ intraday (minute) prices
# Daily closes are up to a day old. To keep the graphs current we also download
# 1-minute bars. Free futures data is delayed ~10 minutes by the exchange; ETFs
# only trade 9:30–16:00 New York time. Times are shown in New York time (ET).
NY_TZ = "America/New_York"
INTRADAY_MAX_AGE_SECONDS = 60   # a new 1-minute bar appears once a minute, so re-check every minute
_memory: dict = {}              # a tiny in-memory cache: {key: (time_saved, data)}


def _first_answer(tickers: dict, interval: str, requests_to_try: list[dict]) -> pd.DataFrame:
    """Ask Yahoo for the same prices in different ways, and use the first request that gets an answer.

    Why: Yahoo sometimes returns nothing for one time range while having the data all along. On 1 Jan 2027
    "the last 5 days" of futures came back empty, but "the last 7 days" had every minute.
    """
    problem: Exception = DataUnavailable("Yahoo Finance returned no data")
    for when in requests_to_try:
        try:
            bars = _clean(yf.download(list(tickers.values()), interval=interval, auto_adjust=True,
                                      progress=False, threads=False, **when), tickers)
            if not bars.empty:
                return bars
        except Exception as err:
            problem = err
    raise problem


def get_intraday(source: str, days: int = 5, interval: str = "1m") -> pd.DataFrame:
    """1-minute prices for the last few days (Yahoo allows up to 7 days of 1m bars)."""
    key = (source, days, interval)
    hit = _memory.get(key)
    if hit and time.time() - hit[0] < INTRADAY_MAX_AGE_SECONDS:
        return hit[1]
    tickers = SOURCES[source]["tickers"]
    try:
        bars = _first_answer(tickers, interval, [{"period": f"{days}d"}, {"period": "7d"}])
    except Exception:
        report(f"{source}_minute", False)
        raise
    report(f"{source}_minute", True)
    if bars.index.tz is None:
        bars.index = bars.index.tz_localize("UTC")
    bars.index = bars.index.tz_convert(NY_TZ).tz_localize(None)  # → plain New York time
    bars.index.name = "Time (ET)"
    _memory[key] = (time.time(), bars)
    return bars


HOURLY_MAX_AGE_DAYS = 729  # Yahoo only keeps hourly bars for about the last 2 years


def get_hourly(source: str, day) -> pd.DataFrame:
    """One price per hour for a single day (New York time), e.g. 1:00 AM, 2:00 AM, ...

    Futures trade almost around the clock (Sun-Fri, 18:00-17:00 ET), so you see nearly 24 hours.
    ETFs only trade 9:30-16:00 ET, so you see about 7 hours.
    """
    day = pd.Timestamp(day).normalize()
    if (pd.Timestamp.now().normalize() - day).days > HOURLY_MAX_AGE_DAYS:
        raise DataUnavailable("Yahoo only keeps hour-by-hour prices for about the last 2 years.")
    tickers = SOURCES[source]["tickers"]
    # Ask for a day either side: Yahoo works in UTC, and New York's day spans two UTC dates.
    # If that gets no answer, ask for a longer stretch up to today that includes the day.
    age = (pd.Timestamp.now().normalize() - day).days
    longer = next(p for p, reach in (("1mo", 25), ("3mo", 85), ("1y", 360), ("2y", 10_000)) if age <= reach)
    bars = _first_answer(tickers, "60m", [{"start": (day - pd.Timedelta(days=1)).date(),
                                           "end": (day + pd.Timedelta(days=2)).date()}, {"period": longer}])
    if bars.index.tz is None:
        bars.index = bars.index.tz_localize("UTC")
    bars.index = bars.index.tz_convert(NY_TZ).tz_localize(None)
    bars = bars[bars.index.normalize() == day].dropna(how="all")
    if bars.empty:
        raise DataUnavailable(f"No hourly prices for {day.date()} (weekend or holiday?).")
    bars.index.name = "Time (ET)"
    return bars


def merge_latest(daily: pd.DataFrame, intraday: pd.DataFrame) -> pd.DataFrame:
    """Put each metal's newest 1-minute price into today's row of the daily table.

    So the daily graphs, the ratio and the forecast all end at "now", not yesterday.
    """
    out = daily.copy()
    for metal in intraday.columns:
        s = intraday[metal].dropna()
        if len(s):
            out.loc[s.index[-1].normalize(), metal] = s.iloc[-1]  # adds the row if it's a new day
    return out.sort_index()


def get_prices_with_latest(source: str) -> pd.DataFrame:
    """Daily history + today's latest price. Falls back to plain daily if minute data fails."""
    daily = get_history(source)
    try:
        return merge_latest(daily, get_intraday(source))
    except Exception:
        return daily


# ------------------------------------------------------------------ live spot price
def _gold_api_price(metal: str) -> dict:
    resp = requests.get(f"https://api.gold-api.com/price/{LIVE_SYMBOLS[metal]}",
                        headers={"User-Agent": USER_AGENT}, timeout=8)
    resp.raise_for_status()
    data = resp.json()
    return {"price": float(data["price"]), "updated": data.get("updatedAt"), "via": "gold-api.com"}


def swissquote_price(metal: str) -> dict:
    """One metal's live price from Swissquote.

    Swissquote answers with a list of trading platforms, each with several "spread profiles"
    (price tiers for different customers). Each tier has a BID (what a buyer pays you) and an
    ASK (what a seller charges you). The fair "middle" price is (bid + ask) ÷ 2; we use the
    tier with the smallest gap between them, because it's closest to the true market price.
    """
    resp = requests.get(SWISSQUOTE_URL.format(SWISSQUOTE_SYMBOLS[metal]),
                        headers={"User-Agent": USER_AGENT}, timeout=8)
    resp.raise_for_status()
    feeds = resp.json()
    quotes = [(q["ask"] - q["bid"], q["bid"], q["ask"], f["ts"])
              for f in feeds for q in f.get("spreadProfilePrices", []) if q.get("bid") and q.get("ask")]
    if not quotes:
        raise DataUnavailable(f"Swissquote sent no {metal} quote")
    _, bid, ask, ts = min(quotes)  # the tightest bid/ask gap
    newest = max(f["ts"] for f in feeds)  # ts = milliseconds since 1 Jan 1970 (UTC)
    return {"price": (bid + ask) / 2, "bid": float(bid), "ask": float(ask), "via": "Swissquote",
            "updated": pd.Timestamp(newest, unit="ms", tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ")}


def get_swissquote_spot(metals: list[str]) -> dict[str, dict | None]:
    """Swissquote's live price for each metal it has (None for copper or on failure)."""
    out = {}
    for metal in metals:
        try:
            out[metal] = swissquote_price(metal) if metal in SWISSQUOTE_SYMBOLS else None
            if out[metal]:
                report("swissquote", True)
        except Exception:
            out[metal] = None
            report("swissquote", False)
    return out


def get_live_spot(metals: list[str]) -> dict[str, dict]:
    """The current spot price of each metal: gold-api.com first, Swissquote as the backup.

    Returns {"Gold": {"price": 3610.5, "updated": "2026-12-23T03:13:37Z", "via": "gold-api.com"}, ...}.
    If both sources fail for a metal, its entry is None: the app must keep working without it.
    (src/live.py calls this every 10 seconds and records the answers.)
    """
    result = {}
    for metal in metals:
        try:
            result[metal] = _gold_api_price(metal)
            report("gold-api", True)
        except Exception:
            result[metal] = None
            report("gold-api", False)
            if metal in SWISSQUOTE_SYMBOLS:  # backup source
                try:
                    result[metal] = swissquote_price(metal)
                except Exception:
                    pass
    return result
