"""
app.py: the dashboard you see in your browser.

Run it:   streamlit run app.py

How Streamlit works: every time you click or move a control, Streamlit re-runs this whole
file from top to bottom with the new values. So the code reads like a recipe:
"show a dropdown → read what's chosen → draw the chart for it".

Live prices: the LIVE PANEL at the top is a small web page with its own JavaScript.
Every few seconds this file puts the newest prices in a hidden box on the page; the panel reads them and
adds them to its charts in place, so the page never refreshes (see src/live_feed.py and src/live_panel.py).
The dashboard also starts the spot recorder, and the API for other programs, in the background.
"""
from __future__ import annotations

import base64
import socket
import threading
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import uvicorn

from src import data_sources, explain, forecast, live, live_feed, live_panel, ratios, references, source_compare, stats, visitor_theme

ICON_DIR = Path(__file__).resolve().parent / "assets" / "icons"
# page_icon = the picture in the browser tab: three ingots on a transparent background.
st.set_page_config(page_title="Metal Ratio Index", page_icon=str(ICON_DIR / "favicon.png"), layout="wide")

# One fixed color + marker shape per metal, so Gold looks the same on every chart.
# (The colors come from a palette tested for color-blind readers; the shapes are a
# second clue so you never have to rely on color alone.)
METAL_COLORS = {"Gold": "#257de0", "Silver": "#f47230", "Platinum": "#00b894",
                "Palladium": "#f2a600", "Copper": "#ee7fac"}
METAL_SYMBOLS = {"Gold": "circle", "Silver": "square", "Platinum": "diamond",
                 "Palladium": "triangle-up", "Copper": "x"}
RATIO_COLOR = "#257de0"
GOOD, CRITICAL, NEUTRAL = "#0aac23", "#dc3c3d", "rgba(128,128,128,0.6)"

# 1D and 5D use 1-minute bars; the rest use one price per day (today = latest price).
INTRADAY_SPANS = {"1D": 1, "5D": 5}
SPANS = {"1D": None, "5D": None, "1M": 30, "3M": 91, "6M": 182, "1Y": 365,
         "5Y": 1826, "10Y": 3652, "Max": None, "Custom": None}
MODE = "lines"  # every graph is drawn as lines (the old "Chart style" picker only swapped lines for dots)

# Colours and font copied from the Draftor site, so this page matches it.
# Two palettes: Draftor's dark one, and a light one in the style of the biography site.
FONT = 'ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif'
PALETTES = {
    "dark": dict(BG="#181818", CARD="#1f1f1f", NESTED="#262626", CHIP="#2a2a2a", TEXT="#e6e6e6", MUTED="#9a9a9a",
                 FOCUS="#4c8dff", BORDER="rgba(255,255,255,0.1)", BORDER_STRONG="#3a3a3a",
                 GRID="rgba(255,255,255,0.06)", ON="#1d2433", UP="#3ccf5a", DOWN="#ff6b6b"),
    "light": dict(BG="#f5f5f7", CARD="#ffffff", NESTED="#f0f0f2", CHIP="#e8e8ed", TEXT="#1d1d1f", MUTED="#6e6e73",
                  FOCUS="#2f6fe0", BORDER="rgba(0,0,0,0.1)", BORDER_STRONG="#d2d2d7",
                  GRID="rgba(0,0,0,0.07)", ON="#eaf1ff", UP="#0a7d1c", DOWN="#c62828"),
}


def apply_theme(mode: str):
    """Use this palette for Streamlit's own parts (sliders, dropdowns, buttons), for THIS visitor only.
    Streamlit sends the theme at the START of each run, so after changing it we start a new run.
    See src/visitor_theme.py."""
    pal = PALETTES[mode]
    visitor_theme.choose(mode, dict(background_color=pal["BG"], secondary_background_color=pal["NESTED"],
                                    text_color=pal["TEXT"], border_color=pal["BORDER_STRONG"],
                                    primary_color=pal["FOCUS"]))


# Which mode is this visitor in? Dark, unless the page's address ends in ?theme=light. The theme button
# writes that into the address, so your choice is still there after you reload the page.
visitor_theme.install()
if "theme" not in st.session_state:
    st.session_state.theme = "light" if st.query_params.get("theme") == "light" else "dark"
    if st.session_state.theme == "light":
        apply_theme("light")
        st.rerun()
THEME = st.session_state.theme
P = PALETTES[THEME]
BG, CARD, NESTED, CHIP = P["BG"], P["CARD"], P["NESTED"], P["CHIP"]
TEXT, MUTED, FOCUS = P["TEXT"], P["MUTED"], P["FOCUS"]
BORDER, BORDER_STRONG, GRID = P["BORDER"], P["BORDER_STRONG"], P["GRID"]
GRAPH_REFRESH_SECONDS = 30  # graphs below the live window re-calculate by themselves this often
FEED_SECONDS = 5            # how often new prices are sent to the board and the live window
HISTORY_SECONDS = 60        # how often the board's step-by-step lists are refreshed
API_HOST, API_PORT = "127.0.0.1", 8000


# ---------------------------------------------------------------- background API
@st.cache_resource  # runs once per server, not on every re-run
def start_api() -> str:
    """Start our FastAPI app in a background thread, so other programs on this computer can use it.
    (The page itself doesn't need it: see src/live_feed.py.)
    If something is already listening on the port (e.g. you ran uvicorn yourself), use that."""
    with socket.socket() as sock:
        if sock.connect_ex((API_HOST, API_PORT)) == 0:
            return "already running"
    from api import app as api_app
    server = uvicorn.Server(uvicorn.Config(api_app, host=API_HOST, port=API_PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True, name="api-server").start()
    return "started"


start_api()
live.get_recorder()  # make sure spot prices are being recorded


# ---------------------------------------------------------------- data loading
# @st.cache_data remembers the answer so a re-run doesn't re-download.
# ttl = "time to live": when it runs out, fresh data is fetched.
@st.cache_data(ttl=data_sources.CACHE_MAX_AGE_SECONDS, show_spinner="Downloading price history…")
def load_daily(source: str) -> pd.DataFrame:
    return data_sources.get_history(source)


@st.cache_data(ttl=data_sources.INTRADAY_MAX_AGE_SECONDS, show_spinner=False)
def load_intraday(source: str) -> pd.DataFrame:
    try:
        return data_sources.get_intraday(source, days=5)
    except Exception:
        return pd.DataFrame()  # minute data is a bonus: never let it break the app


@st.cache_data(ttl=6 * 3600, show_spinner="Checking the calm/stormy paths on past data…")
def path_check(source: str, series_name: str, horizon: int, model: str, lookback: int, as_of: str) -> dict:
    """forecast.path_accuracy, remembered for 6 hours (as_of makes it re-run on a new trading day)."""
    try:
        return forecast.path_accuracy(ratios.get_series(load_daily(source), series_name), horizon, model, lookback)
    except ValueError:
        return {"n": 0}


@st.cache_data(ttl=600, show_spinner="Loading hour-by-hour prices…")
def load_hourly(source: str, day) -> pd.DataFrame:
    return data_sources.get_hourly(source, day)


# ---------------------------------------------------------------- icons
# Simple flat SVG pictures in assets/icons/ (one ingot per metal, one icon per section).
# They're embedded as "data URIs": the picture's bytes written straight into the page.
@st.cache_data
def icon_uri(name: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode((ICON_DIR / f"{name}.svg").read_bytes()).decode()


def heading(icon: str, text: str, sub: str | None = None, help: str | None = None):
    """A window's title with a small picture in front of it, then a short grey description.
    Hover the (?) at the end of the description for the full explanation (`help`)."""
    st.html(f'<div class="win-title"><img src="{icon_uri(icon)}" alt=""><span>{text}</span></div>')
    if sub:
        st.caption(sub, help=help)


# ---------------------------------------------------------------- chart helpers
def add_halo(fig: go.Figure, x, y, i: int = 0, label: str = "Latest") -> go.Figure:
    """A green dot with a pulsing halo on the newest point of a line.
    The pulse is CSS (see the <style> block below): it finds traces whose uid starts with "halo"."""
    fig.add_trace(go.Scatter(x=[x], y=[y], mode="markers", uid=f"halo{i}", showlegend=False,
                             marker=dict(size=11, color=GOOD, line=dict(color="rgba(10,172,35,0.35)", width=8)),
                             hovertemplate=f"{label}: %{{y:,.3f}}<extra></extra>"))
    return fig


def clickable(mode: str, color: str, symbol: str = "circle", size: int = 5) -> dict:
    """Settings that let you click a line to pick a date.

    Plotly can only "select" dots (markers), not plain lines. So a "Lines" graph gets invisible
    dots on every point; the one you click becomes visible, which also marks the day you picked."""
    hidden = mode == "lines"
    return dict(mode="lines+markers" if hidden else mode,
                marker=dict(color=color, symbol=symbol, size=size, opacity=0 if hidden else 1,
                            line=dict(width=1, color="white")),
                selected=dict(marker=dict(opacity=1, size=11)),
                unselected=dict(marker=dict(opacity=0 if hidden else 1)))


def style(fig: go.Figure, y_title: str, height: int = 420) -> go.Figure:
    """Shared look: quiet grid, legend on top, one tooltip for all lines at a date.
    uirevision keeps your zoom when the chart refreshes."""
    fig.update_layout(height=height, hovermode="x unified", margin=dict(l=10, r=10, t=40, b=10),
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font=dict(color=MUTED)),
                      yaxis_title=y_title, uirevision="keep",
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(family=FONT, color=TEXT, size=12),
                      hoverlabel=dict(bgcolor=NESTED, bordercolor=BORDER_STRONG, font=dict(family=FONT, color=TEXT)))
    fig.update_xaxes(showgrid=False, color=MUTED, linecolor=BORDER_STRONG)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, color=MUTED)
    return fig


