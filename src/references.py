"""
references.py: every place the dashboard's numbers come from, with a link to each.

Shown under the all-metals board, grouped by platform. The group that feeds the graphs for the
price source you picked is highlighted and marked "in use", but only while it's really answering: a source
that's down loses its highlight and says what isn't working.
Every link was opened and checked when this file was written (Dec 2026).
"""
from __future__ import annotations

from html import escape

from src import data_sources

GOLD_API_CODES = {"Gold": "XAU", "Silver": "XAG", "Platinum": "XPT", "Palladium": "XPD", "Copper": "HG"}
ETF_ISSUERS = {  # the fund company's own page, where we found a working one
    "GLD": "https://www.spdrgoldshares.com/",
    "SLV": "https://www.ishares.com/us/products/239855/ishares-silver-trust-fund",
    "CPER": "https://www.uscfinvestments.com/cper",
}


def yahoo(ticker: str) -> str:
    return f"https://finance.yahoo.com/quote/{ticker}/"


def groups(source: str) -> list[dict]:
    """The reference list as data: platform → what we use it for → links."""
    fut = data_sources.SOURCES["futures"]["tickers"]
    etf = data_sources.SOURCES["etf"]["tickers"]
    return [
        {"platform": "gold-api.com", "home": "https://gold-api.com",
         "used_for": "Live spot prices, checked every 10 s (the board and live window in Metal price mode)",
         "in_use": source == "futures", "feeds": {"gold-api": "live prices"},
         "links": [(f"{m} ({c})", f"https://api.gold-api.com/price/{c}") for m, c in GOLD_API_CODES.items()]},
        {"platform": "Swissquote", "home": "https://www.swissquote.com",
         "used_for": "Second live spot source (bid/ask from a Swiss bank): checked every 30 s to cross-check "
                     "gold-api.com, and used instead of it if gold-api.com doesn't answer. No copper.",
         "in_use": source == "futures", "feeds": {"swissquote": "live prices"},
         "links": [(f"{m} ({c}/USD)", data_sources.SWISSQUOTE_URL.format(c))
                   for m, c in data_sources.SWISSQUOTE_SYMBOLS.items()]},
        {"platform": "Yahoo Finance: futures", "home": "https://finance.yahoo.com",
         "used_for": "Daily price history and 1-minute prices for metal futures (about 10 min delayed)",
         "in_use": source == "futures", "feeds": {"futures_daily": "daily prices", "futures_minute": "1-minute prices"},
         "links": [(f"{m} ({t})", yahoo(t)) for m, t in fut.items()]},
        {"platform": "Yahoo Finance: ETFs", "home": "https://finance.yahoo.com",
         "used_for": "Daily history and 1-minute prices for metal ETFs (9:30 AM – 4:00 PM ET), "
                     "and the 1-hour arrow on the board",
         "in_use": True,  # the 1h ETF arrow is shown in both modes
         "feeds": {"etf_daily": "daily prices", "etf_minute": "1-minute prices"},
         "links": [(f"{m} ({t})", yahoo(t)) for m, t in etf.items()]},
        {"platform": "ETF fund companies", "home": None,
         "used_for": "What each fund holds and how it works (for reading, not downloaded)",
         "in_use": False,
         "links": [(t, url) for t, url in ETF_ISSUERS.items()]},
        {"platform": "yfinance (Python library)", "home": "https://github.com/ranaroussi/yfinance",
         "used_for": "The free tool our code uses to download the Yahoo Finance prices",
         "in_use": True, "any_feed": ["futures_daily", "futures_minute", "etf_daily", "etf_minute"],
         "links": [("GitHub page", "https://github.com/ranaroussi/yfinance")]},
        {"platform": "Methods", "home": None,
         "used_for": "Background on the maths behind the signal and forecast",
         "in_use": False,
         "links": [("Standard deviation (σ)", "https://en.wikipedia.org/wiki/Standard_deviation"),
                   ("z-score (standard score)", "https://en.wikipedia.org/wiki/Standard_score"),
                   ("EWMA volatility: RiskMetrics technical document (PDF)",
                    "https://www.msci.com/documents/10199/5915b101-4206-4ba0-aee2-3449d5c7e95a"),
                   ("Why price direction is hard to predict (random walk)",
                    "https://en.wikipedia.org/wiki/Random_walk_hypothesis")]},
    ]


def problem(group: dict) -> str | None:
    """What isn't working about a source right now, in words (None = all fine, or not tried yet)."""
    feeds = group.get("feeds", {})
    down = [what for feed, what in feeds.items() if data_sources.is_working(feed) is False]
    if down:
        return "not working" if len(down) == len(feeds) else f"{' and '.join(down)} not working"
    # The download tool counts as working while at least one of the downloads made with it works.
    tried = [data_sources.is_working(f) for f in group.get("any_feed", [])]
    tried = [t for t in tried if t is not None]
    return "not working" if tried and not any(tried) else None


def build_html(source: str) -> str:
    """The Sources box as HTML (styled like the rest of the page)."""
    rows = []
    for g in groups(source):
        name = escape(g["platform"])
        if g["home"]:
            name = f'<a href="{g["home"]}" target="_blank" rel="noopener">{name}</a>'
        bad = problem(g) if g["in_use"] else None
        on = g["in_use"] and not bad
        tag = ('<span class="ref-tag">in use</span>' if on
               else f'<span class="ref-tag off">{escape(bad)}</span>' if bad else "")
        links = " · ".join(f'<a href="{u}" target="_blank" rel="noopener">{escape(t)}</a>' for t, u in g["links"])
        rows.append(f'<div class="ref-row{" on" if on else ""}"><div class="ref-name">{name}{tag}</div>'
                    f'<div class="ref-body"><div class="ref-use">{escape(g["used_for"])}</div>'
                    f'<div class="ref-links">{links}</div></div></div>')
    return '<div class="ref-list">' + "".join(rows) + "</div>"
