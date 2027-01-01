"""
api.py: a web API that predicts standard deviations.

An API lets OTHER programs (a phone app, a spreadsheet, another script) ask questions
over the web and get answers back as JSON (structured text).

Run it:      uvicorn api:app --reload
Try it:      http://127.0.0.1:8000/docs   ← FastAPI builds clickable docs for you
Example:     http://127.0.0.1:8000/forecast?series=Gold/Silver&x=2026-12-22&y=2027-01-22

It uses the same src/ functions as the dashboard, so both always give the same answer.
"""
from __future__ import annotations

import math
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Literal

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from src import data_sources, forecast, live, lookback, ratios, stats


@asynccontextmanager
async def lifespan(app):
    live.get_recorder()  # start recording spot prices as soon as the API starts
    yield


app = FastAPI(title="Metal Ratio Index API",
              description="Metal prices, ratios, z-score signals, σ forecasts and live prices.",
              lifespan=lifespan)

# CORS: browsers block a web page from calling a different address unless that address
# says it's allowed. The live panel runs inside the dashboard page, so we allow it here.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])

Source = Literal["futures", "etf"]
Model = Literal["ewma", "historical"]


def _clean(value):
    """JSON can't hold NaN, so turn NaN into null."""
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def _load(source: str, spec: str):
    try:
        prices = data_sources.get_prices_with_latest(source)  # daily history + today's latest price
        return ratios.get_series(prices, spec)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    except data_sources.DataUnavailable as err:
        raise HTTPException(status_code=503, detail=str(err))


@app.get("/")
def home():
    return {"message": "Metal Ratio Index API. See /docs for every endpoint.",
            "metals": data_sources.METALS, "sources": list(data_sources.SOURCES)}


@app.get("/series")
def series(series: str = Query("Gold/Silver", description="A metal like 'Gold' or a ratio like 'Gold/Silver'"),
           source: Source = "futures", start: date | None = None, end: date | None = None):
    """Daily values of a metal or ratio."""
    s = _load(source, series).loc[start:end]
    return {"series": s.name, "dates": [d.strftime("%Y-%m-%d") for d in s.index],
            "values": [_clean(float(v)) for v in s.values]}


@app.get("/signal")
def signal(series: str = "Gold/Silver", source: Source = "futures",
           window: int = Query(252, ge=5), threshold: float = Query(1.0, gt=0)):
    """Today's z-score and BUY / HOLD / SELL, using your 1σ rule."""
    rs = stats.rolling_stats(_load(source, series), window).dropna()
    if rs.empty:
        raise HTTPException(status_code=400, detail="Not enough data for that window.")
    last = rs.iloc[-1]
    return {"series": series, "date": str(rs.index[-1].date()), "value": float(last["value"]),
            "mean": float(last["mean"]), "std": float(last["std"]), "z": float(last["z"]),
            "signal": stats.signal(last["z"], threshold)}


@app.get("/forecast")
def predict(series: str = "Gold/Silver", source: Source = "futures",
            x: date | None = Query(None, description="Start date (default: last trading day)"),
            y: date | None = Query(None, description="End date (default: x + 30 days)"),
            model: Model = "ewma", lookback: int = Query(60, ge=5, le=1000)):
    """Predict the standard deviation of the move from date x to date y."""
    s = _load(source, series)
    x = x or s.index[-1].date()
    y = y or x + timedelta(days=30)
    try:
        return forecast.forecast_sigma(s, x, y, model, lookback).to_dict()
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@app.get("/backtest")
def backtest(series: str = "Gold/Silver", source: Source = "futures",
             horizon: int = Query(21, ge=1, le=504), model: Model = "ewma",
             lookback: int = Query(60, ge=5, le=1000), start: date | None = None):
    """How often reality landed inside the predicted ±1σ / ±2σ in the past."""
    _, summary = forecast.backtest(_load(source, series), horizon, model, lookback)
    return summary


# ------------------------------------------------------------------ live endpoints
TIME_FMT = "%Y-%m-%dT%H:%M:%S"


def _metal_list(metals: str) -> list[str]:
    lookup = {m.lower(): m for m in data_sources.METALS}
    chosen = [lookup.get(m.strip().lower()) for m in metals.split(",") if m.strip()]
    if not chosen or None in chosen:
        raise HTTPException(status_code=400, detail=f"Unknown metal in {metals!r}. Known: {data_sources.METALS}")
    return chosen


@app.get("/live/spot")
def live_spot(metals: str = "Gold,Silver",
              since: datetime | None = Query(None, description="Only readings after this time (ET)")):
    """Spot readings recorded by the background recorder (times in New York time)."""
    ticks = live.get_recorder().ticks(_metal_list(metals), since)
    return {"server_time": live.now_et().strftime(TIME_FMT),
            "ticks": [{"t": t.strftime(TIME_FMT), "metal": m, "price": float(p)}
                      for t, m, p in ticks.itertuples(index=False)]}