def curves_chart(df: pd.DataFrame, mode: str, y_title: str, fmt: str = ",.2f") -> go.Figure:
    fig = go.Figure()
    for metal in df.columns:
        s = df[metal].dropna()
        fig.add_trace(go.Scatter(
            x=s.index, y=s.values, name=metal, line=dict(color=METAL_COLORS[metal], width=2),
            hovertemplate=f"%{{y:{fmt}}}" + (" (100 = start)" if y_title.startswith("Index") else ""),
            **clickable(mode, METAL_COLORS[metal], METAL_SYMBOLS[metal], 8 if mode == "markers" else 5)))
    for i, metal in enumerate(df.columns):
        s = df[metal].dropna()
        if len(s):
            add_halo(fig, s.index[-1], s.iloc[-1], i, f"{metal} latest")
        # Label each line at its right end (only when there are few lines, to avoid clutter).
        if len(df.columns) <= 4 and len(s):
            fig.add_annotation(x=s.index[-1], y=s.iloc[-1], text=f" {metal}", showarrow=False,
                               xanchor="left", font=dict(size=12))
    return style(fig, y_title)


# ---------------------------------------------------------------- pop-up windows
# Tables and the hour-by-hour view open in a window over the page, like the Resume window on the
# biography site: the page dims, a rounded window opens with a title bar (red dot = close, green dot,
# centred title, Download on the right). It's Streamlit's st.dialog, restyled by the CSS further down.
#
# Why remember the open window in session_state? The graphs re-run every 30 s. A window opened during
# one run would vanish on the next unless that run opens it again, so each run re-opens whatever is in
# st.session_state.window, until you close it (close_window clears it).
TABLES: dict = {}  # tables drawn in this run, by key, so a window can show one


def open_window(spec: dict):
    st.session_state.window = spec


def close_window():
    """Called when you close a window (red dot, click outside, or Esc)."""
    st.session_state.window = None
    st.session_state.chart_gen = st.session_state.get("chart_gen", 0) + 1  # clears the clicked point
    st.session_state.pop("handled_day", None)


def window_body(spec: dict):
    """What goes inside the window."""
    if spec["kind"] == "table":
        t = TABLES.get(spec["key"])
        if t is None:
            st.info("This table isn't on the page any more (a control changed). Close and reopen it.")
            return
        st.download_button("Download", t["df"].to_csv().encode(), file_name=f"{spec['key'][4:]}.csv",
                           mime="text/csv", key="win_download", icon=":material/download:")
        st.dataframe(t["df"], width="stretch", height=min(38 * (len(t["df"]) + 1) + 4, 560),
                     column_config={c: st.column_config.NumberColumn(c, format=t["fmt"]) for c in t["df"].columns})
    else:
        day_view(spec["day"], spec["what"])


def show_window():
    spec = st.session_state.get("window")
    if not spec:
        return
    if spec["kind"] == "table":
        title = TABLES[spec["key"]]["title"] if spec["key"] in TABLES else "Table"
    else:
        title = f"Hour by hour · {spec['day']:%a %b %-d, %Y}"
    st.dialog(title, width="large", on_dismiss=close_window)(window_body)(spec)


def day_clicked(event, what: str):
    """A click on a graph opens that day's hour-by-hour window (once per new click)."""
    day = clicked_day(event)
    if day is not None and st.session_state.get("handled_day") != (what, day):
        st.session_state.handled_day = (what, day)
        open_window({"kind": "day", "what": what, "day": day})


def data_table(df: pd.DataFrame | pd.Series, label: str = "Show data table",
               columns: dict | None = None, index_name: str | None = None, fmt: str = "%.2f"):
    """A table in a fold-out box, newest first, with readable column headers.
    `columns` renames the computer-style names (e.g. "std") to words (e.g. "Standard deviation (σ)")."""
    df = df.to_frame() if isinstance(df, pd.Series) else df.copy()
    df = df.rename(columns=columns or {}).sort_index(ascending=False)
    idx = pd.DatetimeIndex(df.index)
    if (idx == idx.normalize()).all():          # daily: 2026-12-22 instead of 2026-12-22 00:00:00
        df.index, name = idx.strftime("%Y-%m-%d"), "Date"
    elif idx.normalize().nunique() == 1:        # one day: 1:00 AM, 2:00 AM, ...
        df.index, name = idx.strftime("%-I:%M %p"), "Time (ET)"
    else:                                       # several days of minutes
        df.index, name = idx.strftime("%Y-%m-%d %-I:%M %p"), "Time (ET)"
    df.index.name = index_name or name
    key = "tbl_" + "".join(ch for ch in label.lower() if ch.isalnum())
    TABLES[key] = {"title": label.replace("Show ", "").capitalize(), "df": df, "fmt": fmt}
    st.button(label.replace("Show", "Open"), key=key, icon=":material/table_view:",
              on_click=open_window, args=({"kind": "table", "key": key},))


def price_columns(cols) -> dict:
    """"Gold" → "Gold ($/oz)": the header says what the number is measured in."""
    return {m: f"{m} ({units[m]})" for m in cols if m in units}


def clicked_day(event):
    """The date of the point you clicked on a graph (or None if nothing is clicked)."""
    try:
        points = event.selection.points
    except AttributeError:
        return None
    for point in points:
        if point.get("x"):
            return pd.Timestamp(point["x"]).date()
    return None


def hour_chart(df: pd.DataFrame, y_title: str, fmt: str = ",.2f") -> go.Figure:
    """One line per column, with an x-axis label at every hourly price: 1:00 AM, 2:00 AM, ..."""
    fig = go.Figure()
    for col in df.columns:
        s = df[col].dropna()
        fig.add_trace(go.Scatter(x=s.index, y=s.values, name=col, mode="lines+markers",
                                 line=dict(color=METAL_COLORS.get(col, RATIO_COLOR), width=2),
                                 marker=dict(size=8, color=METAL_COLORS.get(col, RATIO_COLOR),
                                             symbol=METAL_SYMBOLS.get(col, "circle"), line=dict(width=1, color="white")),
                                 hovertemplate=f"%{{y:{fmt}}}"))
    style(fig, y_title, height=340)
    fig.update_xaxes(tickvals=list(df.index), ticktext=[f"{t:%-I:%M %p}" for t in df.index], tickangle=-45)
    fig.update_layout(uirevision=str(df.index[0]))  # reset the zoom when you pick another day
    return fig


def hourly_table(df: pd.DataFrame, fmt: str):
    """The hour-by-hour numbers, shown right inside the window, with a Download button."""
    out = df.copy()
    out.index = pd.DatetimeIndex(out.index).strftime("%-I:%M %p")
    out.index.name = "Time (ET)"
    st.download_button("Download", out.to_csv().encode(), file_name="hour_by_hour.csv", mime="text/csv",
                       key="win_download", icon=":material/download:")
    st.dataframe(out, width="stretch", column_config={c: st.column_config.NumberColumn(c, format=fmt) for c in out.columns})


def day_view(day, what: str):
    """Hour-by-hour prices for the day you clicked. what = "metals" or "ratio"."""
    if day is None:
        return
    if True:  # (kept as a block so the code below reads the same as before)
        st.caption(f"{day:%A, %B %-d, %Y}, New York time. Hover the (?) for what this shows and why you'd look.",
                   help=explain.hour_by_hour(source))
        try:
            bars = load_hourly(source, day)
        except data_sources.DataUnavailable as err:
            st.info(str(err))
            return
        except Exception:
            st.info("Couldn't download hour-by-hour prices right now. Try again in a minute.")
            return
        if what == "ratio":
            both = bars[[numerator, denominator]].dropna()
            if both.empty:
                st.info(f"No hourly prices for both {numerator} and {denominator} on this day.")
                return
            df = (both[numerator] / both[denominator]).rename(f"{ratio_name} ratio").to_frame()
            st.plotly_chart(hour_chart(df, f"{ratio_name} ratio", ",.3f"), width="stretch", key="ratio_day")
            hourly_table(df, "%.3f")
        else:
            chosen = [m for m in metals if m in bars.columns and bars[m].notna().any()]
            if not chosen:
                st.info("No hourly prices for these metals on this day.")
                return
            if len(chosen) == 1:
                st.plotly_chart(hour_chart(bars[chosen], units[chosen[0]]), width="stretch", key="metals_day")
            else:
                st.caption("Rescaled so every line starts at 100 at the day's first hour: 100.5 means up 0.5%.")
                st.plotly_chart(hour_chart(ratios.index_to_100(bars[chosen].dropna(how="all")), "Index (first hour = 100)"),
                                width="stretch", key="metals_day")
            hourly_table(bars[chosen].rename(columns=price_columns(chosen)), "%.2f")
        st.caption("Each point is the price at the start of that hour. "
                   + ("Futures trade almost around the clock (Sun 6 PM – Fri 5 PM ET)." if source == "futures"
                      else "ETFs only trade 9:30 AM – 4:00 PM ET."))


CLICK_HINT = ("Click any point on the graph to open that day hour by hour, in its own window. "
              "Useful for seeing what time of day a big move happened.")


def chart_key(name: str) -> str:
    """A graph's key changes after a window closes, which clears the clicked point (so you can click it again)."""
    return f"{name}_{st.session_state.get('chart_gen', 0)}"


def age_text(ts: pd.Timestamp) -> str:
    """'3 min ago' style text for a New-York-time timestamp."""
    now = pd.Timestamp.now(tz=data_sources.NY_TZ).tz_localize(None)
    minutes = max((now - ts).total_seconds() / 60, 0)
    if minutes < 1:
        return "under 1 min ago"
    if minutes < 120:
        return f"{minutes:.0f} min ago"
    return f"{minutes / 60:.1f} h ago"


