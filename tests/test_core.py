"""
Tests: small programs that check our math is right. Run them with:  pytest

We use made-up prices (no internet needed), so the tests give the same result every time.
"""
import math

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src import data_sources, forecast, lookback, ratios, stats


@pytest.fixture
def fake_prices():
    """600 weekdays of random-walk prices for all five metals."""
    rng = np.random.default_rng(42)
    dates = pd.bdate_range("2024-01-01", periods=600)
    start = {"Gold": 2000, "Silver": 25, "Platinum": 950, "Palladium": 1000, "Copper": 4}
    data = {m: p * np.exp(np.cumsum(rng.normal(0, 0.01, len(dates)))) for m, p in start.items()}
    return pd.DataFrame(data, index=dates)


def test_std_matches_hand_calculation():
    values = [2, 4, 4, 4, 5, 5, 7, 9]  # textbook example: average 5, σ = 2
    assert stats.population_std(values) == 2
    rs = stats.rolling_stats(pd.Series(values, dtype=float), window=8)
    assert rs["std"].iloc[-1] == pytest.approx(2)
    assert rs["z"].iloc[-1] == pytest.approx((9 - 5) / 2)


def test_signal_rule():
    assert stats.signal(-1.5) == "BUY"
    assert stats.signal(1.5) == "SELL"
    assert stats.signal(0.3) == "HOLD"
    assert stats.signal(float("nan")) == "NOT ENOUGH DATA"


def test_ratio_and_series(fake_prices):
    r = ratios.get_series(fake_prices, "gold/silver")
    assert r.iloc[0] == pytest.approx(fake_prices["Gold"].iloc[0] / fake_prices["Silver"].iloc[0])
    assert ratios.index_to_100(fake_prices).iloc[0].tolist() == pytest.approx([100] * 5)
    with pytest.raises(ValueError):
        ratios.get_series(fake_prices, "Unobtainium")


def test_sqrt_time_rule(fake_prices):
    s = fake_prices["Gold"]
    fc = forecast.forecast_sigma(s, s.index[-1], s.index[-1] + pd.Timedelta(days=28), "historical")
    assert fc.trading_days == 20
    assert fc.horizon_sigma == pytest.approx(fc.daily_sigma * math.sqrt(20))
    assert fc.daily_sigma == pytest.approx(0.01, rel=0.3)  # we generated 1% daily moves


def test_backtest_coverage_near_68_percent(fake_prices):
    _, summary = forecast.backtest(fake_prices["Gold"], horizon=10, model="ewma")
    assert 0.55 < summary["within_1sigma"] < 0.80


def test_api_forecast(fake_prices, monkeypatch):
    monkeypatch.setattr(data_sources, "get_history", lambda source: fake_prices)
    from api import app
    client = TestClient(app)
    res = client.get("/forecast", params={"series": "Gold/Silver", "x": "2025-06-02", "y": "2025-07-02"})
    assert res.status_code == 200
    body = res.json()
    assert body["horizon_sigma"] > 0 and body["actual_value"] is not None
    assert client.get("/signal").json()["signal"] in {"BUY", "SELL", "HOLD"}
    assert client.get("/forecast", params={"series": "Nope"}).status_code == 400


def test_recorder_keeps_only_new_readings(tmp_path, monkeypatch):
    from src import live
    # Freeze the clock: the recorder drops readings older than 7 days, so with the real
    # date this test would start failing a week after the made-up readings below.
    monkeypatch.setattr(live, "now_et", lambda: pd.Timestamp("2026-12-23 12:00"))
    readings = iter([
        {"Gold": {"price": 3600.0, "updated": "2026-12-23T03:00:00Z"}, "Silver": None},
        {"Gold": {"price": 3600.0, "updated": "2026-12-23T03:00:00Z"}, "Silver": None},  # same reading again
        {"Gold": {"price": 3601.5, "updated": "2026-12-23T03:00:30Z"}, "Silver": None},
    ])
    monkeypatch.setattr(data_sources, "get_live_spot", lambda metals: next(readings))
    monkeypatch.setattr(data_sources, "get_swissquote_spot",   # the cross-check source, kept offline
                        lambda metals: {"Gold": {"price": 3601.0, "via": "Swissquote"}, "Copper": None})
    rec = live.Recorder(ticks_file=tmp_path / "ticks.csv")
    assert len(rec.poll_once()) == 1
    assert rec.check == {"Gold": {"price": 3601.0, "via": "Swissquote"}}   # metals it lacks are left out
    assert len(rec.poll_once()) == 0   # duplicates are ignored
    assert len(rec.poll_once()) == 1
    assert rec.ticks(["Gold"])["price"].tolist() == [3600.0, 3601.5]
    assert len(pd.read_csv(tmp_path / "ticks.csv")) == 2   # saved to disk
    assert len(live.Recorder(ticks_file=tmp_path / "ticks.csv").ticks()) == 2  # survives a restart