@app.get("/live/sources")
def live_sources():
    """Both live sources side by side for every metal: gold-api.com (main) vs Swissquote (cross-check).

    difference % = (main price − Swissquote price) ÷ Swissquote price × 100.
    """
    rec = live.get_recorder()
    ticks = rec.ticks()
    out = []
    for metal in data_sources.METALS:
        mine = ticks[ticks["metal"] == metal]
        main = None if mine.empty else {"price": float(mine["price"].iloc[-1]),
                                       "time": mine["time"].iloc[-1].strftime(TIME_FMT),
                                       "source": rec.via.get(metal, "gold-api.com")}
        check = live.cross_check(main["price"], rec.check.get(metal)) if main else None
        out.append({"metal": metal, "main": main, "check": check,
                    "swissquote_has_it": metal in data_sources.SWISSQUOTE_SYMBOLS})
    return {"server_time": live.now_et().strftime(TIME_FMT), "metals": out}


@app.get("/live/compare")
def live_compare(metal: str | None = Query(None, description="One metal, or leave empty for all five"),
                 history: bool = Query(False, description="Also return the gap % over time (5-minute steps)")):
    """Every source side by side for each metal, measured at the same moment (see src/source_compare.py).

    gap % = (source price − gold-api.com price at the same moment) ÷ gold-api.com price × 100
    spread % = biggest gap − smallest gap; tracking gap = ETF 24h % change − yardstick's 24h % change.
    """
    metals = _metal_list(metal) if metal else None
    res = live.compare_sources(metals)
    if history:
        from src import source_compare
        for m in res["metals"]:
            gaps = source_compare.gap_history(live.source_series(m["metal"]))
            m["gap_history"] = {"times": [t.strftime(TIME_FMT) for t in gaps.index],
                                "series": {c: [_clean(v) for v in gaps[c]] for c in gaps.columns}}
    return _clean(res)


@app.get("/live/bars")
def live_bars(metals: str = "Gold,Silver", source: Source = "futures",
              since: datetime | None = Query(None, description="Only bars after this time (ET)")):
    """1-minute bars (default: the last 24 hours), times in New York time."""
    try:
        bars = data_sources.get_intraday(source)
    except Exception as err:
        raise HTTPException(status_code=503, detail=f"Minute data unavailable: {err}")
    bars = bars[[m for m in _metal_list(metals) if m in bars.columns]].dropna(how="all")
    if since is not None:
        bars = bars[bars.index > pd.Timestamp(since)]
    elif len(bars):
        bars = bars[bars.index > bars.index[-1] - pd.Timedelta(days=1)]
    return {"times": [t.strftime(TIME_FMT) for t in bars.index],
            "series": {m: [_clean(float(v)) for v in bars[m]] for m in bars.columns}}


@app.get("/live/board")
def live_board(window: int = Query(252, ge=5, le=2000), threshold: float = Query(1.0, gt=0),
               source: Source = "futures"):
    """Every metal's latest live price and BUY/HOLD/SELL versus its own rolling average."""
    return live.board_snapshot(window, threshold, source)


Period = Literal["24 hours ago", "30 days ago", "6 months ago", "1 year ago", "5 years ago", "20 years ago"]


@app.get("/live/history")
def live_history(metal: str = Query("Gold", description="Gold, Silver, Platinum, Palladium or Copper"),
                 source: Source = "futures",
                 period: Period = Query("30 days ago", description="Which then-vs-now card was clicked")):
    """Every step from a then-vs-now card up to now: hour by hour (24 h), day by day (30 d),
    month by month (6 mo, 1 y) or year by year (5 y, 20 y). Used by the board's pop-up window."""
    if metal not in data_sources.METALS:
        raise HTTPException(400, f"Unknown metal {metal!r}. Choose from {data_sources.METALS}")
    try:
        daily = data_sources.get_history(source)
    except data_sources.DataUnavailable as err:
        raise HTTPException(503, str(err))
    bars = live._minute_bars(source)
    minute = bars[metal] if metal in getattr(bars, "columns", []) else None
    try:
        out = lookback.breakdown(daily[metal], minute, period)
    except ValueError as err:
        raise HTTPException(400, str(err))
    fmt = "%Y-%m-%dT%H:%M"
    out.update(now_time=out["now_time"].strftime(fmt), then_time=out["then_time"].strftime(fmt),
               metal=metal, source=source, unit=data_sources.SOURCES[source]["units"][metal],
               ticker=data_sources.SOURCES[source]["tickers"][metal])
    out["rows"] = [{**r, "time": r["time"].strftime(fmt), "minute": out["step"] == "hour"} for r in out["rows"]]
    return out