# ---------------------------------------------------------------- page layout
# No sidebar: everything sits on one page in bordered "windows", styled like the Draftor site.
#
# The <style> block below sets the look. Notes:
# - Careful: never write anything that looks like an HTML tag (a "<" followed by a letter) inside it,
#   even in a comment. Streamlit's safety filter then deletes the whole block.
# - Sticky header: "position: sticky" goes on the box Streamlit wraps around the controls, because a
#   sticky element can only travel inside its parent, and that wrapper's parent is the whole tall page.
#   The top bar (st.container key="topbar") is sticky at the very top; the controls stick just under it.
# - Streamlit's own top bar (Deploy button, menu) is hidden; ours takes its place.
# - Smooth light/dark switch: colours fade over 0.4 s, Streamlit's "re-running" dimming is turned off,
#   and --mri-theme tells the board and live window (separate frames) which theme to switch to.
# - Windows: each st.container(key="win_...") gets the CSS class "st-key-win_...", styled as a card.
st.html(f"""<style>
:root {{ --mri-theme: {THEME}; }}
.stApp, .stApp *:not(iframe):not(.js-plotly-plot *) {{ transition: background-color 0.4s ease,
    border-color 0.4s ease, color 0.4s ease, fill 0.4s ease; }}
html.mri-vt .stApp, html.mri-vt .stApp * {{ transition: none !important; }}
::view-transition-old(root), ::view-transition-new(root) {{ animation-duration: 0.45s; animation-timing-function: ease; }}
[data-stale="true"] {{ opacity: 1 !important; }}
header[data-testid="stHeader"], .stAppHeader {{ display: none !important; }}
.st-key-feed, div:has(> .st-key-feed) {{ display: none !important; }}
.stMainBlockContainer {{ padding-top: 0 !important; }}
div:has(> .st-key-topbar) {{ position: sticky; top: 0; z-index: 1000; }}
.st-key-topbar {{ position: relative; height: 3.5rem !important; min-height: 3.5rem; background: {BG};
    box-shadow: 0 0 0 100vmax {BG}; clip-path: inset(0 -100vmax); }}
.st-key-topbar::after {{ content: ""; position: absolute; left: -100vmax; right: -100vmax; bottom: 0;
    height: 1px; background: {BORDER}; }}
div:has(> .st-key-controls) {{ position: sticky; top: 3.5rem; z-index: 999; }}
.st-key-controls {{
    background: {CARD}; border: 1px solid {BORDER} !important; border-radius: 12px !important;
    box-shadow: 0 10px 24px -10px rgba(0, 0, 0, 0.7);
    padding-top: 0.5rem !important; padding-bottom: 0.5rem !important; gap: 0.3rem !important;
}}
[class*="st-key-win_"] {{ background: {CARD}; border: 1px solid {BORDER} !important; border-radius: 12px !important; }}
[data-testid="stWidgetLabel"] p {{ font-size: 0.8rem; font-weight: 600; color: {MUTED}; }}
[data-testid="stSliderThumbValue"] {{ color: {TEXT} !important; font-weight: 700; font-size: 0.9rem; }}
[data-testid="stSliderTickBarMin"], [data-testid="stSliderTickBarMax"] {{ color: {MUTED} !important; }}
[data-testid="stMetric"] {{ background: {NESTED}; border: 1px solid rgba(255,255,255,0.06); border-radius: 10px; padding: 10px 12px; }}
[data-testid="stMetricLabel"] p {{ color: {MUTED}; font-size: 0.8rem; }}
[data-testid="stExpander"] details {{ background: {NESTED}; border-color: rgba(255,255,255,0.06) !important; border-radius: 10px !important; }}
h3 {{ font-size: 1.02rem !important; font-weight: 600 !important; letter-spacing: -0.01em; }}
.win-title {{ display: flex; align-items: center; gap: 0.55rem; margin: 0.1rem 0 -0.4rem; }}
.win-title img {{ width: 1.25rem; height: 1.25rem; }}
.win-title span {{ font-size: 1.05rem; font-weight: 600; color: {TEXT}; }}
.eyebrow {{ display: flex; align-items: center; gap: 0.5rem; color: {MUTED}; font-size: 0.78rem; font-weight: 600;
            letter-spacing: 0.12em; text-transform: uppercase; }}
.eyebrow img {{ width: 1.1rem; height: 1.1rem; }}
.page-title {{ font-size: 2rem; font-weight: 600; letter-spacing: -0.02em; color: {TEXT}; margin: 1.1rem 0 0.2rem; line-height: 1.15; }}
.page-sub {{ color: {MUTED}; font-size: 0.95rem; margin-bottom: 0.4rem; }}
.ref-list {{ display: flex; flex-direction: column; gap: 6px; }}
.ref-row {{ display: grid; grid-template-columns: 260px 1fr; gap: 14px; background: {NESTED};
            border: 1px solid rgba(255,255,255,0.06); border-radius: 10px; padding: 8px 12px; font-size: 0.85rem; }}
.ref-row.on {{ border-color: {FOCUS}80; background: {P["ON"]}; }}
.ref-name {{ font-weight: 600; color: {TEXT}; }}
.ref-name a, .ref-links a {{ color: {TEXT}; text-decoration: none; border-bottom: 1px solid {BORDER_STRONG}; }}
.ref-name a:hover, .ref-links a:hover {{ color: {FOCUS}; border-color: {FOCUS}; }}
.ref-tag {{ margin-left: 8px; font-size: 0.68rem; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase;
            color: {FOCUS}; border: 1px solid rgba(76,141,255,0.5); border-radius: 6px; padding: 1px 6px; }}
.ref-tag.off {{ display: table; margin: 5px 0 0; color: {MUTED}; border-color: {BORDER_STRONG}; }}  /* on its own line */
.ref-use {{ color: {MUTED}; margin-bottom: 2px; }}
.ref-links {{ line-height: 1.7; }}
/* About Me link (like Draftor's) and the light/dark button (like the biography site's). */
.about-me {{ display: inline-flex; align-items: center; gap: 6px; color: {TEXT} !important; font-weight: 600;
             font-size: 0.9rem; text-decoration: none; white-space: nowrap; line-height: 30px; }}
.about-me img {{ width: 16px; height: 16px; }}
.about-me:hover {{ color: {FOCUS} !important; }}
.st-key-theme_toggle button {{ width: 30px; height: 30px; min-height: 0; padding: 0; border: none; border-radius: 50%;
    background: url("{icon_uri("sun" if THEME == "light" else "moon")}") center / 22px no-repeat transparent; }}
.st-key-theme_toggle button:hover {{ background-color: {NESTED}; }}
.st-key-theme_toggle button p {{ display: none; }}
/* Pop-up windows, styled like the Resume window on the biography site. */
[data-testid="stDialog"] [role="dialog"] {{ position: relative; background: {CARD}; border: 1px solid {BORDER};
    border-radius: 20px; padding: 0 0 18px; overflow: hidden; box-shadow: 0 30px 80px rgba(0, 0, 0, 0.45); }}
[data-testid="stDialog"] [role="dialog"] > h2 {{ margin: 0; padding: 12px 120px; background: {NESTED};
    border-bottom: 1px solid {BORDER}; text-align: center; }}
[data-testid="stDialog"] [role="dialog"] > h2, [data-testid="stDialog"] [role="dialog"] > h2 > span {{ display: flex; justify-content: center; width: 100%; }}
[data-testid="stDialog"] [role="dialog"] > h2 p {{ font-size: 0.95rem !important; font-weight: 600; text-align: center; margin: 0; }}
[data-testid="stDialog"] [role="dialog"] > h2::before {{ content: ""; position: absolute; left: 42px; top: 17px;
    width: 13px; height: 13px; border-radius: 50%; background: #28c840; }}
[data-testid="stDialog"] button[aria-label="Close"] {{ position: absolute; left: 20px; top: 17px; z-index: 3;
    width: 13px; height: 13px; min-height: 0; padding: 0; border: none; border-radius: 50%; background: #ff5f57; }}
[data-testid="stDialog"] button[aria-label="Close"] svg {{ width: 9px; height: 9px; color: #6b0b05; opacity: 0; }}
[data-testid="stDialog"] button[aria-label="Close"]:hover svg {{ opacity: 1; }}
[data-testid="stDialog"] [role="dialog"] > div {{ padding: 14px 22px 0; }}
.st-key-win_download {{ position: absolute; top: 8px; right: 18px; z-index: 3; width: auto !important; }}
.st-key-win_download button {{ background: transparent; border: none; color: {TEXT}; font-weight: 600; min-height: 0; padding: 4px 6px; }}
.st-key-win_download button:hover {{ color: {FOCUS}; }}
/* Pulsing green halo on the newest point of every graph. Plotly gives each line's group the
   class "trace scatter trace" + the uid, so this finds the traces whose uid starts with "halo". */
@keyframes halo {{ 0% {{ stroke-width: 3px; stroke-opacity: 0.6; }} 100% {{ stroke-width: 20px; stroke-opacity: 0; }} }}
g[class*="tracehalo"] path.point {{ animation: halo 1.6s ease-out infinite; }}
</style>""")

# Top bar, like Draftor: the name on the left; "About Me" and the light/dark button on the right.
# It replaces Streamlit's own top bar (hidden in the CSS above) and stays at the top when you scroll.
with st.container(key="topbar", horizontal=True, vertical_alignment="center", gap="medium"):
    st.html(f'<div class="eyebrow"><img src="{icon_uri("logo")}" alt="">Metal Ratio Index</div>', width="stretch")
    # Same link and icon as Draftor's "About Me": opens the biography site in a new tab.
    st.html(f'<a class="about-me" href="https://tw-song.github.io/biography/#home" target="_blank" '
            f'rel="noopener noreferrer"><img src="{icon_uri("about")}" alt="">About Me</a>', width="content")
    # The biography site's theme button: a sun in light mode, a moon in dark mode (its icon is drawn by CSS above).
    if st.button(" ", key="theme_toggle", width="content",
                 help="Switch to dark mode" if THEME == "light" else "Switch to light mode"):
        st.session_state.theme = "light" if THEME == "dark" else "dark"
        st.query_params["theme"] = st.session_state.theme  # remembered in the address, for reloads
        apply_theme(st.session_state.theme)
        st.rerun()  # start a fresh run so the new colours are sent to the browser right away

st.html('<div class="page-title">What are metals worth right now?</div>'
        '<div class="page-sub">Live prices, ratios and a forecast of how far prices may move, for gold, silver, '
        'platinum, palladium and copper. That forecast uses σ (sigma, the standard deviation): how far a price '
        'usually strays from its average. Hover any (?) or (i) to see what a number means and why you\'d use it.</div>')