def test_live_endpoints(fake_prices, monkeypatch):
    from src import live
    bars = fake_prices.iloc[-120:].copy()
    bars.index = pd.date_range("2026-12-22 10:00", periods=120, freq="min")
    monkeypatch.setattr(data_sources, "get_intraday", lambda source, days=5, interval="1m": bars)

    class FakeRecorder:
        def ticks(self, metals=None, since=None):
            return pd.DataFrame({"time": [pd.Timestamp("2026-12-22 11:00")], "metal": ["Gold"], "price": [3600.0]})
    monkeypatch.setattr(live, "get_recorder", lambda: FakeRecorder())
    from api import app
    client = TestClient(app)
    spot = client.get("/live/spot", params={"metals": "Gold"}).json()
    assert spot["ticks"] == [{"t": "2026-12-22T11:00:00", "metal": "Gold", "price": 3600.0}]
    res = client.get("/live/bars", params={"metals": "Gold,Silver", "since": "2026-12-22T11:49:00"}).json()
    assert len(res["times"]) == 10 and set(res["series"]) == {"Gold", "Silver"}   # only bars after `since`
    assert client.get("/live/spot", params={"metals": "Unobtainium"}).status_code == 400


def test_board_signals(fake_prices, monkeypatch):
    """Each metal's live price is compared with its own rolling average: cheap → BUY, dear → SELL."""
    from src import live
    monkeypatch.setattr(data_sources, "get_history", lambda source: fake_prices)
    live._board_stats_cache.clear()
    mean = fake_prices["Gold"].iloc[-20:].mean()
    std = fake_prices["Gold"].iloc[-20:].std(ddof=0)
    now = live.now_et()

    class FakeRecorder:
        via = {"Silver": "Swissquote"}   # Silver's price came from the backup source
        check = {"Gold": {"price": mean - 2 * std, "via": "Swissquote"}}

        def ticks(self, metals=None, since=None):
            return pd.DataFrame({"time": [now, now], "metal": ["Gold", "Silver"],
                                 "price": [mean - 2 * std, fake_prices["Silver"].iloc[-20:].mean()]})
    monkeypatch.setattr(live, "get_recorder", lambda: FakeRecorder())
    monkeypatch.setattr(live, "_minute_bars", lambda source: pd.DataFrame())   # stay offline
    rows = {r["metal"]: r for r in live.board_snapshot(window=20, threshold=1.0)["metals"]}
    assert rows["Gold"]["signal"] == "BUY" and rows["Gold"]["z"] == pytest.approx(-2)
    assert rows["Silver"]["signal"] == "HOLD"                    # right at its average
    assert rows["Copper"]["price_source"] == "last close"        # no live price → falls back to daily close
    assert rows["Gold"]["via"] == "gold-api.com" and rows["Silver"]["via"] == "Swissquote"
    assert rows["Gold"]["check"]["diff_pct"] == pytest.approx(0) and rows["Gold"]["check"]["agree"]
    assert rows["Silver"]["check"] is None                       # no cross-check price for Silver
    # Each card carries its "then vs now" rows for the hover strip and the drop-down menu.
    gold_then = {x["label"]: x for x in rows["Gold"]["lookback"]["rows"]}
    assert list(gold_then) == [label for label, _ in lookback.PERIODS]
    assert gold_then["20 years ago"]["price"] is None             # fake data only starts in 2024
    assert gold_then["30 days ago"]["change"] is not None


