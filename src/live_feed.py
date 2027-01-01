"""
live_feed.py: new prices for the board and live window, delivered through the page itself.

The board and live window are small web pages (frames) inside the dashboard. They used to ask our API at
http://127.0.0.1:8000 for new prices. But 127.0.0.1 means "this same computer", so that only worked when
the browser and the app were on the same computer. For a visitor to the public website, it would point to
THEIR computer, where there is no API.

Now app.py writes the newest prices into a hidden box on the page every few seconds, using the connection
Streamlit already has with each visitor. The frames read that box. It works the same everywhere.

The numbers come from the same functions as the API, so both always give the same answer.
"""
from __future__ import annotations

import html
import json
from typing import get_args

import pandas as pd
from fastapi import HTTPException

import api
from src import data_sources, live

OVERLAP = pd.Timedelta(minutes=15)   # always re-send the last 15 minutes; the frames skip what they already have


def since_time(last_push: pd.Timestamp | None, now: pd.Timestamp) -> pd.Timestamp:
    """How far back to send. Normally 15 minutes. After a pause (the laptop slept), back to before the
    pause, so the graphs get no gap; at most 24 hours."""
    start = min(last_push or now, now) - OVERLAP
    return max(start, now - pd.Timedelta(hours=24))


def prices(source: str, metals: list[str], window: int, threshold: float, since: pd.Timestamp) -> dict:
    """The newest board, spot readings and minute bars."""
    names = ",".join(metals)
    try:
        bars = api.live_bars(names, source, None)
        keep = [i for i, t in enumerate(bars["times"]) if pd.Timestamp(t) > _bars_since(bars, since)]
        bars = {"times": [bars["times"][i] for i in keep],
                "series": {m: [v[i] for i in keep] for m, v in bars["series"].items()}}
    except HTTPException:
        bars = None                  # minute data is a bonus: the rest still updates
    return {"board": live.board_snapshot(window, threshold, source),
            "spot": api.live_spot(names, since) if source == "futures" else None,
            "bars": bars}


def _bars_since(bars: dict, since: pd.Timestamp) -> pd.Timestamp:
    """Minute bars arrive ~10 minutes late, so count the overlap back from the newest bar instead of from now."""
    return min(since, pd.Timestamp(bars["times"][-1]) - OVERLAP) if bars["times"] else since


def histories(source: str) -> dict:
    """Every step-by-step list the board can open: {"Gold": {"30 days ago": {...}, ...}, ...}"""
    out: dict = {}
    for metal in data_sources.METALS:
        out[metal] = {}
        for period in get_args(api.Period):
            try:
                out[metal][period] = api.live_history(metal, source, period)
            except HTTPException as err:
                out[metal][period] = {"error": str(err.detail)}
    return out


def box(name: str, data: dict) -> str:
    """The hidden box: the data as text inside a <div>. html.escape keeps it text, never page code."""
    from src.live_panel import _clean
    text = json.dumps(_clean(data), separators=(",", ":"))
    return f'<div class="mri-feed-{name}">{html.escape(text, quote=False)}</div>'