with st.container(border=True, key="controls"):
    # Row 1: what data to show
    r1a, r1b, r1c = st.columns([1.5, 2.2, 3.8], vertical_alignment="bottom")
    source = r1a.radio("Price source", list(data_sources.SOURCES), horizontal=True,
                       format_func=lambda k: data_sources.SOURCES[k]["label"],
                       help="**Metal price**: the metal itself (live spot price from gold-api.com, history from "
                            "futures contracts, which track the metal). **ETF share price**: shares of funds that hold "
                            "the metal (GLD, SLV, PPLT, PALL, CPER). Everything on the page follows this choice: "
                            "the board, the live window, every graph and the forecast.")
    try:
        daily_for_dates = load_daily(source)
    except data_sources.DataUnavailable as err:
        st.error(f"Couldn't load prices: {err}")
        st.stop()
    first_day = daily_for_dates.index[0].date()
    today = live.now_et().date()  # New York's date: a web server's own clock is usually set to UTC

    metals = r1b.multiselect("Metals", data_sources.METALS, default=["Gold", "Silver"],
                             help="The order you pick them in matters for the ratio: the first metal goes on top.")
    span = r1c.segmented_control("Date span", list(SPANS), default="1Y") or "1Y"
    mode = MODE

    # Row 2: the ratio (built from the metals you picked) and the signal settings
    r2a, r2c, r2d, r2e = st.columns([1.6, 1.5, 1.5, 1.6], vertical_alignment="bottom")
    # Every pair of the metals you picked, in the order you picked them: Gold, Silver → Gold/Silver.
    pairs = [(a, b) for i, a in enumerate(metals) for b in metals[i + 1:]]
    pair = r2a.selectbox("Ratio", pairs or [None], format_func=lambda p: f"{p[0]}/{p[1]}" if p else "Pick 2 metals",
                         disabled=len(pairs) < 2,
                         help="Built from the metals you picked: the first one you picked goes on top. "
                              "Pick Platinum, then Silver, and you get the Platinum/Silver ratio. "
                              "With 3 or more metals, choose which pair here.")
    numerator, denominator = pair if pair else (None, None)
    window = r2c.select_slider("Average over (trading days)", [20, 60, 120, 252, 504], value=252,
                               help="How many past trading days the average and σ use. σ (sigma, the standard "
                                    "deviation) = how far a price usually strays from its average. 252 trading days "
                                    "≈ 1 year. Shorter = reacts faster but is jumpier. **Why you'd change it:** think "
                                    "in years (patient swaps)? Use 252 or 504. Weeks? Use 20 or 60.")
    threshold = r2d.slider("BUY/SELL at ± σ", 0.5, 3.0, 1.0, 0.25,
                           help="How unusual a price must be to count as a signal, measured in σ (sigma, the "
                                "standard deviation: how far a price usually strays from its average). 1 = more than "
                                "1 σ from the average (happens about 1 day in 3). 2 = more than 2 σ (about 1 day in 20). "
                                "**Why you'd change it:** higher = fewer but stronger signals, if you only want to act "
                                "on rare bargains.")
    custom_range = None
    if span == "Custom":
        picked = r2e.date_input("Custom dates: from → to", value=(today - timedelta(days=365), today),
                                min_value=first_day, max_value=today)
        custom_range = (picked[0], picked[1]) if len(picked) == 2 else (picked[0], today)

ratio_name = f"{numerator}/{denominator}" if numerator else None
units = data_sources.SOURCES[source]["units"]
intraday_span = span in INTRADAY_SPANS


# ---------------------------------------------------------------- all-metals board
def stable_seed(name: str, key: tuple, build) -> dict:
    """The starting data for a self-updating frame, rebuilt only when `key` (the controls it depends on) changes.

    Why: if a frame's HTML is exactly the same as last run, the browser keeps the frame as it is. So switching
    light/dark (which re-runs the page) doesn't reload the board or the live window: they re-colour themselves
    instead. They keep fetching new prices on their own, so old starting data doesn't matter.
    """
    store = st.session_state.setdefault("frame_seeds", {})
    if name not in store or store[name][0] != key:
        store[name] = (key, build())
    return store[name][1]


# ---------------------------------------------------------------- live feed
# Two hidden boxes with the newest data, which the board and live window read (see src/live_feed.py).
# Each is a "fragment": Streamlit re-runs only that function on a timer. The keys say which settings the
# data belongs to, so a frame never mixes in numbers made with other settings.
board_key = f"{source}|{window}|{threshold}"
live_key_text = f"{source}|{','.join(metals)}|{numerator}/{denominator}|{window}|{threshold}"


@st.fragment(run_every=FEED_SECONDS)
def price_feed():
    now = live.now_et()
    since = live_feed.since_time(st.session_state.get("last_feed"), now)
    st.session_state.last_feed = now
    data = live_feed.prices(source, metals or ["Gold", "Silver"], window, threshold, since)
    st.html(live_feed.box("prices", {"sent": str(now), "board_key": board_key, "live_key": live_key_text, **data}))


@st.cache_data(ttl=HISTORY_SECONDS - 5, show_spinner=False)  # the same for everyone, so work it out once
def history_box(source: str) -> str:
    return live_feed.box("history", {"source": source, "metals": live_feed.histories(source)})


@st.fragment(run_every=HISTORY_SECONDS)
def history_feed():
    st.html(history_box(source))


with st.container(key="feed"):  # hidden by the CSS above
    price_feed()
    history_feed()

with st.container(border=True, key="win_board"):
    board_what = ("ETF share prices (1-minute, Yahoo Finance; they only change while the market is open)"
                  if source == "etf" else "live metal spot prices (gold-api.com every few seconds, cross-checked against Swissquote)")
    heading("board", "All metals: price and signal",
            f"Showing {board_what}. Signal = BUY when a price is more than {threshold:g}σ below its {window}-day "
            f"average, SELL when more than {threshold:g}σ above (σ, sigma = how far a price usually strays from its "
            f"average). Use it to spot which metal is a bargain today. Hover a card to see its price 24 hours to "
            f"20 years ago; click it to open its full then-vs-now menu.",
            help=explain.board() + "\n\n---\n\n**Then vs now (hover or click a card)**\n\n" + explain.lookback(source))
    st.iframe(live_panel.build_board_html(stable_seed("board", (window, threshold, source), lambda: {
        "key": board_key, "window": window, "threshold": threshold, "source": source,
        "icons": {m: icon_uri(m.lower()) for m in data_sources.METALS},
        "snapshot": live.board_snapshot(window, threshold, source),
    })), height="content")  # "content": the frame grows when a card's menu drops open

with st.container(border=True, key="win_sources"):
    heading("info", "Sources", "Where every number on this page comes from. Links open in a new tab; "
            "the highlighted rows feed the price source you picked and are working right now.")

    @st.fragment(run_every=GRAPH_REFRESH_SECONDS)  # re-checked by itself, so a source that fails loses its highlight
    def sources_box():
        st.html(references.build_html(source))

    sources_box()


def live_seed() -> dict:
    """Everything the live panel needs to draw its first frame."""
    chosen = metals or ["Gold", "Silver"]
    bar_metals = list(dict.fromkeys(chosen + ([numerator, denominator] if numerator else [])))
    bars = load_intraday(source)
    if not bars.empty:
        bars = bars[[m for m in bar_metals if m in bars.columns]].dropna(how="all")
        bars = bars[bars.index > bars.index[-1] - pd.Timedelta(days=1)]
    ticks = live.get_recorder().ticks(chosen, since=live.now_et() - pd.Timedelta(hours=24))
    fmt = "%Y-%m-%dT%H:%M:%S"
    mean = std = None
    try:
        if not numerator:
            raise ValueError("no ratio")
        intraday = load_intraday(source)
        daily = data_sources.merge_latest(load_daily(source), intraday) if not intraday.empty else load_daily(source)
        rs = stats.rolling_stats(ratios.compute_ratio(daily, numerator, denominator), window).dropna()
        if len(rs):
            mean, std = float(rs["mean"].iloc[-1]), float(rs["std"].iloc[-1])
    except ValueError:
        pass
    return {
        "key": live_key_text, "show_spot": source == "futures",
        "metals": chosen, "bar_metals": bar_metals, "source": source,
        "source_label": data_sources.SOURCES[source]["label"],
        "bars_note": ("Futures minute bars are delayed ~10 min by the exchange." if source == "futures"
                      else "ETFs only trade 9:30–16:00 ET, Mon–Fri."),
        "units": units, "colors": METAL_COLORS, "symbols": METAL_SYMBOLS,
        "bars": {"times": [t.strftime(fmt) for t in bars.index],
                 "series": {m: [None if pd.isna(v) else float(v) for v in bars[m]] for m in bars.columns}},
        "last_bar_time": bars.index[-1].strftime(fmt) if len(bars) else None,
        "ticks": [{"t": t.strftime(fmt), "metal": m, "price": float(p)} for t, m, p in ticks.itertuples(index=False)],
        "last_tick_time": ticks["time"].max().strftime(fmt) if len(ticks) else None,
        "first_tick_label": {m: g["time"].min().strftime("%H:%M") for m, g in ticks.groupby("metal")},
        "server_time": live.now_et().strftime(fmt),
        "ratio": {"num": numerator, "den": denominator, "mean": mean, "std": std,
                  "threshold": threshold, "window": window} if numerator else None,
        "tips": {
            "barsTip": live_panel.tip({
                "What it shows": f"Every 1-minute price over the last 24 hours ({data_sources.SOURCES[source]['label']}).",
                "Formula": "With several metals: index = price ÷ first price × 100, so all lines start at 100.",
                "Right now": f"{len(bars):,} one-minute prices on the graph",
                "Why it matters": "Daily graphs hide what happened during the day. This shows every move.",
                "Why you'd use it": "About to buy or sell today? See whether the price is jumping around right now "
                                    "(wait for it to settle) or calm, and what it did overnight.",
                "How to read it": "100.5 = up 0.5% since the start. The green dot is the newest price."}),
            "ratioTip": live_panel.tip({
                "What it shows": f"The {numerator}/{denominator} ratio minute by minute, against its normal range.",
                "Formula": f"ratio = {numerator} price ÷ {denominator} price; z = (ratio − average) ÷ σ",
                "Right now": (f"average = {mean:,.2f}, σ = {std:,.2f} (last {window} trading days). "
                              "σ (sigma, the standard deviation) = how far the ratio usually strays from its average.")
                             if mean else "–",
                "Why it matters": "It shows the moment the ratio crosses into the BUY or SELL zone.",
                "Why you'd use it": f"If you swap between {numerator} and {denominator}, this is the moment-to-moment view: "
                                    f"act when the line crosses a zone line, not on a normal wiggle.",
                "How to read it": "Above the red line = SELL zone, below the green line = BUY zone."}) if numerator else "",
            "spotTip": live_panel.tip({
                "What it shows": "Every spot price gold-api.com has published, as it arrives.",
                "Formula": "No maths: each reading is added to the line.",
                "Right now": f"{len(ticks):,} readings in the last 24 hours",
                "Why it matters": "Spot is the price for buying the metal right now, the freshest number here.",
                "Why you'd use it": "When you're about to buy coins or bars, dealers price them from spot: this "
                                    "tells you the fair starting point before their markup.",
                "How to read it": "With several metals the lines start at 100: 100.2 = up 0.2%."}),
        },
        "feed_seconds": FEED_SECONDS,
    }