def test_etf_hour_change_open_and_closed():
    """The chip compares the newest ETF bar with the bar one hour before it."""
    import pandas as pd
    from src import live
    times = pd.date_range("2026-12-21 14:30", "2026-12-21 16:00", freq="1min")
    bars = pd.DataFrame({"Gold": 100.0, "Silver": 50.0}, index=times)
    bars.loc[times[-1], "Gold"] = 98.4    # GLD falls 1.6% in the last hour
    bars.loc[times[-1], "Silver"] = 50.5  # SLV rises 1%

    during = live.etf_hour_change(bars, now=times[-1] + pd.Timedelta(minutes=1))
    assert round(during["Gold"]["pct"], 4) == -0.016
    assert round(during["Silver"]["pct"], 4) == 0.01
    assert during["Gold"]["etf"] == "GLD" and during["Gold"]["from"].endswith("15:00")
    assert during["Gold"]["market_open"] is True

    at_night = live.etf_hour_change(bars, now=times[-1] + pd.Timedelta(hours=5))
    assert at_night["Gold"]["market_open"] is False  # same numbers, labelled "market closed"


def test_volatility_scenarios_order_and_lines():
    """Calm (low σ) lines sit inside today's lines, stormy (high σ) lines sit outside them."""
    import numpy as np
    import pandas as pd
    from src import forecast
    rng = np.random.default_rng(0)
    dates = pd.bdate_range("2020-01-01", periods=1500)
    # Volatility that changes over time: calm stretches and stormy stretches, ending in between.
    vol = np.where((np.arange(1500) // 250) % 2 == 0, 0.005, 0.02)
    vol[-60:] = 0.01
    series = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, vol))), index=dates)
    fc = forecast.forecast_sigma(series, dates[-1].date(), (dates[-1] + pd.Timedelta(days=30)).date(),
                                 "historical", 60)
    sc = forecast.volatility_scenarios(series, fc, "historical", 60)
    assert sc["low"]["daily_sigma"] < sc["current"]["daily_sigma"] < sc["high"]["daily_sigma"]
    assert sc["high"]["lo1"] < sc["current"]["lo1"] < sc["low"]["lo1"] < fc.anchor_value
    assert fc.anchor_value < sc["low"]["hi1"] < sc["current"]["hi1"] < sc["high"]["hi1"]
    lines = forecast.scenario_lines(fc, sc["high"]["daily_sigma"])
    assert lines["hi"].iloc[0] == fc.anchor_value                  # starts at today's value
    assert lines["hi"].is_monotonic_increasing and lines["lo"].is_monotonic_decreasing  # the cone widens


def test_board_etf_mode_uses_only_etf_prices(fake_prices, monkeypatch):
    """With source="etf" the card's price is the ETF's latest minute bar, never the spot price."""
    from src import live
    asked = []
    monkeypatch.setattr(data_sources, "get_history", lambda source: asked.append(source) or fake_prices)
    live._board_stats_cache.clear()
    now = live.now_et()
    old_bar = now - pd.Timedelta(hours=3)   # market closed: last trade 3 h ago
    bars = pd.DataFrame({"Gold": [fake_prices["Gold"].iloc[-1] * 0.999]}, index=[old_bar])
    monkeypatch.setattr(live, "_etf_bars", lambda: bars)
    monkeypatch.setattr(live, "_etf_hour_stats", lambda: {})

    class NoSpot:  # if ETF mode touched the spot recorder, this would blow up
        def ticks(self, *a, **k):
            raise AssertionError("ETF mode must not use spot prices")
    monkeypatch.setattr(live, "get_recorder", lambda: NoSpot())

    snap = live.board_snapshot(window=20, threshold=1.0, source="etf")
    rows = {r["metal"]: r for r in snap["metals"]}
    assert asked == ["etf"]                                     # averages from ETF history
    assert rows["Gold"]["price_source"] == "ETF 1-minute" and rows["Gold"]["ticker"] == "GLD"
    assert rows["Gold"]["live"] is False                         # 3-hour-old bar: not live
    assert rows["Silver"]["price_source"] == "last close"        # no ETF bar → daily close


