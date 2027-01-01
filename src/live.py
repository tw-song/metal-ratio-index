"""
live.py: a background "recorder" that keeps collecting the spot price.

A THREAD is a second line of work running inside the same program. While the dashboard
or API is busy answering you, this thread quietly loops forever:

    ask gold-api.com for the price → if it's new, remember it and save it → wait 10 s → repeat

gold-api.com itself publishes a new price about every 30 seconds, so checking every
10 seconds catches each new price within a few seconds without hammering the site.

Every reading is kept in memory (fast to read) and appended to data/live_ticks.csv
(so the history survives restarts). Readings older than 7 days are dropped.

If gold-api.com doesn't answer for a metal, the price comes from Swissquote instead (backup).
Every 30 seconds the recorder also asks Swissquote on its own, as a CROSS-CHECK: if two
independent sources agree within a few hundredths of a percent, you can trust the price.
"""
from __future__ import annotations

import threading
import time

import pandas as pd

from src import data_sources, lookback

POLL_SECONDS = 10
CHECK_SECONDS = 30   # how often we ask the second source (Swissquote) for the cross-check
KEEP_DAYS = 7
TICKS_FILE = data_sources.DATA_DIR / "live_ticks.csv"
CHECK_FILE = data_sources.DATA_DIR / "check_ticks.csv"   # Swissquote readings, for the source comparison
COLUMNS = ["time", "metal", "price"]


def now_et() -> pd.Timestamp:
    """The current time in New York, without a time-zone label (matches the rest of the app)."""
    return pd.Timestamp.now(tz=data_sources.NY_TZ).tz_localize(None)


class Recorder:
    def __init__(self, ticks_file=TICKS_FILE, check_file=None):
        self.ticks_file = ticks_file
        # Swissquote's readings are saved next to the main ticks file, so tests can use a temp folder.
        self.check_file = check_file or ticks_file.with_name(CHECK_FILE.name)
        self._check_rows: list[tuple] = []   # (time, metal, price) from Swissquote, oldest first
        self._check_seen: set = set()
        self._lock = threading.Lock()  # stops two threads changing the list at the same moment
        self._rows: list[tuple] = []   # (time, metal, price), oldest first
        self._seen: set = set()        # (time, metal) pairs we already have
        self._thread: threading.Thread | None = None
        self.last_poll: pd.Timestamp | None = None
        self.last_error: str | None = None
        self.via: dict[str, str] = {}      # metal → which source gave its latest price
        self.check: dict[str, dict] = {}   # metal → Swissquote's latest price (the cross-check)
        self._last_check = 0.0
        self._load()
        self._load_checks()

    def _load(self):
        """Read saved ticks, drop old ones, and rewrite the trimmed file."""
        if not self.ticks_file.exists():
            return
        df = pd.read_csv(self.ticks_file, parse_dates=["time"])
        df = df[df["time"] >= now_et() - pd.Timedelta(days=KEEP_DAYS)]
        df = df.drop_duplicates(["time", "metal"]).sort_values("time")
        df.to_csv(self.ticks_file, index=False)
        for t, metal, price in df[COLUMNS].itertuples(index=False):
            self._add(t, metal, float(price))

    def _load_checks(self):
        """Read saved Swissquote readings (last 7 days), like _load does for the main ticks."""
        if not self.check_file.exists():
            return
        df = pd.read_csv(self.check_file, parse_dates=["time"])
        df = df[df["time"] >= now_et() - pd.Timedelta(days=KEEP_DAYS)].drop_duplicates(["time", "metal"])
        df = df.sort_values("time")
        df.to_csv(self.check_file, index=False)
        for t, metal, price in df[COLUMNS].itertuples(index=False):
            self._check_seen.add((t, metal))
            self._check_rows.append((t, metal, float(price)))

    def _add(self, t, metal, price) -> bool:
        if (t, metal) in self._seen:
            return False
        self._seen.add((t, metal))
        self._rows.append((t, metal, price))
        return True

    def poll_once(self) -> list[tuple]:
        """Fetch every metal's spot price once; keep and save the ones that are new."""
        live = data_sources.get_live_spot(data_sources.METALS)
        new = []
        with self._lock:
            for metal, info in live.items():
                if info and info.get("updated"):
                    self.via[metal] = info.get("via", "gold-api.com")
                    t = pd.Timestamp(info["updated"]).tz_convert(data_sources.NY_TZ).tz_localize(None)
                    if self._add(t, metal, info["price"]):
                        new.append((t, metal, info["price"]))
            self._rows.sort(key=lambda r: r[0])
            self.last_poll = now_et()
        if time.time() - self._last_check >= CHECK_SECONDS:
            self._last_check = time.time()
            fresh = {m: info for m, info in data_sources.get_swissquote_spot(data_sources.METALS).items() if info}
            saved = []
            with self._lock:
                self.check.update(fresh)
                for metal, info in fresh.items():
                    if not info.get("updated"):
                        continue
                    t = pd.Timestamp(info["updated"]).tz_convert(data_sources.NY_TZ).tz_localize(None)
                    if (t, metal) not in self._check_seen:
                        self._check_seen.add((t, metal))
                        self._check_rows.append((t, metal, info["price"]))
                        saved.append((t, metal, info["price"]))
            if saved:
                self.check_file.parent.mkdir(exist_ok=True)
                pd.DataFrame(saved, columns=COLUMNS).to_csv(
                    self.check_file, mode="a", header=not self.check_file.exists(), index=False)
        if new:
            self.ticks_file.parent.mkdir(exist_ok=True)
            pd.DataFrame(new, columns=COLUMNS).to_csv(
                self.ticks_file, mode="a", header=not self.ticks_file.exists(), index=False)
        return new

    def _loop(self):
        while True:
            try:
                self.poll_once()
                self.last_error = None
            except Exception as err:  # never let one bad answer kill the recorder
                self.last_error = str(err)
            time.sleep(POLL_SECONDS)

    def start(self):
        if self._thread is None or not self._thread.is_alive():
            # daemon=True: the thread stops automatically when the program exits
            self._thread = threading.Thread(target=self._loop, daemon=True, name="spot-recorder")
            self._thread.start()

    def check_ticks(self, metal: str | None = None) -> pd.DataFrame:
        """Saved Swissquote readings (the cross-check source), optionally for one metal."""
        with self._lock:
            df = pd.DataFrame(self._check_rows, columns=COLUMNS)
        return df[df["metal"] == metal] if metal else df

    def ticks(self, metals: list[str] | None = None, since: pd.Timestamp | None = None) -> pd.DataFrame:
        """Recorded readings, optionally only some metals and only after `since`."""
        with self._lock:
            df = pd.DataFrame(self._rows, columns=COLUMNS)
        if metals:
            df = df[df["metal"].isin(metals)]
        if since is not None:
            df = df[df["time"] > pd.Timestamp(since)]
        return df