# Built OUTSIDE the auto-refresh part, so it is only rebuilt when you change a control.
with st.container(border=True, key="win_live"):
    heading("live", "Live prices", "Streaming into the graphs as they arrive, with no page refresh. "
            + ("Metal price mode: 1-minute futures prices plus every gold-api.com spot reading."
               if source == "futures" else "ETF mode: 1-minute ETF prices only (no spot prices)."),
            help=explain.live_window(data_sources.SOURCES[source]["label"]))
    live_key = (source, tuple(metals), numerator, denominator, window, threshold)
    st.iframe(live_panel.build_html(stable_seed("live", live_key, live_seed)), height=830 if source == "futures" else 440)


# ---------------------------------------------------------------- compare the sources
def sources_window():
    """Every price source side by side, for each metal, measured at the same moment."""
    heading("info", "Compare sources: how far apart are the prices?",
            "Each metal's price from every source the app uses, measured against gold-api.com at the same "
            "moment. Small gaps mean you can trust the price; a big one means a source is lagging, or the "
            "market itself is unusual.",
            help="**gap %** = (source price − gold-api.com price at the same moment) ÷ gold-api.com price × 100.  \n"
                 "**spread %** = biggest gap − smallest gap (gold-api.com counts as 0): how far apart ALL the "
                 "sources are.  \n**tracking gap** = an ETF's 24-hour % change − the yardstick's 24-hour % change "
                 "over the same 24 hours. ETFs are priced per share, not per ounce, so only their % moves compare.  \n"
                 "**Why 'the same moment'?** Futures arrive ~10 minutes late. Comparing them with this second's "
                 "spot price would mix 'the sources disagree' with 'the price moved in 10 minutes'.")
    res = live.compare_sources()
    pct = lambda v: None if v is None else round(v, 3)
    summary = pd.DataFrame([{
        "Metal": m["metal"],
        "gold-api.com price": m["rows"][0]["price"],
        "Swissquote gap %": pct(m["rows"][1]["gap_pct"]),
        "Futures gap %": pct(m["futures_premium_pct"]),
        "ETF tracking gap (pts)": pct(m["etf_tracking_gap_pp"]),
        "Spread %": pct(m["spread_pct"]),
        "Spot sources": ("✓ agree" if m["spot_agree"] else "⚠ over 0.5% apart") if m["spot_agree"] is not None
                        else "only one spot source",
    } for m in res["metals"]]).set_index("Metal")
    num = lambda c, f: st.column_config.NumberColumn(c, format=f)
    st.dataframe(summary, width="stretch", column_config={
        "gold-api.com price": num("gold-api.com price", "localized"),
        "Swissquote gap %": num("Swissquote gap %", "%+.2f%%"),
        "Futures gap %": num("Futures gap %", "%+.2f%%"),
        "ETF tracking gap (pts)": num("ETF tracking gap (pts)", "%+.2f"),
        "Spread %": num("Spread %", "%.2f%%")})
    st.caption("Futures are usually a little **above** spot (contango: metal delivered later costs storage and "
               "interest); **below** spot (backwardation) means the metal is scarce right now. The two spot sources "
               "should agree within about 0.1%; thinly traded metals like palladium can drift further apart.")

    # One metal in detail: the metal you picked first, or Gold.
    pick = st.segmented_control("Metal in detail", data_sources.METALS, key="src_metal",
                                default=(metals or ["Gold"])[0]) or (metals or ["Gold"])[0]
    m = next(x for x in res["metals"] if x["metal"] == pick)
    detail = pd.DataFrame([{
        "Source": row["source"], "Price": row["price"], "Unit": row["unit"],
        "As of (ET)": row["time"].replace("T", " ") if row["time"] else row.get("missing", "–"),
        "Gap vs gold-api.com": row["gap"], "Gap %": pct(row["gap_pct"]),
        "24h change %": pct(row["change_24h"]),
        "Tracking gap (pts)": pct(row["tracking_gap_pp"]),
        "Notes": " · ".join(x for x in (
            row["about"],
            f"tracking gap measured vs {row['tracking_vs']}" if row["tracking_vs"] == "futures" else "",
            row.get("note_24h", "")) if x),
    } for row in m["rows"]]).set_index("Source")
    st.dataframe(detail, width="stretch", column_config={
        "Price": num("Price", "localized"), "Gap vs gold-api.com": num("Gap vs gold-api.com", "%+.4f"),
        "Gap %": num("Gap %", "%+.3f%%"), "24h change %": num("24h change %", "%+.2f%%"),
        "Tracking gap (pts)": num("Tracking gap (pts)", "%+.2f"),
        "Notes": st.column_config.TextColumn("Notes", width="large")})

    # The gaps over time: is a difference steady (a real premium) or a blip (one source lagging)?
    hist = source_compare.gap_history(live.source_series(pick))
    st.subheader(f"{pick}: gap from gold-api.com over time",
                 help="Each point is the average gap in a 5-minute slot. A line that sits steadily above 0 is a "
                      "real premium (normal for futures); a sudden spike means one source lagged for a moment. "
                      "The shaded band is ±0.5%, the 'agree' zone.")
    if hist.empty:
        st.info("Not enough readings yet to draw the gaps: they build up as the app records prices.")
        return
    dark = THEME != "light"
    colors = {"Swissquote": "#338ced" if dark else "#257de0", "Futures": "#e76624" if dark else "#f47230"}
    fig = go.Figure()
    fig.add_hrect(y0=-source_compare.AGREE_PCT, y1=source_compare.AGREE_PCT, fillcolor=NEUTRAL, opacity=0.12,
                  line_width=0)
    fig.add_hline(y=0, line=dict(color=NEUTRAL, width=1))
    for col in hist.columns:
        s = hist[col].dropna()
        fig.add_trace(go.Scatter(x=s.index, y=s.values, name=f"{col} − gold-api.com", mode="lines",
                                 line=dict(color=colors[col], width=2), hovertemplate="%{y:+.3f}%"))
        if len(s):  # name the line at its end, so you don't need to look at the legend
            fig.add_annotation(x=s.index[-1], y=s.iloc[-1], text=f" {col} {s.iloc[-1]:+.2f}%", showarrow=False,
                               xanchor="left", font=dict(size=12, color=TEXT))
    fig.update_layout(margin=dict(r=120))
    st.plotly_chart(style(fig, "gap from gold-api.com (%)", height=300), width="stretch", key="src_gap")
    data_table(hist, label="Show gap data", fmt="%+.3f")