def test_lookback_prices_and_changes():
    """Then-vs-now: right 'then' price (weekend -> last trading day), right %, 'no data' before the start."""
    days = pd.bdate_range("2020-01-01", "2026-12-22")             # weekdays only
    daily = pd.DataFrame({"Gold": np.arange(len(days), dtype=float) + 100,
                          "Fund": np.where(days >= "2023-01-02", 50.0, np.nan)}, index=days)
    minutes = pd.date_range("2026-12-21 09:30", "2026-12-22 16:00", freq="1min")
    intraday = pd.DataFrame({"Gold": np.linspace(200, 220, len(minutes))}, index=minutes)

    table = lookback.lookbacks(daily, intraday)
    gold = {r["label"]: r for r in table["Gold"]["rows"]}
    assert table["Gold"]["now"] == 220                           # newest minute bar beats the daily close
    # 24 hours before Tue 16:00 = Mon 16:00, read from the minute bars.
    assert gold["24 hours ago"]["date"] == pd.Timestamp("2026-12-21 16:00")
    then = gold["24 hours ago"]["price"]
    assert math.isclose(gold["24 hours ago"]["change"], (220 - then) / then * 100)
    # 30 days before Dec 22 = Sun Nov 22 -> the Friday before (Nov 20).
    assert gold["30 days ago"]["date"] == pd.Timestamp("2026-11-20")
    # The fund only starts in 2023: 5 years ago exists for gold but not for the fund.
    fund = {r["label"]: r for r in table["Fund"]["rows"]}
    assert gold["5 years ago"]["price"] is not None
    assert fund["5 years ago"]["price"] is None and fund["5 years ago"]["change"] is None
    assert lookback.change_pct(75, 50) == 50.0


def test_lookback_breakdown_steps(monkeypatch):
    """Clicking a then-vs-now card lists every step to now: by day, by month, by year; the sums add up."""
    days = pd.bdate_range("2004-01-01", "2026-12-22")
    gold = pd.Series(np.linspace(500, 3600, len(days)), index=days)
    minutes = pd.date_range("2026-12-21 08:00", "2026-12-22 16:00", freq="1min")
    minute = pd.Series(np.linspace(3500, 3620, len(minutes)), index=minutes)

    hours = lookback.breakdown(gold, minute, "24 hours ago")
    assert hours["step"] == "hour" and hours["rows"][0]["kind"] == "then" and hours["rows"][-1]["kind"] == "now"
    assert 24 <= len(hours["rows"]) <= 26                         # about one row per hour
    month = lookback.breakdown(gold, minute, "6 months ago")
    steps = [r for r in month["rows"] if r["kind"] == "step"]
    assert len(steps) == 6                                         # Jun, Jul, ..., Nov (Dec is "now")
    for r in steps:                                                # each is the month's last trading day
        same_month = gold[gold.index.to_period("M") == r["time"].to_period("M")]
        assert r["time"] == same_month.index[-1]
    years = lookback.breakdown(gold, None, "20 years ago")
    assert [r["time"].year for r in years["rows"] if r["kind"] == "step"] == list(range(2006, 2026))
    # change vs previous row and change to now are the same formula as the cards
    r1, r2 = years["rows"][1], years["rows"][2]
    assert math.isclose(r2["chg_prev"], (r2["price"] - r1["price"]) / r1["price"] * 100)
    assert math.isclose(years["rows"][0]["chg_now"], lookback.change_pct(years["now"], years["then"]))
    # a fund that started later: the list starts at its first price, with a note
    fund = gold[gold.index >= "2015-03-02"]
    assert "2015" in lookback.breakdown(fund, None, "20 years ago")["note"]

    # the API wraps it for the board's pop-up window
    import api
    from src import live
    monkeypatch.setattr(data_sources, "get_history", lambda source: pd.DataFrame({"Gold": gold}))
    monkeypatch.setattr(live, "_minute_bars", lambda source: pd.DataFrame({"Gold": minute}))
    client = TestClient(api.app)
    res = client.get("/live/history", params={"metal": "Gold", "period": "30 days ago"})
    assert res.status_code == 200 and res.json()["step"] == "day"
    assert client.get("/live/history", params={"metal": "Tin"}).status_code == 400