# One shared recorder for the whole program (the dashboard and the API use the same one).
_recorder: Recorder | None = None
_recorder_lock = threading.Lock()


def get_recorder() -> Recorder:
    global _recorder
    with _recorder_lock:
        if _recorder is None:
            _recorder = Recorder()
            _recorder.start()
    return _recorder


# ------------------------------------------------------------------ the metals board
# For each metal: its latest price, and the same BUY/HOLD/SELL rule used for ratios,
# applied to the metal's own price: how many σ is today's price from its rolling average?
#   z < -threshold → BUY (unusually cheap)   z > +threshold → SELL (unusually expensive)
# The price source decides EVERYTHING on a card:
#   "futures" (metal price): live spot price from gold-api.com, average/σ from daily futures history
#   "etf"     (ETF shares):  latest 1-minute ETF price from Yahoo, average/σ from daily ETF history
_board_stats_cache: dict = {}
_etf_bars_cache: dict = {"at": 0.0, "bars": pd.DataFrame()}
_etf_hour_cache: dict = {"at": 0.0, "data": {}}
_futures_bars_cache: dict = {"at": 0.0, "bars": pd.DataFrame()}
ETF_OPEN_GAP = pd.Timedelta(minutes=5)  # newest bar younger than this → market is trading now


def _board_stats(window: int, source: str = "futures") -> dict:
    """Rolling mean and σ per metal, worked out at most once a minute (they only change daily)."""
    key = (window, source, int(time.time() // 60))
    if key not in _board_stats_cache:
        from src import stats  # imported here to keep live.py light for the recorder
        result = {}
        try:
            daily = data_sources.get_history(source)
        except data_sources.DataUnavailable:
            daily = pd.DataFrame()
        for metal in daily.columns:
            hist = daily[metal].dropna()
            rs = stats.rolling_stats(hist, window).dropna()
            if len(rs):
                result[metal] = {"mean": float(rs["mean"].iloc[-1]), "std": float(rs["std"].iloc[-1]),
                                 "last_close": float(hist.iloc[-1]), "close_date": str(hist.index[-1].date())}
        # "Then vs now" for the board's hover strip and drop-down (see src/lookback.py).
        if not daily.empty:
            try:
                then_now = lookback.lookbacks(daily, _minute_bars(source))
            except Exception:
                then_now = {}
            for metal, info in then_now.items():
                if metal in result:
                    result[metal]["lookback"] = _lookback_json(info)
        for old in [k for k in _board_stats_cache if k[2] != key[2]]:
            del _board_stats_cache[old]  # forget last minute's numbers
        _board_stats_cache[key] = result
    return _board_stats_cache[key]


def _etf_bars() -> pd.DataFrame:
    """The ETFs' 1-minute bars, downloaded at most once a minute (shared by the price and the 1h arrow)."""
    if time.time() - _etf_bars_cache["at"] > 60:
        try:
            bars = data_sources.get_intraday("etf")
        except Exception:
            bars = _etf_bars_cache["bars"]  # keep the last good copy if Yahoo fails
        _etf_bars_cache.update(at=time.time(), bars=bars)
    return _etf_bars_cache["bars"]


def etf_hour_change(bars: pd.DataFrame, now: pd.Timestamp) -> dict:
    """Each ETF's % change over the last hour of 1-minute bars.

    Why "the last hour of bars" and not "the last 60 minutes of the clock"? ETFs only
    trade 9:30-16:00 New York time. At night the clock-hour has no trades at all, so
    we use the last hour the market was open (e.g. 15:00 -> 16:00) and say so.
    """
    out = {}
    for metal in bars.columns:
        s = bars[metal].dropna()
        if s.empty:
            continue
        last_t, last = s.index[-1], float(s.iloc[-1])
        ref = s[s.index <= last_t - pd.Timedelta(hours=1)]
        if ref.empty or ref.iloc[-1] == 0:
            continue
        out[metal] = {"etf": data_sources.SOURCES["etf"]["tickers"].get(metal, metal),
                      "pct": last / float(ref.iloc[-1]) - 1,
                      "from": ref.index[-1].strftime("%Y-%m-%dT%H:%M"),
                      "to": last_t.strftime("%Y-%m-%dT%H:%M"),
                      "market_open": bool(now - last_t < ETF_OPEN_GAP)}
    return out


def _futures_bars() -> pd.DataFrame:
    """The futures' 1-minute bars, downloaded at most once a minute (for "24 hours ago")."""
    if time.time() - _futures_bars_cache["at"] > 60:
        try:
            bars = data_sources.get_intraday("futures")
        except Exception:
            bars = _futures_bars_cache["bars"]
        _futures_bars_cache.update(at=time.time(), bars=bars)
    return _futures_bars_cache["bars"]


def _minute_bars(source: str) -> pd.DataFrame:
    return _etf_bars() if source == "etf" else _futures_bars()


def _lookback_json(info: dict) -> dict:
    """lookback.lookbacks() output for one metal, with dates turned into text (JSON can't hold Timestamps)."""
    def when(t):
        return None if t is None else t.strftime("%Y-%m-%dT%H:%M")
    return {"now": info["now"], "now_time": when(info["now_time"]), "first": when(info["first"]),
            "rows": [{"label": r["label"], "price": r["price"], "change": r["change"],
                      "date": when(r["date"]), "minute": r["minute"], "target": when(r["target"])}
                     for r in info["rows"]]}


def _etf_hour_stats() -> dict:
    """etf_hour_change on the latest ETF minute bars, re-worked out at most once a minute."""
    if time.time() - _etf_hour_cache["at"] > 60:
        bars = _etf_bars()
        data = etf_hour_change(bars, now_et()) if not bars.empty else _etf_hour_cache["data"]
        _etf_hour_cache.update(at=time.time(), data=data)
    return _etf_hour_cache["data"]


def _latest_spot(metal: str, ticks: pd.DataFrame, now: pd.Timestamp) -> dict:
    """Newest gold-api.com spot reading for one metal, and its change over 24 h."""
    mine = ticks[ticks["metal"] == metal]
    if mine.empty:
        return {}
    t, price = mine["time"].iloc[-1], float(mine["price"].iloc[-1])
    out = {"price": price, "time": t.strftime("%Y-%m-%dT%H:%M:%S"),
           "age_s": max(0.0, (now - t).total_seconds()), "price_source": "live spot", "live": True}
    older = mine[mine["time"] <= t - pd.Timedelta(hours=24)]
    if len(older):
        out["change_24h"] = price / float(older["price"].iloc[-1]) - 1
    return out


def _latest_etf(metal: str, bars: pd.DataFrame, now: pd.Timestamp) -> dict:
    """Newest 1-minute ETF price for one metal, and its change over 24 h of bars."""
    if bars.empty or metal not in bars.columns or bars[metal].dropna().empty:
        return {}
    s = bars[metal].dropna()
    t, price = s.index[-1], float(s.iloc[-1])
    out = {"price": price, "time": t.strftime("%Y-%m-%dT%H:%M:%S"),
           "age_s": max(0.0, (now - t).total_seconds()), "price_source": "ETF 1-minute",
           "live": bool(now - t < ETF_OPEN_GAP)}  # "live" only while the market is open
    older = s[s.index <= t - pd.Timedelta(hours=24)]
    if len(older):
        out["change_24h"] = price / float(older.iloc[-1]) - 1
    return out


def cross_check(price: float, other: dict | None) -> dict | None:
    """Compare our price with the second source's.

    difference % = (our price − their price) ÷ their price × 100. Two good live sources
    usually agree within about 0.1%; much more than that means one of them is stale or wrong.
    """
    if not other or not other.get("price"):
        return None
    diff = price / other["price"] - 1
    return {"source": other.get("via", "Swissquote"), "price": other["price"], "bid": other.get("bid"),
            "ask": other.get("ask"), "updated": other.get("updated"), "diff_pct": diff * 100,
            "agree": abs(diff) <= 0.005}  # within 0.5%


def board_snapshot(window: int = 252, threshold: float = 1.0, source: str = "futures") -> dict:
    from src import stats
    now = now_et()
    per_metal = _board_stats(window, source)
    etf_hour = _etf_hour_stats()
    recorder = get_recorder()
    ticks = recorder.ticks() if source == "futures" else None
    bars = _etf_bars() if source == "etf" else None
    tickers = data_sources.SOURCES[source]["tickers"]
    rows = []
    for metal in data_sources.METALS:
        row = {"metal": metal, "ticker": tickers.get(metal), "unit": data_sources.SOURCES[source]["units"][metal],
               "price": None, "time": None, "age_s": None, "change_24h": None, "live": False,
               "price_source": None, "mean": None, "std": None, "z": None, "signal": "NO DATA",
               "etf_hour": etf_hour.get(metal), "lookback": None, "via": None, "check": None}
        row.update(_latest_spot(metal, ticks, now) if source == "futures" else _latest_etf(metal, bars, now))
        if source == "futures" and row["price"] is not None:
            row["via"] = recorder.via.get(metal, "gold-api.com")
            row["check"] = cross_check(row["price"], recorder.check.get(metal))
        s = per_metal.get(metal)
        if s:
            if row["price"] is None:  # no recent price: fall back to the last daily close
                row.update(price=s["last_close"], time=s["close_date"], price_source="last close")
            z = (row["price"] - s["mean"]) / s["std"] if s["std"] else None
            row.update(mean=s["mean"], std=s["std"], z=z, signal=stats.signal(z, threshold),
                       lookback=s.get("lookback"))
        rows.append(row)
    return {"server_time": now.strftime("%Y-%m-%dT%H:%M:%S"), "window": window,
            "threshold": threshold, "source": source, "metals": rows}


# ------------------------------------------------------------------ comparing the sources
def source_series(metal: str) -> dict:
    """One metal's prices from every source the app keeps (see src/source_compare.py)."""
    from src import source_compare
    return source_compare.gather(metal, get_recorder(), _futures_bars(), _etf_bars())


def compare_sources(metals: list[str] | None = None) -> dict:
    """How far apart the sources are for each metal, measured at the same moment."""
    from src import source_compare
    now = now_et()
    return {"server_time": now.strftime("%Y-%m-%dT%H:%M:%S"),
            "metals": [source_compare.compare_metal(m, source_series(m), now)
                       for m in (metals or data_sources.METALS)]}