# ---------------------------------------------------------------- the live part
def dashboard():
    """Everything below the title. Re-runs by itself every `refresh` seconds."""
    # Load inside this function, so every refresh gets the newest prices.
    intraday = load_intraday(source)
    prices = data_sources.merge_latest(load_daily(source), intraday) if not intraday.empty else load_daily(source)
    last_day = prices.index[-1].date()

    # Which dates to show.
    if intraday_span and not intraday.empty:
        bars_from = intraday.index[-1] - pd.Timedelta(days=INTRADAY_SPANS[span])
        start = end = None
        view = intraday[intraday.index > bars_from]
    else:
        if custom_range:
            start, end = custom_range
        elif span == "Max" or intraday_span:
            start, end = first_day, last_day
        else:
            start, end = max(first_day, last_day - timedelta(days=SPANS[span])), last_day
        view = prices.loc[pd.Timestamp(start):pd.Timestamp(end)]
    # Stats/forecast always need daily history; for 1D/5D, show the last year around them.
    d_start = pd.Timestamp(start) if start else pd.Timestamp(last_day - timedelta(days=365))
    d_end = pd.Timestamp(end) if end else pd.Timestamp(last_day)

    # ---- freshness line: how recent is the newest price?
    if not intraday.empty:
        newest = intraday.dropna(how="all").index[-1]
        fresh = f"Latest {data_sources.SOURCES[source]['label'].lower()}: **{newest:%b %d, %H:%M} ET** ({age_text(newest)})"
    else:
        fresh = f"Latest daily close: **{last_day}** (minute data unavailable)"
    note = ("Free futures data is delayed ~10 min by the exchange." if source == "futures"
            else "ETFs only trade 9:30–16:00 ET, Mon–Fri.")
    refreshed = f"graphs re-calculate by themselves every {GRAPH_REFRESH_SECONDS} s"
    st.caption(f"{fresh} · {note} · {refreshed} · page updated {live.now_et():%H:%M:%S} ET")

    # Three windows stacked on one page (instead of tabs).
    tab_compare = st.container(border=True, key="win_compare")
    tab_ratio = st.container(border=True, key="win_ratio")
    tab_forecast = st.container(border=True, key="win_forecast")
    tab_sources = st.container(border=True, key="win_srccompare")
    with tab_sources:  # filled first, because the forecast part can stop early (return)
        sources_window()

    # ------------------------------------------------------------ tab 1: compare
    with tab_compare:
        shown = view[[m for m in metals if m in view.columns]].dropna(how="all") if metals else pd.DataFrame()
        heading("compare", "Compare metals", f"How the metals you picked moved ({data_sources.SOURCES[source]['label']}).",
                help=explain.curves(max(len(metals), 1), span))
        when = f"last {span} · 1-minute bars (ET)" if intraday_span else f"{start} → {end} · today = latest price"
        if not metals:
            st.info("Pick at least one metal in Controls above.")
        elif shown.empty:
            st.info("No prices in this span (markets may be closed). Try a longer span.")
        elif len(metals) == 1:
            m = metals[0]
            st.subheader(f"{m} price ({units[m]})", help=explain.curves(1, span))
            st.caption(when)
            ev = st.plotly_chart(curves_chart(shown, mode, units[m]), width="stretch", key=chart_key("curves"),
                                 on_select="rerun", selection_mode="points")
            st.caption(CLICK_HINT)
            day_clicked(ev, "metals")
            data_table(shown, "Show price table", columns=price_columns(shown.columns))
        else:
            st.subheader("Curves: % change since the start (all start at 100)", help=explain.curves(len(metals), span))
            st.caption(f"{when}. Prices are rescaled to share one axis: 120 means up 20% since the first point.")
            ev = st.plotly_chart(curves_chart(ratios.index_to_100(shown), mode, "Index (start = 100)", ",.2f"),
                                 width="stretch", key=chart_key("curves"), on_select="rerun", selection_mode="points")
            st.caption(CLICK_HINT)
            day_clicked(ev, "metals")
            data_table(shown, "Show price table", columns=price_columns(shown.columns))

            st.subheader("Scatter: do two metals move together?", help=explain.scatter("metal X", "metal Y"))
            step = "minute" if intraday_span else "day"
            st.caption(f"Each dot is one {step}: how much metal X moved (left–right) and metal Y moved (up–down). "
                       "Dots along a rising line mean they move together.")
            s1, s2 = st.columns(2)
            mx = s1.selectbox("Metal X", metals, index=0, key="mx")
            my = s2.selectbox("Metal Y", metals, index=1, key="my")
            rets = np.log(shown[[mx, my]].dropna()).diff().dropna() * 100
            rets = rets[(rets[mx] != 0) | (rets[my] != 0)]
            if mx == my or len(rets) < 3:
                st.info("Pick two different metals (with overlapping dates).")
            else:
                slope, intercept = np.polyfit(rets[mx], rets[my], 1)
                r = rets[mx].corr(rets[my])
                fig = go.Figure(go.Scatter(
                    x=rets[mx], y=rets[my], mode="markers", name=f"{step.title()}s",
                    text=rets.index.strftime("%Y-%m-%d %H:%M" if intraday_span else "%Y-%m-%d"),
                    marker=dict(color=RATIO_COLOR, size=8, opacity=0.6, line=dict(width=1, color="white")),
                    hovertemplate="%{text}<br>" + mx + ": %{x:+.3f}%<br>" + my + ": %{y:+.3f}%<extra></extra>"))
                xs = np.linspace(rets[mx].min(), rets[mx].max(), 2)
                fig.add_trace(go.Scatter(x=xs, y=slope * xs + intercept, mode="lines", name="Trend line",
                                         line=dict(color=NEUTRAL, width=2, dash="dash"), hoverinfo="skip"))
                style(fig, f"{my} move per {step} (%)").update_layout(hovermode="closest",
                                                                      xaxis_title=f"{mx} move per {step} (%)")
                st.plotly_chart(fig, width="stretch", key="scatter")
                st.markdown(f"**Correlation r = {r:.2f}** (1 = always move together, 0 = unrelated, −1 = opposite). "
                            f"On average, when {mx} moves 1%, {my} moves **{slope:.2f}%**.",
                            help=explain.scatter(mx, my, r, slope, step))

    # ------------------------------------------------------------ tab 2: ratio
    with tab_ratio:
        if ratio_name is None:
            heading("ratio", "Ratio and signal", "A ratio needs two metals.")  # nothing to explain yet
            st.info("Pick a second metal in the controls above to see its ratio. The first metal you pick goes on top: "
                    "pick Platinum, then Silver, for the Platinum/Silver ratio.")
        else:
            # Computed on ALL history so the rolling window has data before the visible start.
            try:
                rs = stats.rolling_stats(ratios.compute_ratio(prices, numerator, denominator), window)
                valid = rs.dropna()
            except ValueError as err:
                st.warning(str(err))
                valid = pd.DataFrame()

            lv = valid.iloc[-1] if not valid.empty else {"value": None, "mean": None, "std": None}
            heading("ratio", f"Ratio and signal: {ratio_name}",
                    f"How many units of {denominator} one unit of {numerator} buys, and whether that's unusual.",
                    help=explain.ratio_chart(numerator, denominator, lv["value"], lv["mean"], lv["std"], threshold, window))
            st.subheader(f"{ratio_name} ratio · {window}-day average ± {threshold:g}σ",
                         help=explain.ratio_chart(numerator, denominator, lv["value"], lv["mean"], lv["std"], threshold, window))
            if valid.empty:
                st.info("No ratio to show: pick two different metals, or a shorter average window.")
            else:
                last = valid.iloc[-1]
                sig = stats.signal(last["z"], threshold)
                k1, k2, k3, k4, k5 = st.columns(5)
                k1.metric("Current ratio", f"{last['value']:,.2f}", help=explain.ratio_value(numerator, denominator, last["value"]))
                k2.metric("Average", f"{last['mean']:,.2f}", help=explain.average(window, last["mean"]))
                k3.metric("σ (std. dev.)", f"{last['std']:,.2f}", help=explain.sigma(window, last["std"]))
                k4.metric("z-score", f"{last['z']:+.2f}", help=explain.zscore(last["value"], last["mean"], last["std"], threshold))
                with k5:
                    st.caption("Signal", help=explain.signal(numerator, denominator, sig, threshold))
                    badge = {"BUY": ("green", ":material/trending_down:"), "SELL": ("red", ":material/trending_up:"),
                             "HOLD": ("gray", ":material/pause:")}.get(sig, ("gray", None))
                    st.badge(sig, color=badge[0], icon=badge[1])
                st.caption(f"Rule from your notes: z below −{threshold:g} → BUY, above +{threshold:g} → SELL. "
                           f"The ratio is {numerator} price ÷ {denominator} price. BUY: the ratio is unusually low, so "
                           f"{numerator} is cheap compared with {denominator}. SELL: the ratio is unusually high, so "
                           f"{numerator} is expensive compared with {denominator}.")

                if intraday_span and numerator in view.columns and denominator in view.columns:
                    # Minute-by-minute ratio against today's average and HOLD zone.
                    both = view[[numerator, denominator]].dropna()
                    live_ratio = both[numerator] / both[denominator]
                    upper = last["mean"] + threshold * last["std"]
                    lower = last["mean"] - threshold * last["std"]
                    fig = go.Figure(go.Scatter(x=live_ratio.index, y=live_ratio.values, name=ratio_name,
                                               line=dict(color=RATIO_COLOR, width=2), hovertemplate="%{y:,.3f}",
                                               **clickable(mode, RATIO_COLOR)))
                    fig.add_hline(y=last["mean"], line=dict(color=NEUTRAL, dash="dash"), annotation_text="Average")
                    fig.add_hline(y=upper, line=dict(color=CRITICAL, dash="dot"), annotation_text=f"▲ SELL above (+{threshold:g}σ)")
                    fig.add_hline(y=lower, line=dict(color=GOOD, dash="dot"), annotation_text=f"▼ BUY below (−{threshold:g}σ)")
                    st.caption(f"Last {span}, 1-minute bars, with the {window}-day average and signal lines.")
                    if len(live_ratio):
                        add_halo(fig, live_ratio.index[-1], live_ratio.iloc[-1], 0, f"{ratio_name} latest")
                    ev = st.plotly_chart(style(fig, f"{ratio_name} ratio"), width="stretch", key=chart_key("ratio"),
                                         on_select="rerun", selection_mode="points")
                    st.caption(CLICK_HINT)
                    day_clicked(ev, "ratio")
                    data_table(live_ratio.rename(f"{ratio_name} ratio"), fmt="%.3f")
                else:
                    rs_view = rs.loc[d_start:d_end]
                    fig = go.Figure()
                    upper = rs_view["mean"] + threshold * rs_view["std"]
                    lower = rs_view["mean"] - threshold * rs_view["std"]
                    fig.add_trace(go.Scatter(x=rs_view.index, y=upper, line=dict(width=0), showlegend=False, hoverinfo="skip"))
                    fig.add_trace(go.Scatter(x=rs_view.index, y=lower, fill="tonexty", fillcolor="rgba(128,128,128,0.15)",
                                             line=dict(width=0), name=f"HOLD zone (±{threshold:g}σ)", hoverinfo="skip"))
                    fig.add_trace(go.Scatter(x=rs_view.index, y=rs_view["mean"], name="Average",
                                             line=dict(color=NEUTRAL, width=2, dash="dash"), hovertemplate="%{y:,.2f}"))
                    fig.add_trace(go.Scatter(x=rs_view.index, y=rs_view["value"], name=ratio_name,
                                             line=dict(color=RATIO_COLOR, width=2),
                                             hovertemplate=f"%{{y:,.2f}} → 1 {numerator} = %{{y:,.2f}} {denominator}",
                                             **clickable(mode, RATIO_COLOR)))
                    buys = rs_view[rs_view["z"] < -threshold]
                    sells = rs_view[rs_view["z"] > threshold]
                    fig.add_trace(go.Scatter(x=buys.index, y=buys["value"], mode="markers", name="▼ BUY signal",
                                             marker=dict(color=GOOD, size=8, symbol="triangle-down"), hovertemplate="BUY"))
                    fig.add_trace(go.Scatter(x=sells.index, y=sells["value"], mode="markers", name="▲ SELL signal",
                                             marker=dict(color=CRITICAL, size=8, symbol="triangle-up"), hovertemplate="SELL"))
                    if len(rs_view):
                        add_halo(fig, rs_view.index[-1], rs_view["value"].iloc[-1], 0, f"{ratio_name} latest")
                    ev = st.plotly_chart(style(fig, f"{ratio_name} ratio"), width="stretch", key=chart_key("ratio"),
                                         on_select="rerun", selection_mode="points")
                    st.caption(CLICK_HINT)
                    day_clicked(ev, "ratio")

                    st.subheader("z-score over time: how unusual the ratio was", help=explain.z_chart(threshold))
                    zfig = go.Figure(go.Scatter(x=rs_view.index, y=rs_view["z"], name="z-score",
                                                line=dict(color=RATIO_COLOR, width=2),
                                                hovertemplate="z = %{y:+.2f} σ from the average"))
                    for level in (threshold, -threshold):
                        zfig.add_hline(y=level, line=dict(color=NEUTRAL, dash="dot"))
                    zfig.add_hline(y=0, line=dict(color=NEUTRAL, width=1))
                    if len(rs_view.dropna()):
                        zr = rs_view.dropna()
                        add_halo(zfig, zr.index[-1], zr["z"].iloc[-1], 0, "z latest")
                    st.plotly_chart(style(zfig, "z-score (σ from average)", height=240), width="stretch", key="z")
                    data_table(rs_view, columns={"value": f"{ratio_name} ratio", "mean": f"Average ({window} days)",
                                                 "std": "Standard deviation (σ)", "z": "Z-score (σ from average)"},
                               fmt="%.3f")

    # ------------------------------------------------------------ tab 3: forecast
    with tab_forecast:
        heading("forecast", "Forecast σ (standard deviation)",
                "How far a price is likely to move between two dates (σ, sigma = how far a value usually strays from "
                "its average), and where it could go in calm or stormy markets. Use it to plan how much you could gain "
                "or lose before you need the money.",
                help=explain.forecast_chart("the value", None, None, None, 0))
        # Only the metals you picked (and their ratio) can be forecast: pick just Silver and you get
        # Silver's σ; pick nothing and there is nothing to forecast, so no graph until you choose one.
        choices = ([ratio_name] if ratio_name else []) + list(metals)
        if not choices:
            st.info("Pick a metal in **Metals** above to see its standard deviation (σ) forecast.")
            show_window()
            return
        # This window's own controls, on top of its graphs.
        f1, f2, f3, f4, f5 = st.columns([1.4, 1.2, 1.4, 1, 1])
        fc_series = f1.selectbox("Forecast what?", choices,
                                 help="The metals you picked above, plus their ratio when you picked two or more.")
        fc_model = f2.segmented_control("Method", ["ewma", "historical"], default="ewma",
                                        format_func=lambda m: {"ewma": "EWMA", "historical": "Historical"}[m]) or "ewma"
        lookback = f3.select_slider("Look back (trading days)", [20, 40, 60, 120, 252], value=60,
                                    help="Used by the Historical method")
        x_date = f4.date_input("From (x)", value=today, min_value=first_day)
        y_date = f5.date_input("To (y)", value=today + timedelta(days=30), min_value=first_day)
        st.subheader(f"Predicted standard deviation of {fc_series}: {x_date} → {y_date}")
        try:
            series_full = ratios.get_series(prices, fc_series)
            fc = forecast.forecast_sigma(series_full, x_date, y_date, fc_model, lookback)
        except ValueError as err:
            st.warning(str(err))
            return
        a, b, c, d = st.columns(4)
        a.metric("Trading days (x → y)", fc.trading_days, help=explain.trading_days(fc.trading_days))
        b.metric("Typical daily move (σ)", f"{fc.daily_sigma:.2%}",
                 help=explain.daily_sigma(fc_model, fc.daily_sigma, lookback))
        c.metric("Predicted σ for x → y", f"±{fc.horizon_sigma:.2%}",
                 help=explain.horizon_sigma(fc.daily_sigma, fc.trading_days, fc.horizon_sigma))
        d.metric("68% likely range on y", f"{fc.range_1sigma[0]:,.2f} – {fc.range_1sigma[1]:,.2f}",
                 help=explain.range68(*fc.range_1sigma, *fc.range_2sigma))
        st.caption(f"Starts from the latest value, {fc.anchor_value:,.3f} on {fc.as_of}.")

        if fc.actual_value is not None:
            inside = "**inside**" if fc.actual_within_1sigma else "**outside**"
            st.info(f"y is in the past, so we can check: the real value on {fc.y} was **{fc.actual_value:,.2f}** "
                    f"({fc.actual_move:+.2%}), {inside} the predicted ±1σ range."
                    + (f" Realized σ was {fc.realized_sigma:.2%} vs predicted {fc.horizon_sigma:.2%}."
                       if fc.realized_sigma is not None else ""))

        cn = forecast.cone(fc)
        scen = forecast.volatility_scenarios(series_full, fc, fc_model, lookback)
        try:  # most-likely paths learned from calm and stormy days in the past
            paths = forecast.likely_paths(series_full, fc, fc_model, lookback, scen=scen)
        except ValueError:
            paths = None
        # Show about 3x as much history as the forecast covers (at least 90 days), so the prediction
        # lines get a fair share of the graph's width instead of a thin sliver at the right edge.
        ahead = max((pd.Timestamp(fc.y) - pd.Timestamp(fc.as_of)).days, 1)
        hist = series_full.loc[pd.Timestamp(fc.as_of) - pd.Timedelta(days=max(90, 3 * ahead)):fc.as_of]

        st.subheader(f"Where {fc_series} could be on {fc.y}",
                     help=explain.forecast_chart(fc_series, fc.anchor_value, fc.daily_sigma, fc.horizon_sigma, fc.trading_days))
        fig = go.Figure()
        for lo, hi, name, alpha in (("lo2", "hi2", "95% range (±2σ)", 0.10), ("lo1", "hi1", "68% range (±1σ)", 0.22)):
            fig.add_trace(go.Scatter(x=cn.index, y=cn[hi], line=dict(width=0), showlegend=False, hoverinfo="skip"))
            fig.add_trace(go.Scatter(x=cn.index, y=cn[lo], fill="tonexty", line=dict(width=0),
                                     fillcolor=f"rgba(76,141,255,{alpha})", name=name, hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=hist.index, y=hist.values, name="History", line=dict(color=RATIO_COLOR, width=2),
                                 hovertemplate="%{y:,.2f}"))
        fig.add_trace(go.Scatter(x=cn.index, y=cn["center"], name="Most likely (flat)", mode="lines",
                                 line=dict(color=TEXT, width=2.5, dash="dash"),
                                 hovertemplate="Most likely: %{y:,.2f} (today's value)<extra></extra>"))
        # Calm and stormy paths: what history says happens in each kind of market, with their own ±1σ lines.
        if paths is not None:
            for key, sc, name, color, dash in (("stormy", scen["high"], "Stormy-market path", "#f47230", "dash"),
                                               ("calm", scen["low"], "Calm-market path", "#00b894", "dot")):
                lines = forecast.scenario_lines(fc, sc["daily_sigma"], center=paths[key])
                fig.add_trace(go.Scatter(x=lines.index, y=lines["mid"], name=name, legendgroup=key, mode="lines",
                                         line=dict(color=color, width=2.5),
                                         hovertemplate=f"{name}: %{{y:,.2f}}<extra></extra>"))
                for side in ("hi", "lo"):
                    fig.add_trace(go.Scatter(x=lines.index, y=lines[side], name=f"{name} ±1σ", legendgroup=key,
                                             showlegend=side == "hi", mode="lines",
                                             line=dict(color=color, width=1.2, dash=dash),
                                             hovertemplate=f"{'High' if side == 'hi' else 'Low'} ({key}): %{{y:,.2f}}<extra></extra>"))
        if len(cn):
            fig.add_annotation(x=cn.index[-1], y=cn["center"].iloc[-1], text=f" Most likely {cn['center'].iloc[-1]:,.2f}",
                               showarrow=False, xanchor="left", font=dict(size=12, color=TEXT))

        after = series_full.loc[pd.Timestamp(fc.as_of):pd.Timestamp(fc.y)]
        if len(after) > 1:
            fig.add_trace(go.Scatter(x=after.index, y=after.values, name="What actually happened",
                                     line=dict(color="#ee7fac", width=2.5), hovertemplate="%{y:,.2f}"))
        fig.add_vline(x=pd.Timestamp(fc.as_of), line=dict(color=NEUTRAL, dash="dot"))
        if len(hist):
            add_halo(fig, hist.index[-1], hist.iloc[-1], 0, f"{fc_series} latest")
        fig.update_layout(margin=dict(r=130))  # room for the "Most likely" label at the right end
        st.plotly_chart(style(fig, fc_series), width="stretch", key="cone")

        # Is the calm/stormy path any better than the flat line? Checked on this series' own past.
        check = path_check(source, fc_series, fc.trading_days, fc_model, lookback, str(prices.index[-1].date()))
        if check.get("n"):
            better = check["path_error"] < check["flat_error"] * 0.98
            st.caption(
                f"**Accuracy check** ({check['n']} past {fc.trading_days}-day forecasts over 5 years, each made using only "
                f"data available at the time): the calm/stormy path landed closer than the flat line "
                f"**{check['path_closer_share']:.0%}** of the time; average miss {check['path_error']:.2%} vs "
                f"{check['flat_error']:.2%} for the flat line. "
                + ("So for this series the paths added some real information."
                   if better else "So for this series the paths are no better than the flat line: the direction of "
                                  "prices is close to unpredictable, which is why the flat line is the main forecast."),
                help="**Why is the main forecast flat?** Prices move up and down about as often as a coin flips, so the "
                     "single most accurate guess for a future price is today's price. What *can* be predicted "
                     "reliably is how far prices move (σ, sigma: how far a value usually strays from its "
                     "average), which is what the shaded bands show. The calm and stormy "
                     "paths show what has typically happened in each kind of market, and this check tells you whether "
                     "that's been useful for the series you picked.")

        st.markdown(f"**Prediction for {fc.y}: calm vs stormy markets**", help=explain.scenarios())
        table_rows = {"Calm market (low σ)": ("low", "calm"), "Today's σ, flat": ("current", None),
                      "Stormy market (high σ)": ("high", "stormy")}
        if paths is not None:
            table_rows[f"Blend for today ({paths.attrs['weight_stormy']:.0%} stormy)"] = ("current", "likely")
        out = []
        for label, (sk, pk) in table_rows.items():
            mid = fc.anchor_value if pk is None or paths is None else float(paths[pk].iloc[-1])
            h = scen[sk]["horizon_sigma"]
            out.append({"Market": label, "Typical daily move (σ)": f"{scen[sk]['daily_sigma']:.2%}",
                        "σ for x → y": f"±{h:.2%}", "Low (−1σ)": mid * np.exp(-h), "Most likely": mid,
                        "High (+1σ)": mid * np.exp(h), "95% range, low": mid * np.exp(-2 * h),
                        "95% range, high": mid * np.exp(2 * h)})
        st.dataframe(pd.DataFrame(out).set_index("Market"), width="stretch",
                     column_config={c: st.column_config.NumberColumn(c, format="%.2f")
                                    for c in ["Low (−1σ)", "Most likely", "High (+1σ)", "95% range, low", "95% range, high"]})
        st.caption("σ (sigma) = how far a value usually strays from its average; bigger σ = bumpier market. "
                   "**Calm** uses a quiet day's σ (the calmest 10% of the last 5 years) and the path the series has "
                   "followed on calm days; **stormy** uses a jumpy day's σ (the most volatile 10%) and the stormy-day path. "
                   "The **blend** mixes the two paths by how stormy the market is today. About 2 times in 3 the value "
                   "on y lands between a pair of ±1σ lines, if σ stays at that level.")

        st.subheader("How good is this method? (backtest)", help=explain.backtest(fc.trading_days))
        backtest_section(series_full, fc, fc_model, lookback, d_start, d_end)
        show_window()