def test_swissquote_price_and_backup(monkeypatch):
    """Swissquote: mid price of the tightest bid/ask; used only when gold-api.com fails."""
    class Resp:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return self.data
    feed = [{"ts": 1798010655232, "spreadProfilePrices": [
                {"bid": 3600.0, "ask": 3604.0},            # gap 4
                {"bid": 3601.0, "ask": 3602.0}]},          # gap 1: the tightest, so this one is used
            {"ts": 1798010655000, "spreadProfilePrices": [{"bid": 3590.0, "ask": 3610.0}]}]

    def fake_get(url, **kw):
        if "gold-api" in url:
            raise ConnectionError("gold-api.com is down")
        return Resp(feed)
    monkeypatch.setattr(data_sources.requests, "get", fake_get)
    q = data_sources.swissquote_price("Gold")
    assert q["price"] == pytest.approx(3601.5) and (q["bid"], q["ask"]) == (3601.0, 3602.0)
    assert q["updated"] == "2026-12-23T07:24:15Z"              # newest ts, milliseconds → UTC time
    spot = data_sources.get_live_spot(["Gold", "Copper"])
    assert spot["Gold"]["via"] == "Swissquote"                  # backup kicked in
    assert spot["Copper"] is None                               # Swissquote has no copper
    assert data_sources.get_swissquote_spot(["Copper"]) == {"Copper": None}
    from src import live
    assert live.cross_check(3610.0, {"price": 3600.0})["diff_pct"] == pytest.approx(100 * 10 / 3600)
    assert live.cross_check(3610.0, None) is None


def test_source_compare_same_moment(monkeypatch):
    """Gaps are measured at the same moment, so a delayed source isn't blamed for the price moving."""
    from src import live, source_compare as sc
    now = pd.Timestamp("2026-12-23 03:00")
    t = pd.date_range(now - pd.Timedelta(hours=30), now, freq="30s")
    spot = pd.Series(3600 + (t - t[0]).total_seconds() / 60, index=t)      # rises $1 a minute
    fut_t = pd.date_range(t[0], now - pd.Timedelta(minutes=10), freq="min")  # futures: 10 min behind
    series = {"spot": spot,
              "swissquote": spot.iloc[-5:] * 1.001,                          # +0.1%
              "futures": spot.reindex(fut_t) * 1.004,                        # +0.4% premium
              "etf": spot.reindex(fut_t) / 10.8}                             # per share: moves the same %
    res = sc.compare_metal("Gold", series, now)
    rows = {r["key"]: r for r in res["rows"]}
    # Against the NEWEST spot price the futures would look ~0.7% too low; same-moment gives the true +0.4%.
    assert rows["futures"]["gap_pct"] == pytest.approx(0.4, abs=1e-6)
    assert rows["swissquote"]["gap_pct"] == pytest.approx(0.1, abs=1e-6)
    assert rows["etf"]["gap_pct"] is None                                    # $/share can't be compared with $/oz
    assert rows["etf"]["tracking_gap_pp"] == pytest.approx(0, abs=1e-9)      # …but its % move matches
    assert rows["etf"]["tracking_vs"] == "gold-api.com"
    assert res["spread_pct"] == pytest.approx(0.4, abs=1e-6)                 # 0.4 − 0 (gold-api itself)
    assert res["spot_agree"] is True
    # Copper: Swissquote has no copper, and the row says why.
    cu = sc.compare_metal("Copper", {"spot": spot / 700}, now)
    assert {r["key"]: r for r in cu["rows"]}["swissquote"]["missing"] == "Swissquote doesn't quote copper"
    assert cu["spot_agree"] is None and cu["spread_pct"] is None
    # Over time: one gap line per source, in 5-minute steps.
    gaps = sc.gap_history(series)
    assert set(gaps.columns) == {"Swissquote", "Futures"}
    assert gaps["Futures"].mean() == pytest.approx(0.4, abs=1e-6)

    # The API wraps the same numbers.
    monkeypatch.setattr(live, "source_series", lambda metal: series)
    from api import app
    client = TestClient(app)
    out = client.get("/live/compare", params={"metal": "Gold", "history": True}).json()
    assert out["metals"][0]["futures_premium_pct"] == pytest.approx(0.4, abs=1e-6)
    assert set(out["metals"][0]["gap_history"]["series"]) == {"Swissquote", "Futures"}
    assert client.get("/live/compare", params={"metal": "Unobtainium"}).status_code == 400


# ------------------------------------------------------------------ ready for the web
def test_theme_is_separate_for_each_visitor(monkeypatch):
    from streamlit.proto.NewSession_pb2 import CustomThemeConfig
    from src import visitor_theme
    monkeypatch.setattr(visitor_theme, "_choices",
                        {"visitor-a": {"mode": "light", "colors": {"background_color": "#f5f5f7"}}})
    a, b = CustomThemeConfig(background_color="#181818"), CustomThemeConfig(background_color="#181818")
    visitor_theme.paint(a, "visitor-a")
    visitor_theme.paint(b, "visitor-b")
    assert a.background_color == "#f5f5f7" and a.base == CustomThemeConfig.BaseTheme.LIGHT
    assert b.background_color == "#181818"      # the other visitor's page is untouched
    assert visitor_theme.install() and visitor_theme.install()   # this Streamlit version still has the hook


def test_live_feed_catches_up_after_a_pause():
    from src import live_feed
    now = pd.Timestamp("2026-12-23 12:00")
    ago = lambda **k: now - pd.Timedelta(**k)
    assert live_feed.since_time(None, now) == ago(minutes=15)
    assert live_feed.since_time(ago(seconds=5), now) == ago(minutes=15, seconds=5)
    assert live_feed.since_time(ago(hours=2), now) == ago(hours=2, minutes=15)   # laptop slept for 2 hours
    assert live_feed.since_time(ago(days=3), now) == ago(hours=24)               # never more than a day


def test_live_feed_box_is_safe_text():
    import html
    import json
    from src import live_feed
    data = {"note": "a < b & </div><script>", "x": float("nan")}
    out = live_feed.box("prices", data)
    assert "<script>" not in out and out.count("</div>") == 1
    inner = out[out.index(">") + 1:out.rindex("</div>")]
    assert json.loads(html.unescape(inner)) == {"note": data["note"], "x": None}


def test_sources_box_highlights_only_working_sources(monkeypatch):
    from src import references
    monkeypatch.setattr(data_sources, "_health", {})
    def row(name, source="futures"):
        html = references.build_html(source)
        return next(r for r in html.split('<div class="ref-row')[1:] if name in r)
    on = lambda r: r.startswith(' on"')
    for feed in ("gold-api", "swissquote", "futures_daily", "futures_minute", "etf_daily", "etf_minute"):
        data_sources.report(feed, True)
    assert on(row("Yahoo Finance: futures")) and on(row("gold-api.com</a>"))

    data_sources._health["futures_minute"] = {"ok": False, "last_ok": None}     # half of it is down
    assert not on(row("Yahoo Finance: futures"))
    assert "1-minute prices not working" in row("Yahoo Finance: futures")
    assert on(row("Yahoo Finance: ETFs")) and on(row("yfinance (Python library)"))

    for feed in ("futures_daily", "etf_daily", "etf_minute"):                   # all of Yahoo is down
        data_sources._health[feed] = {"ok": False, "last_ok": None}
    assert not on(row("yfinance (Python library)"))
    data_sources.report("gold-api", False)      # one missed answer, seconds after a good one: still working
    assert on(row("gold-api.com</a>"))


def test_yahoo_is_asked_again_when_one_range_is_empty(monkeypatch):
    """Yahoo's 5-day answer can be empty while the 7-day one has everything (1 Jan 2027)."""
    asked = []
    def fake_download(tickers, **kw):
        asked.append(kw.get("period", "dates"))
        if kw.get("period") in (None, "5d"):
            return pd.DataFrame()
        idx = pd.date_range("2026-12-31 15:00", periods=3, freq="60min", tz="UTC")   # 10 AM to noon in New York
        return pd.DataFrame({("Close", t): [1.0, 2.0, 3.0] for t in tickers}, index=idx)
    monkeypatch.setattr(data_sources.yf, "download", fake_download)
    monkeypatch.setattr(data_sources, "_memory", {})
    monkeypatch.setattr(data_sources, "_health", {})
    bars = data_sources.get_intraday("futures")
    assert asked == ["5d", "7d"] and bars["Gold"].tolist() == [1.0, 2.0, 3.0]
    assert data_sources.is_working("futures_minute")
    monkeypatch.setattr(data_sources, "HOURLY_MAX_AGE_DAYS", 100_000)   # so this test never gets too old
    assert len(data_sources.get_hourly("futures", "2026-12-31")) == 3
    assert asked[2] == "dates" and len(asked) == 4