def backtest_section(series_full, fc, fc_model, lookback, d_start, d_end):
    """The backtest part of the forecast window (its own function so show_window() runs after everything)."""
    if True:
        table, _ = forecast.backtest(series_full, fc.trading_days, fc_model, lookback)
        bt_start = min(d_start, d_end - pd.Timedelta(days=365))  # always test at least one year
        table = table.loc[bt_start:d_end]
        st.caption(f"Tested on {bt_start:%Y-%m-%d} → {d_end:%Y-%m-%d} (at least one year, so there's enough to judge).")
        if table.empty:
            st.info("Not enough history in this date span to backtest. Try a longer span.")
        else:
            w1 = (table["actual_move"].abs() <= table["predicted_sigma"]).mean()
            w2 = (table["actual_move"].abs() <= 2 * table["predicted_sigma"]).mean()
            b1, b2, b3 = st.columns(3)
            b1.metric("Days tested", f"{len(table):,}",
                      help=f"How many past start days we re-ran the forecast on. Each one is a {fc.trading_days}-day "
                           "forecast made using only the data available on that day, then compared with what happened. "
                           "More days = a fairer test.")
            b2.metric("Real move inside ±1σ", f"{w1:.0%}", f"{w1 - 0.68:+.0%} vs ideal 68%", delta_color="off",
                      help=f"**Formula:** share of past forecasts where |real move| ≤ predicted σ. **Right now:** {w1:.0%}. "
                           "**Ideal:** 68%, because about 2 in 3 moves should land within ±1σ if σ is right. "
                           "(σ, sigma = how far a value usually strays from its average.) "
                           "**Why you'd use it:** it tells you how much to trust the forecast's ranges. "
                           "**How to read it:** much lower = the method underestimated risk; much higher = overestimated it.")
            b3.metric("Real move inside ±2σ", f"{w2:.0%}", f"{w2 - 0.95:+.0%} vs ideal 95%", delta_color="off",
                      help=f"**Formula:** share of past forecasts where |real move| ≤ 2 × predicted σ "
                           f"(σ, sigma = how far a value usually strays from its average). **Right now:** {w2:.0%}. "
                           "**Ideal:** 95% (19 in 20). **Why it matters:** this checks the rare, big moves, the ones "
                           "that hurt most if you didn't expect them.")
            bfig = go.Figure()
            bfig.add_trace(go.Scatter(x=table.index, y=table["predicted_sigma"] * 100, name="+1σ predicted",
                                      line=dict(color=NEUTRAL, width=2), hovertemplate="%{y:.2f}%"))
            bfig.add_trace(go.Scatter(x=table.index, y=-table["predicted_sigma"] * 100, name="−1σ predicted",
                                      line=dict(color=NEUTRAL, width=2), hovertemplate="%{y:.2f}%"))
            bfig.add_trace(go.Scatter(x=table.index, y=table["actual_move"] * 100, mode="markers",
                                      name=f"Actual {fc.trading_days}-day move",
                                      marker=dict(color=RATIO_COLOR, size=5, opacity=0.6), hovertemplate="%{y:+.2f}%"))
            st.plotly_chart(style(bfig, "Move (%)", height=320), width="stretch", key="backtest")
            st.caption("Each dot is a real move, starting on that day. If the method is good, about 68% of dots "
                       "land between the grey lines. Many more outside = it underestimated risk.")
            data_table(table * 100, "Show backtest table", index_name="Start date",
                       columns={"predicted_sigma": "Predicted move, ±1σ (%)",
                                "actual_move": f"Actual {fc.trading_days}-day move (%)"})

# Run the dashboard as a "fragment": Streamlit re-runs just this part every 30 s, so the graphs
# pick up new prices by themselves. The rest of the page (controls, live window) isn't re-drawn,
# and your browser never refreshes.
st.fragment(run_every=GRAPH_REFRESH_SECONDS)(dashboard)()

# ---------------------------------------------------------------- flush light/dark switch
# A light/dark switch re-runs the page, and its parts would change colour at slightly different moments
# (Streamlit's own colours first, then ours, then the board and live window). This small script makes it
# one smooth cross-fade instead, using the browser's View Transitions feature:
#   1. on the click, the browser keeps showing a picture of the page as it is now;
#   2. we wait until the new theme is fully in place (our --mri-theme marker has flipped, Streamlit has
#      finished re-running, and the board and live window have switched);
#   3. the browser fades the old picture into the new page in 0.45 s.
# Browsers without View Transitions keep the per-element colour fades from the CSS above.
st.html("""<script>
(() => {
  if (window.__mriFlushSwitch) return;            // install once per browser tab
  window.__mriFlushSwitch = true;
  const root = document.documentElement;
  const theme = () => getComputedStyle(root).getPropertyValue("--mri-theme").trim();
  document.addEventListener("click", e => {
    if (!e.target.closest(".st-key-theme_toggle button") || !document.startViewTransition) return;
    const from = theme(), t0 = performance.now();
    root.classList.add("mri-vt");                 // no per-element fades: the whole page fades at once
    const vt = document.startViewTransition(() => new Promise(resolve => {
      const ready = () => {
        const flipped = theme() && theme() !== from;
        const busy = document.querySelector('[data-stale="true"]');
        if ((flipped && !busy) || performance.now() - t0 > 3500) {
          document.querySelectorAll("iframe").forEach(f => {
            try { f.contentWindow.__mriThemeCheck && f.contentWindow.__mriThemeCheck(); } catch (x) {}
          });
          setTimeout(resolve, 120);               // a moment for the board and live window to repaint
        } else setTimeout(ready, 30);             // (not requestAnimationFrame: it's paused while the picture shows)
      };
      ready();
    }));
    vt.finished.finally(() => root.classList.remove("mri-vt"));
  }, true);
})();
</script>""", unsafe_allow_javascript=True)

with st.expander("How it works", icon=":material/info:"):
    st.markdown("""
### What this app does
1. **Downloads prices** for gold, silver, platinum, palladium and copper: years of daily history plus
   1-minute bars (Yahoo Finance), and live spot prices (gold-api.com) recorded every 10 s in the background.
   The **live panel** at the top streams new prices into its charts without refreshing the page.
2. **Compares metals** on one chart by rescaling them to start at 100, and shows how their moves relate (scatter).
3. **Builds a ratio** (e.g. Gold/Silver) and measures how far today is from its average, in standard deviations (**z-score**).
4. **Signals** BUY when z < −threshold, SELL when z > +threshold (your rule).
5. **Forecasts σ** for any date range x → y: daily σ × √(trading days), and checks the method on past data.

**σ (sigma, the standard deviation)** = how far a value usually strays from its average. If gold averages
$4,000 with σ = $400, a normal day sits between about $3,600 and $4,400; about 2 days in 3 land within ±1σ,
and about 19 in 20 within ±2σ.

### Why you'd use it
- **Buying metal:** the board shows which metal is cheap compared with its own past right now.
- **Swapping between two metals:** the ratio shows when one buys unusually much of the other (your notes' rule).
- **Planning:** the forecast shows how much your metal could realistically gain or lose before you need the money.

### How fresh is the data?
| Source | Delay |
|---|---|
| Live spot (gold-api.com) | seconds |
| Futures 1-minute bars (Yahoo) | ~10 min (exchange delay on free data) |
| ETF 1-minute bars (Yahoo) | real-time-ish, but only during 9:30–16:00 ET |
| Daily history | the last row is replaced by the latest minute price |

### The API
Other programs can ask for the same numbers. In a terminal: `uvicorn api:app --reload`,
then open http://127.0.0.1:8000/docs
""")

st.caption("Educational project, not financial advice. The BUY/SELL rule assumes the ratio returns to its "
           "average, which is not guaranteed.")
