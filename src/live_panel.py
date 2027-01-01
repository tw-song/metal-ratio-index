"""
live_panel.py: the self-updating live panel (HTML + JavaScript).

Why JavaScript? A Streamlit page only changes when Python re-runs, and a re-run redraws
everything. To make prices flow in WITHOUT redrawing, the browser itself must pick up new
data and add it to the charts. JavaScript is the language browsers run.

How it works:
1. Python builds this page once, with the data so far baked in (the "seed").
2. Every 5 seconds app.py puts the newest prices in a hidden box on the main page (src/live_feed.py).
   JavaScript looks in that box once a second and takes anything newer than what it already has.
3. New points are appended with Plotly.extendTraces: the chart grows, nothing reloads,
   and your zoom stays where it is.
"""
from __future__ import annotations

import json
import math

PLOTLY_CDN = "https://cdn.plot.ly/plotly-4.1.1.min.js"


def _clean(obj):
    """JSON has no NaN; replace with null (None), recursively."""
    if isinstance(obj, float) and math.isnan(obj):
        return None
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    return obj


# Colours and fonts copied from the Draftor site, so the panels match the rest of the page.
THEME_CSS = """
  :root { --bg: #181818; --card: #1f1f1f; --nested: #262626; --chip: #2a2a2a; --text: #e6e6e6;
          --muted: #9a9a9a; --border: rgba(255,255,255,0.1); --border-strong: #3a3a3a; --focus: #4c8dff;
          --hover: #2c2c2c; }
  /* Light mode (the page's sun button), in the style of the biography site. */
  :root.light { --card: #ffffff; --nested: #f0f0f2; --chip: #e8e8ed; --text: #1d1d1f; --muted: #6e6e73;
                --border: rgba(0,0,0,0.1); --border-strong: #d2d2d7; --focus: #2f6fe0; --hover: #e8e8ed; }
  /* Smooth light/dark switch: colours fade over 0.4 s (only after load: see watchTheme). :where() has no
     specificity, so elements with their own transition rules keep them (and list the colours themselves). */
  :where(html.ready body, html.ready body *) { transition: background-color 0.4s ease, border-color 0.4s ease,
      color 0.4s ease, fill 0.4s ease; }
  body { margin: 0; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
         background: transparent; color: var(--text); }
  /* Hover tooltips: an (i) icon; hovering it shows a box with the explanation. */
  .tip { position: relative; display: inline-flex; align-items: center; justify-content: center; width: 15px; height: 15px;
         border-radius: 50%; border: 1px solid var(--border-strong); color: var(--muted); font: 600 10px/1 Georgia, serif;
         font-style: italic; margin-left: 6px; cursor: help; vertical-align: middle; }
  .tip:hover { color: var(--text); border-color: var(--focus); }
  .tipbox { display: none; position: absolute; z-index: 50; left: 50%; top: 20px; transform: translateX(-50%);
            width: 300px; background: var(--nested); border: 1px solid var(--border-strong); border-radius: 10px;
            padding: 10px 12px; font: 400 12px/1.45 ui-sans-serif, system-ui, sans-serif; font-style: normal;
            color: var(--text); box-shadow: 0 10px 24px rgba(0,0,0,0.45); text-align: left; }
  .tip:hover .tipbox { display: block; }
  .tipbox b { color: var(--text); }
  .tipbox div + div { margin-top: 6px; }
"""


def tip(parts: dict) -> str:
    """HTML for an (i) icon whose hover box shows the five explanation parts."""
    rows = "".join(f"<div><b>{k}:</b> {v}</div>" for k, v in parts.items())
    return f'<span class="tip">i<span class="tipbox">{rows}</span></span>'


THEME_JS = r"""
// ---- Follow the page's light/dark theme live, without reloading this frame.
// The page's style block sets  --mri-theme: dark | light  on its <html>. We check it 8 times a second and
// switch our own colours when it changes; the CSS transitions below make the switch a smooth fade.
let LIGHT = false;
function pageIsLight() {
  try {
    const v = getComputedStyle(window.parent.document.documentElement).getPropertyValue("--mri-theme").trim();
    if (v) return v === "light";
  } catch (e) {}
  return null;
}
function watchTheme(onChange) {
  const check = () => {
    const l = pageIsLight();
    if (l === null || l === LIGHT) return;
    LIGHT = l;
    const html = document.documentElement;
    // During the page's cross-fade (see app.py) switch instantly: the page fades everything at once.
    let instant = false;
    try { instant = window.parent.document.documentElement.classList.contains("mri-vt"); } catch (e) {}
    if (instant) html.classList.remove("ready");
    html.classList.toggle("light", l);
    onChange(l);
    if (instant) requestAnimationFrame(() => requestAnimationFrame(() => html.classList.add("ready")));
  };
  window.__mriThemeCheck = check;   // lets the page tell this frame "switch now" instead of waiting
  const first = pageIsLight();
  LIGHT = first === true;
  document.documentElement.classList.toggle("light", LIGHT);
  // Only turn the colour fades on after the first paint, so the page doesn't fade in on load.
  requestAnimationFrame(() => requestAnimationFrame(() => document.documentElement.classList.add("ready")));
  setInterval(check, 120);
}
"""


FEED_JS = r"""
// ---- New prices come from hidden boxes on the main page, which app.py refills (see src/live_feed.py).
function readFeed(name) {
  try {
    const el = window.parent.document.querySelector(".mri-feed-" + name);
    return el ? JSON.parse(el.textContent) : null;
  } catch (e) { return null; }
}
// Look once a second. onNew(data) runs when a fresh delivery for OUR settings has arrived.
let lastOk = null, lastSent = null;
const isOnline = () => lastOk !== null && Date.now() - lastOk < 30000;   // nothing for 30 s: connection lost
function watchFeed(keyName, key, onNew) {
  const look = () => {
    const d = readFeed("prices");
    if (!d || d[keyName] !== key || d.sent === lastSent) return;
    lastSent = d.sent; lastOk = Date.now();
    onNew(d);
  };
  look();
  setInterval(look, 1000);
}
"""


def build_html(seed: dict) -> str:
    return (TEMPLATE.replace("__THEME__", THEME_CSS).replace("__THEMEJS__", THEME_JS + FEED_JS).replace("__PLOTLY__", PLOTLY_CDN)
            .replace("__SEED__", json.dumps(_clean(seed))))


TEMPLATE = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
__THEME__
  #status { font-size: 13px; color: var(--muted); margin: 2px 0 8px; }
  .dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }
  .cards { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
  .card { flex: 1 1 150px; background: var(--card); border-radius: 8px; padding: 8px 12px; }
  .card .name { font-size: 13px; color: var(--muted); }
  .card .price { font-size: 26px; font-weight: 600; font-variant-numeric: tabular-nums; }
  .card .sub { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .title { font-size: 14px; font-weight: 600; margin: 6px 0 0; }
  .note { font-size: 12px; color: var(--muted); }
  .chart { height: 300px; }
  .chart.small { height: 230px; }
  /* Green halo on the newest point: plotly names a trace's group "trace scatter trace<uid>",
     so traces whose uid starts with "halo" get a ring that grows and fades, forever. */
  @keyframes halo { 0% { stroke-width: 3px; stroke-opacity: 0.6; } 100% { stroke-width: 20px; stroke-opacity: 0; } }
  g[class*="tracehalo"] path.point { animation: halo 1.6s ease-out infinite; }
  .badge { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 12px; font-weight: 600; color: #fff; }
</style></head>
<body>
<div id="status">Connecting…</div>
<div class="grid" id="grid">
  <div><div class="title"><span id="barsTitle"></span><span id="barsTip"></span></div><div class="note" id="barsNote"></div><div id="bars" class="chart"></div></div>
  <div id="ratioBox"><div class="title"><span id="ratioTitle"></span><span id="ratioTip"></span></div><div class="note" id="ratioNote"></div><div id="ratio" class="chart"></div></div>
</div>
<div id="spotBox">
<div class="title">Live spot line: every gold-api.com reading, recorded<span id="spotTip"></span></div>
<div class="note">The source publishes a new price about every 30 s; each one is added here as it arrives.</div>
<div id="spot" class="chart small"></div>
</div>
<script src="__PLOTLY__"></script>
<script>
const S = __SEED__;
__THEMEJS__
let GRID, INK, HOVER_BG, HOVER_BORDER;
const NEUTRAL = "rgba(140,140,140,0.8)";
function themeColors() {
  GRID = LIGHT ? "rgba(0,0,0,0.07)" : "rgba(255,255,255,0.06)";
  INK = LIGHT ? "#1d1d1f" : "#e6e6e6";
  HOVER_BG = LIGHT ? "#ffffff" : "#262626";
  HOVER_BORDER = LIGHT ? "#d2d2d7" : "#3a3a3a";
}
// When the page switches theme, re-colour the existing graphs in place (no redraw of the data).
watchTheme(() => {
  themeColors();
  document.querySelectorAll(".js-plotly-plot").forEach(div => Plotly.relayout(div, {
    "font.color": INK, "yaxis.gridcolor": GRID, "hoverlabel.bgcolor": HOVER_BG,
    "hoverlabel.bordercolor": HOVER_BORDER, "hoverlabel.font.color": INK }));
});
themeColors();
// Hover explanations, written in Python (they include today's numbers) and placed next to each title.
for (const [id, html] of Object.entries(S.tips || {})) { const el = document.getElementById(id); if (el) el.innerHTML = html; }
if (!S.show_spot) document.getElementById("spotBox").style.display = "none";   // ETF mode: no spot prices
if (!S.ratio) { document.getElementById("ratioBox").style.display = "none"; document.getElementById("grid").style.gridTemplateColumns = "1fr"; }
const GOOD = "#0aac23", CRITICAL = "#dc3c3d";
const multi = S.metals.length > 1;
const cfg = { displaylogo: false, responsive: true };
const fmt = (v, d = 2) => v == null ? "–" : v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });

function layout(yTitle, extra = {}) {
  return Object.assign({
    margin: { l: 55, r: 10, t: 24, b: 30 }, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: { color: INK, size: 12, family: 'ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif' },
    hovermode: "x unified",
    hoverlabel: { bgcolor: HOVER_BG, bordercolor: HOVER_BORDER, font: { color: INK } },
    legend: { orientation: "h", y: 1.12, x: 0 }, xaxis: { showgrid: false },
    yaxis: { title: { text: yTitle }, gridcolor: GRID, zeroline: false }, uirevision: "keep"
  }, extra);
}

// ---------- green halo dot on the newest point of every line
function haloTrace(i, point) {
  return { x: point ? [point[0]] : [], y: point ? [point[1]] : [], uid: "halo" + i, mode: "markers",
           marker: { size: 11, color: GOOD, line: { color: "rgba(10,172,35,0.35)", width: 8 } },
           showlegend: false, hoverinfo: "skip" };
}
function lastPoint(xs, ys) {
  for (let i = ys.length - 1; i >= 0; i--) if (ys[i] != null) return [xs[i], ys[i]];
  return null;
}
function moveHalos(div, firstIdx, points) {   // points: one [x, y] (or null) per halo
  const xs = [], ys = [], idx = [];
  points.forEach((p, i) => { if (p) { xs.push([p[0]]); ys.push([p[1]]); idx.push(firstIdx + i); } });
  if (idx.length) Plotly.restyle(div, { x: xs, y: ys }, idx);
}

// ---------- state
let lastTick = S.last_tick_time, lastBar = S.last_bar_time;
const latest = {};          // metal -> {price, t, ageAtFetch, fetchedAt}
const firstPrice = {};      // metal -> first spot price on the chart (for % change and indexing)
const barBase = {};         // metal -> first bar value (for indexing)

if (typeof Plotly === "undefined") {
  document.getElementById("status").textContent = "Couldn't load the chart library (are you online?).";
  throw new Error("no plotly");
}

// ---------- remember the newest spot price per metal
function remember(ticks, serverTime) {
  const now = Date.parse(serverTime);
  for (const k of ticks) {
    latest[k.metal] = { price: k.price, t: k.t, ageAtFetch: (now - Date.parse(k.t)) / 1000, fetchedAt: Date.now() };
    if (firstPrice[k.metal] == null) firstPrice[k.metal] = k.price;
  }
}

// ---------- spot line
const spotY = (m, p) => multi ? p / firstPrice[m] * 100 : p;
function initSpot() {
  remember(S.ticks, S.server_time);
  const traces = S.metals.map(m => {
    const mine = S.ticks.filter(k => k.metal === m);
    return { x: mine.map(k => k.t), y: mine.map(k => spotY(m, k.price)), name: m, mode: "lines+markers",
             line: { color: S.colors[m], width: 2 }, marker: { size: 6, symbol: S.symbols[m], color: S.colors[m] },
             hovertemplate: multi ? "%{y:.3f}" : "$%{y:,.2f}" };
  });
  const halos = traces.map((t, i) => haloTrace(i, lastPoint(t.x, t.y)));
  Plotly.newPlot("spot", traces.concat(halos), layout(multi ? "Index (first reading = 100)" : "Spot $"), cfg);
}
function extendSpot(ticks) {
  const xs = [], ys = [], idx = [];
  S.metals.forEach((m, i) => {
    const mine = ticks.filter(k => k.metal === m);
    if (!mine.length) return;
    xs.push(mine.map(k => k.t)); ys.push(mine.map(k => spotY(m, k.price))); idx.push(i);
  });
  if (idx.length) {
    Plotly.extendTraces("spot", { x: xs, y: ys }, idx);
    const gd = document.getElementById("spot");
    moveHalos("spot", S.metals.length, S.metals.map((m, i) => lastPoint(gd.data[i].x, gd.data[i].y)));
  }
}

// ---------- minute bars
const barY = (m, v) => v == null ? null : (multi ? v / barBase[m] * 100 : v);
function initBars() {
  document.getElementById("barsTitle").textContent = `${S.source_label}: 1-minute prices, last 24 h (ET)`;
  document.getElementById("barsNote").textContent = S.bars_note;
  S.metals.forEach(m => { const ys = S.bars.series[m] || []; barBase[m] = ys.find(v => v != null); });
  const traces = S.metals.map(m => ({ x: S.bars.times, y: (S.bars.series[m] || []).map(v => barY(m, v)), name: m,
    mode: "lines", line: { color: S.colors[m], width: 2 }, connectgaps: true,
    hovertemplate: multi ? "%{y:.2f}" : "%{y:,.2f}" }));
  const halos = traces.map((t, i) => haloTrace(i, lastPoint(t.x, t.y)));
  Plotly.newPlot("bars", traces.concat(halos), layout(multi ? "Index (start = 100)" : S.units[S.metals[0]]), cfg);
}

// ---------- live ratio vs its average and signal lines
const R = S.ratio;
function ratioPoints(times, series) {
  const a = series[R.num] || [], b = series[R.den] || [], x = [], y = [];
  times.forEach((t, i) => { if (a[i] != null && b[i] != null && b[i] !== 0) { x.push(t); y.push(a[i] / b[i]); } });
  return { x, y };
}
function ratioBadge(v) {
  if (R.mean == null || R.std == null) return "";
  const z = (v - R.mean) / R.std;
  const [label, color] = z < -R.threshold ? ["▼ BUY", GOOD] : z > R.threshold ? ["▲ SELL", CRITICAL] : ["■ HOLD", "#888"];
  return `now ${fmt(v, 3)} · z = ${(z >= 0 ? "+" : "") + z.toFixed(2)} <span class="badge" style="background:${color}">${label}</span>`;
}
function initRatio() {
  if (!R) return;
  document.getElementById("ratioTitle").textContent = `${R.num}/${R.den} ratio: live vs ${R.window}-day average ± ${R.threshold}σ`;
  const p = ratioPoints(S.bars.times, S.bars.series);
  const shapes = [], annotations = [];
  if (R.mean != null) {
    const lines = [[R.mean, NEUTRAL, "dash", "Average"],
                   [R.mean + R.threshold * R.std, CRITICAL, "dot", `▲ SELL above`],
                   [R.mean - R.threshold * R.std, GOOD, "dot", `▼ BUY below`]];
    for (const [y, c, d, txt] of lines) {
      shapes.push({ type: "line", xref: "paper", x0: 0, x1: 1, y0: y, y1: y, line: { color: c, dash: d, width: 1.5 } });
      annotations.push({ xref: "paper", x: 1, y, text: txt, showarrow: false, xanchor: "right", yanchor: "bottom", font: { size: 11 } });
    }
  }
  Plotly.newPlot("ratio", [{ x: p.x, y: p.y, name: `${R.num}/${R.den}`, mode: "lines",
    line: { color: "#257de0", width: 2 }, hovertemplate: "%{y:,.3f}" }, haloTrace(0, lastPoint(p.x, p.y))],
    layout("Ratio", { shapes, annotations, showlegend: false }), cfg);
  if (p.y.length) document.getElementById("ratioNote").innerHTML = ratioBadge(p.y[p.y.length - 1]);
}
function extendBars(data) {
  if (!data.times.length) return;
  const xs = [], ys = [], idx = [];
  S.metals.forEach((m, i) => {
    const v = data.series[m]; if (!v) return;
    if (barBase[m] == null) barBase[m] = v.find(x => x != null);
    xs.push(data.times); ys.push(v.map(x => barY(m, x))); idx.push(i);
  });
  if (idx.length) {
    Plotly.extendTraces("bars", { x: xs, y: ys }, idx);
    const gd = document.getElementById("bars");
    moveHalos("bars", S.metals.length, S.metals.map((m, i) => lastPoint(gd.data[i].x, gd.data[i].y)));
  }
  const p = R ? ratioPoints(data.times, data.series) : { x: [] };
  if (p.x.length) {
    Plotly.extendTraces("ratio", { x: [p.x], y: [p.y] }, [0]);
    moveHalos("ratio", 1, [[p.x[p.x.length - 1], p.y[p.y.length - 1]]]);
    document.getElementById("ratioNote").innerHTML = ratioBadge(p.y[p.y.length - 1]);
  }
  lastBar = data.times[data.times.length - 1];
}

// ---------- adding new data (a delivery repeats the last minutes, so keep only what's newer than ours)
function addSpot(d) {
  if (!S.show_spot || !d) return;
  const fresh = d.ticks.filter(k => S.metals.includes(k.metal) && (!lastTick || k.t > lastTick));
  if (!fresh.length) return;
  remember(fresh, d.server_time);
  extendSpot(fresh);
  lastTick = fresh[fresh.length - 1].t;
}
function addBars(d) {
  if (!d) return;
  const keep = d.times.map((t, i) => i).filter(i => !lastBar || d.times[i] > lastBar);
  const series = {};
  for (const [m, v] of Object.entries(d.series)) series[m] = keep.map(i => v[i]);
  extendBars({ times: keep.map(i => d.times[i]), series });
}
function drawStatus() {
  const el = document.getElementById("status");
  if (isOnline()) {
    const s = Math.round((Date.now() - lastOk) / 1000);
    el.innerHTML = `<span class="dot" style="background:${GOOD}"></span><b>LIVE</b> · checked ${s}s ago · ` +
                   `new prices every ${S.feed_seconds}s · ${S.source_label} · no page refresh needed`;
  } else if (!lastOk) {
    el.textContent = "Connecting…";
  } else {
    el.innerHTML = `<span class="dot" style="background:${CRITICAL}"></span>Reconnecting…`;
  }
}

if (S.show_spot) initSpot();
initBars(); initRatio(); drawStatus();
watchFeed("live_key", S.key, d => { addSpot(d.spot); addBars(d.bars); drawStatus(); });
setInterval(drawStatus, 1000);
</script></body></html>
"""


def build_board_html(seed: dict) -> str:
    return (BOARD.replace("__THEME__", THEME_CSS).replace("__THEMEJS__", THEME_JS + FEED_JS)
            .replace("__SEED__", json.dumps(_clean(seed))))


BOARD = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
__THEME__
  body { padding: 2px 2px 0; }
  .board { display: grid; grid-template-columns: repeat(auto-fit, minmax(215px, 1fr)); gap: 10px; }
  .m { display: flex; gap: 10px; align-items: center; background: var(--nested); border: 1px solid var(--border);
       border-radius: 12px; padding: 10px 12px; position: relative; }
  /* Hovered card glows blue. */
  .m:hover { border-color: var(--focus); background: var(--hover);
             box-shadow: 0 0 0 3px rgba(76,141,255,0.22), 0 0 22px rgba(76,141,255,0.35); }
  .m img { width: 40px; height: 40px; flex: none; }
  .m > div { min-width: 0; }
  .name { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 6px; }
  .name b { color: var(--text); font-weight: 600; font-size: 13px; }
  .prow { display: flex; align-items: center; flex-wrap: wrap; column-gap: 8px; row-gap: 2px; }
  .price { font-size: 21px; font-weight: 600; letter-spacing: -0.02em; font-variant-numeric: tabular-nums; line-height: 1.25; }
  .sub { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
  .hr { display: inline-flex; align-items: center; gap: 3px; font-size: 12px; font-weight: 600; white-space: nowrap;
        font-variant-numeric: tabular-nums; padding: 1px 6px; border-radius: 6px; background: var(--chip); }
  .hr svg { width: 9px; height: 9px; }
  .hr .lbl { font-weight: 400; color: var(--muted); }
  .badge { display: inline-block; padding: 1px 8px; border-radius: 6px; font-size: 11px; font-weight: 700;
           letter-spacing: 0.04em; color: #fff; }
  .live { width: 7px; height: 7px; border-radius: 50%; background: #0aac23; animation: pulse 1.6s ease-out infinite; }
  .live.off { background: #5a5a5a; animation: none; }
  @keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(10,172,35,0.6); } 100% { box-shadow: 0 0 0 9px rgba(10,172,35,0); } }
  .m { cursor: pointer; transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease,
                                    background-color 0.4s ease, color 0.4s ease; }
  /* The clicked card: blue outline + soft glow, lifted a little. */
  .m.sel { border-color: var(--focus); background: var(--hover); transform: translateY(-2px);
           box-shadow: 0 0 0 3px rgba(76,141,255,0.25), 0 8px 18px -8px rgba(0,0,0,0.5); }
  /* Drop-down menu under the cards. Animating "grid-template-rows" from 0fr to 1fr is a trick that slides
     a box open to exactly its own height (you can't animate height: auto directly). */
  #drop { display: grid; grid-template-rows: 0fr; opacity: 0; margin-top: 0;
          transition: grid-template-rows 0.38s ease, opacity 0.3s ease, margin-top 0.38s ease; }
  #drop.open { grid-template-rows: 1fr; opacity: 1; margin-top: 12px; }
  #drop > .clip { overflow: hidden; min-height: 0; }
  .panel { position: relative; margin-top: 8px; background: var(--card); border: 1px solid var(--focus);
           border-radius: 12px; padding: 12px 14px 12px; }
  /* Little arrow on top of the panel, pointing up at the clicked card (its x comes from JavaScript). */
  .panel::before { content: ""; position: absolute; top: -7px; left: var(--caret, 40px); width: 12px; height: 12px;
                   background: var(--card); border-left: 1px solid var(--focus); border-top: 1px solid var(--focus);
                   transform: rotate(45deg); transition: left 0.3s ease; }
  .phead { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
  .phead img { width: 28px; height: 28px; }
  .phead .t { font-size: 15px; font-weight: 600; color: var(--text); }
  .phead .s { font-size: 12px; color: var(--muted); }
  .phead .x { margin-left: auto; background: var(--chip); border: none; color: var(--text); width: 26px; height: 26px;
              border-radius: 50%; cursor: pointer; font-size: 15px; line-height: 26px; padding: 0; }
  .phead .x:hover { background: var(--focus); color: #fff; }
  .tvn { display: grid; grid-template-columns: repeat(auto-fit, minmax(128px, 1fr)); gap: 8px; }
  .tc { background: var(--nested); border: 1px solid var(--border); border-radius: 12px; padding: 9px 6px 8px;
        text-align: center; cursor: default; }
  /* Hovered then-vs-now card glows blue; clicking it opens the step-by-step window. */
  .tc { cursor: pointer; transition: border-color 0.2s ease, box-shadow 0.2s ease, background-color 0.4s ease, color 0.4s ease; }
  .tc:hover { border-color: var(--focus); box-shadow: 0 0 0 3px rgba(76,141,255,0.22), 0 0 18px rgba(76,141,255,0.35); }
  .tc .l { color: var(--muted); font-size: 12px; font-weight: 600; }
  .tc .p { color: var(--text); font-size: 18px; font-weight: 700; margin: 2px 0 1px; font-variant-numeric: tabular-nums; }
  .tc .d { color: var(--muted); font-size: 11px; margin-top: 2px; }
  .chg { font-size: 13px; font-weight: 700; font-variant-numeric: tabular-nums; }
  .chg.up { color: #3ccf5a; } .chg.down { color: #ff6b6b; } .chg.none { color: var(--muted); font-weight: 600; }
  :root.light .chg.up { color: #0a7d1c; } :root.light .chg.down { color: #c62828; }
  /* Cards rise in one after another when the menu opens. */
  .anim .tc { animation: rise 0.35s ease both; }
  @keyframes rise { from { opacity: 0; transform: translateY(-8px); } to { opacity: 1; transform: none; } }
  .pnote { margin-top: 10px; font-size: 12px; line-height: 1.5; color: var(--muted); }
  .pnote.src { margin: 2px 0 10px; }
  .pnote .ok { color: #3ccf5a; font-weight: 600; } .pnote .bad { color: #ff6b6b; font-weight: 600; }
  :root.light .pnote .ok { color: #0a7d1c; } :root.light .pnote .bad { color: #c62828; }
  .pnote b { color: var(--text); font-weight: 600; }
  .panel .grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); column-gap: 18px;
                  font-size: 12px; line-height: 1.5; color: var(--muted); }
  .panel .grid2 b { color: var(--text); font-weight: 600; }
  .psec { margin: 12px 0 4px; font-size: 12px; font-weight: 700; color: var(--text); letter-spacing: 0.02em; }
  /* Hover strip: the hovered metal's then-vs-now in one compact row. */
  .mini { display: grid; grid-template-columns: repeat(auto-fit, minmax(118px, 1fr)); gap: 6px; padding: 3px; }
  .mini > div { background: var(--nested); border-radius: 8px; padding: 4px 8px; }
  .mini .l { font-size: 11px; color: var(--muted); }
  .mini .p { font-size: 13px; color: var(--text); font-weight: 600; font-variant-numeric: tabular-nums; }
  /* Hover strip: only there while you hover a card; slides open with the same 0fr -> 1fr trick as the menu. */
  #hov { display: grid; grid-template-rows: 0fr; opacity: 0; margin-top: 0;
         transition: grid-template-rows 0.25s ease, opacity 0.2s ease, margin-top 0.25s ease; }
  #hov.open { grid-template-rows: 1fr; opacity: 1; margin-top: 10px; }
  #hov > .clip { overflow: hidden; min-height: 0; }
  .mini .now { border: 1px solid var(--focus); }
  .mini .now .p { font-size: 15px; }
</style></head>
<body><div class="board" id="board"></div><div id="hov"><div class="clip" id="hovbox"></div></div><div id="drop"><div class="clip"><div class="panel" id="panel"></div></div></div>
<script>
const B = __SEED__;
__THEMEJS__
// On a theme switch: re-style the step-by-step window too, if it's open.
watchTheme(() => { if (HP && HP.getElementById("mri-hist")) histStyle(); });
const COLORS = { BUY: "#0aac23", SELL: "#dc3c3d", HOLD: "#5a5a5a", "NO DATA": "#5a5a5a", "NOT ENOUGH DATA": "#5a5a5a" };
let snap = B.snapshot, fetchedAt = Date.now();

function money(r, v) {
  if (v == null) return "–";
  const d = r.metal === "Copper" && B.source === "futures" ? 4 : 2;
  return "$" + v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
}
const sign = v => (v >= 0 ? "+" : "") + v;
// Small arrow beside the price: the ETF's change over its last trading hour.
const UP = '<svg viewBox="0 0 10 10"><path d="M5 1 L9.5 9 L0.5 9 Z" fill="#0aac23"/></svg>';
const DOWN = '<svg viewBox="0 0 10 10"><path d="M5 9 L9.5 1 L0.5 1 Z" fill="#dc3c3d"/></svg>';
const FLAT = '<svg viewBox="0 0 10 10"><rect x="1" y="4" width="8" height="2" fill="#9a9a9a"/></svg>';
function hourChip(e) {
  if (!e) return "";
  const pct = e.pct * 100, icon = pct > 0.005 ? UP : pct < -0.005 ? DOWN : FLAT;
  const when = e.market_open ? "last hour" : "last trading hour, market closed";
  const t = `${e.etf} ETF ${sign(pct.toFixed(2))}% from ${e.from.slice(11)} to ${e.to.slice(11)} ET (${when})`;
  return `<span class="hr" title="${t}">${icon}${sign(pct.toFixed(1))}%<span class="lbl">${e.etf} 1h</span></span>`;
}
// The hover box for one card: the same five parts as everywhere else, with this metal's real numbers.
function cardTip(r) {
  const what = B.source === "etf"
    ? `The price of one share of ${r.ticker}, a fund that holds ${r.metal.toLowerCase()}, and whether it's cheap or expensive compared with its own past.`
    : `The price of ${r.metal.toLowerCase()} itself (${r.unit}), and whether it's cheap or expensive compared with its own past.`;
  const z = r.z == null ? "–" : sign(r.z.toFixed(2));
  const rows = [
    ["What it shows", what],
    ["Formula", "z = (price − average) ÷ σ, where σ (sigma, the standard deviation) = how far the price usually strays " +
                "from its average. BUY if z &lt; −" + B.threshold + ", SELL if z &gt; +" + B.threshold + "."],
    ["Right now", `price = ${money(r, r.price)} · average (${snap.window} days) = ${money(r, r.mean)} · σ = ${money(r, r.std)} · z = ${z}`],
    ["Why it matters", "A price far below its normal range is \"on sale\" by its own standards; far above is \"pricey\"."],
    ["Why you'd use it", `Planning to buy ${r.metal.toLowerCase()}? ${r.signal === "BUY" ? "BUY means it's cheaper than usual for this period, so it may be a good moment." : r.signal === "SELL" ? "SELL means it's dearer than usual, so you might wait, or sell some if you own it." : "HOLD means it's at a normal price: no rush either way."} ` +
                         "Comparing the five cards shows which metal is the best deal right now."],
    ["How to read it", `z = ${z} means the price is ${r.z == null ? "–" : Math.abs(r.z).toFixed(2)} σ ${r.z < 0 ? "below" : "above"} its average. ` +
                       "The 1h arrow is the ETF's move over its last hour of trading."],
  ];
  return `<div class="grid2">${rows.map(([k, v]) => `<div><b>${k}:</b> ${v}</div>`).join("")}</div>`;
}
let hovered = null, selected = null, hideTimer = null;

// ---- "Then vs now": what each metal cost back then, and the % change since (worked out in src/lookback.py).
const SHORT = { "24 hours ago": "24h", "30 days ago": "30d", "6 months ago": "6mo", "1 year ago": "1y",
                "5 years ago": "5y", "20 years ago": "20y" };
function when(iso, long, timed) {     // "2006-12-22T00:00" -> "Dec 22, 2006";  a minute price -> "Mon Dec 21, 23:58"
  if (!iso) return "";
  const d = new Date(iso);
  if (timed === undefined) timed = !iso.endsWith("T00:00");
  if (timed) return d.toLocaleString("en-US", { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).replace(",", "") + (long ? " ET" : "");
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) + (long ? " close" : "");
}
function chg(c) {
  if (c == null) return '<span class="chg none">No data</span>';
  return `<span class="chg ${c >= 0 ? "up" : "down"}">${c >= 0 ? "▲" : "▼"} ${sign(c.toFixed(2))}%</span>`;
}
function calc(r, lb, x) {             // the hover text on one big card: the full sum, with real numbers
  if (x.price == null) return `${r.metal}: no price for ${when(x.target)}. ${B.source === "etf" ? r.ticker + " only started trading on " + when(lb.first) : "The data only starts on " + when(lb.first)}, so there is nothing to compare with.`;
  const worth = Math.round(1000 * lb.now / x.price).toLocaleString();
  return `${r.metal} ${x.label}: ${money(r, x.price)} (${when(x.date, true, x.minute)}). Now: ${money(r, lb.now)}. ` +
         `Change = (${money(r, lb.now)} − ${money(r, x.price)}) ÷ ${money(r, x.price)} × 100 = ${sign(x.change.toFixed(2))}%. ` +
         `So $1,000 of ${B.source === "etf" ? r.ticker : r.metal.toLowerCase()} bought then would be worth about $${worth} today.`;
}
function mini(r) {                    // hover strip: "now" first, then the six past prices
  const lb = r.lookback;
  const name = r.metal + (B.source === "etf" ? " (" + r.ticker + ")" : "");
  const now = `<div class="now"><div class="l">${name} now${B.source === "futures" ? " (futures)" : ""}</div><div class="p">${money(r, lb ? lb.now : r.price)}</div>` +
              `<div class="l">${lb ? when(lb.now_time, true) : ""}</div></div>`;
  if (!lb) return `<div class="mini">${now}</div>`;
  return `<div class="mini">${now}${lb.rows.map(x => `<div><div class="l">${x.label}</div>` +
    `<div class="p">${x.price == null ? "–" : money(r, x.price)}</div>${chg(x.change)}</div>`).join("")}</div>`;
}
function explain() {                  // open the hover strip for the hovered card (not for the one whose menu is open)
  const r = hovered && hovered !== selected && snap.metals.find(m => m.metal === hovered);
  const hov = document.getElementById("hov"), wasOpen = hov.classList.contains("open");
  if (r) document.getElementById("hovbox").innerHTML = mini(r);   // when closing, keep the old row so it fades out
  hov.classList.toggle("open", !!r);
  if (wasOpen !== !!r) fit(330);
}
function hoverOn(metal) { clearTimeout(hideTimer); hovered = metal; explain(); }
function hoverOff() {                 // short delay, so moving from one card to the next doesn't flicker shut
  clearTimeout(hideTimer);
  hideTimer = setTimeout(() => { hovered = null; explain(); }, 150);
}
// Where the live price came from, and whether a second, independent source agrees.
function srcNote(r) {
  if (B.source !== "futures" || !r.via) return "";
  const from = r.via === "Swissquote"
    ? "Live price from <b>Swissquote</b> (backup: gold-api.com didn't answer)."
    : "Live price from <b>gold-api.com</b>.";
  const c = r.check;
  const check = !c
    ? (r.metal === "Copper" ? " No second source for copper (Swissquote doesn't quote it)." : " Cross-check loading…")
    : ` Cross-check: <b>${c.source}</b> says ${money(r, c.price)}` +
      (c.bid != null ? ` (bid ${money(r, c.bid)} / ask ${money(r, c.ask)})` : "") +
      `, ${Math.abs(c.diff_pct) < 0.005 ? "the same" : sign(c.diff_pct.toFixed(2)) + "% apart"} ` +
      (c.agree ? "<span class='ok'>✓ agree</span>" : "<span class='bad'>⚠ more than 0.5% apart</span>");
  return `<div class="pnote src" title="difference % = (our price − ${c ? c.source : "second source"} price) ÷ its price × 100. Two good live sources usually agree within about 0.1%.">${from}${check}</div>`;
}
function panel(animate) {             // the drop-down menu for the clicked card
  const drop = document.getElementById("drop"), box = document.getElementById("panel");
  const r = selected && snap.metals.find(m => m.metal === selected);
  if (!r) { drop.classList.remove("open"); return; }
  const lb = r.lookback;
  const futNote = B.source === "futures" && lb
    ? ` Compared on futures prices (now ${money(r, lb.now)}, ${when(lb.now_time, true)}), so old and new prices come from the same place; the card above shows the live spot price.` : "";
  const cards = lb ? lb.rows.map((x, i) => `<div class="tc" data-label="${x.label}" style="animation-delay:${i * 45}ms" title="${calc(r, lb, x)} Click to see every ${{"24 hours ago": "hour", "30 days ago": "day", "6 months ago": "month", "1 year ago": "month"}[x.label] || "year"} up to now.">` +
      `<div class="l">${x.label.charAt(0).toUpperCase() + x.label.slice(1)}</div>` +
      `<div class="p">${x.price == null ? "–" : money(r, x.price)}</div>${chg(x.change)}` +
      `<div class="d">${x.price == null ? "started " + when(lb.first) : when(x.date, false, x.minute)}</div></div>`).join("")
    : "<div class='pnote'>History is still loading; it appears within a minute.</div>";
  box.innerHTML = `<div class="phead"><img src="${B.icons[r.metal]}" alt=""><div>` +
      `<div class="t">${r.metal}${B.source === "etf" ? " (" + r.ticker + ")" : ""}: then vs now</div>` +
      `<div class="s">Price now ${money(r, r.price)} · ${r.signal}${r.z == null ? "" : " (z " + sign(r.z.toFixed(2)) + ")"}</div></div>` +
      `<button class="x" title="Close (Esc)" onclick="toggle(null)">×</button></div>` +
      srcNote(r) +
      `<div class="tvn${animate ? " anim" : ""}">${cards}</div>` +
      `<div class="pnote"><b>Formula:</b> change % = (price now − price then) ÷ price then × 100, so +100% = doubled, −50% = halved. ` +
      `"24 hours ago" is the price at that exact minute; older ones are that day's closing price (or the last trading day before). ` +
      `Hover a card for the full sum.${futNote}</div>` +
      `<div class="psec">How its ${r.signal} signal is worked out</div>` + cardTip(r);
  // Point the little arrow at the clicked card.
  const card = document.querySelector(`.m[data-metal="${r.metal}"]`);
  if (card) box.style.setProperty("--caret", (card.offsetLeft + card.offsetWidth / 2 - 8) + "px");
  drop.classList.add("open");
}
// Resize this frame to fit its content on every animation frame while the menu slides open or shut.
// (Streamlit grows the frame on its own, but it can't tell when the content got smaller, so we set it here;
// changing the size makes Streamlit measure again and agree with us.)
function fit(ms) {
  const fe = window.frameElement, end = performance.now() + ms;
  if (!fe) return;
  const step = () => {
    const cs = getComputedStyle(document.body);
    const h = Math.ceil(document.body.getBoundingClientRect().height + parseFloat(cs.marginTop) + parseFloat(cs.marginBottom));
    fe.style.height = h + "px";
    if (performance.now() < end) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
function toggle(metal) {
  selected = selected === metal ? null : metal;
  render(); panel(true); fit(550);
}
document.addEventListener("keydown", e => { if (e.key === "Escape" && selected && !(HP && HP.getElementById("mri-hist"))) toggle(null); });
// ---- Pop-up window for one then-vs-now card: every step from "then" up to now.
// It's drawn on the MAIN page (window.parent), not inside this small frame, so it can cover the whole window,
// styled like the other pop-up windows (red dot = close, green dot, centred title, Download on the right).
const STEP_NAME = { hour: "hour", day: "day", month: "month", year: "year" };
const STEP_TITLE = { hour: "hour by hour", day: "day by day", month: "month by month", year: "year by year" };
const HP = (() => { try { return window.parent.document; } catch (e) { return null; } })();
function histTheme() {
  return LIGHT
    ? { card: "#ffffff", nested: "#f0f0f2", text: "#1d1d1f", muted: "#6e6e73", border: "rgba(0,0,0,0.1)", focus: "#2f6fe0", hover: "#e8e8ed", up: "#0a7d1c", down: "#c62828" }
    : { card: "#1f1f1f", nested: "#262626", text: "#e6e6e6", muted: "#9a9a9a", border: "rgba(255,255,255,0.1)", focus: "#4c8dff", hover: "#2c2c2c", up: "#3ccf5a", down: "#ff6b6b" };
}
function histStyle() {
  const T = histTheme();
  let st = HP.getElementById("mri-hist-style");
  if (!st) { st = HP.createElement("style"); st.id = "mri-hist-style"; HP.head.appendChild(st); }
  st.textContent = `
  .mri-ov { position: fixed; inset: 0; z-index: 1000100; display: flex; align-items: center; justify-content: center;
            background: rgba(0,0,0,0.45); backdrop-filter: blur(2px); opacity: 0; transition: opacity 0.2s ease;
            font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }
  .mri-ov.show { opacity: 1; }
  .mri-win { width: min(920px, 94vw); max-height: 86vh; display: flex; flex-direction: column; background: ${T.card};
             border: 1px solid ${T.border}; border-radius: 20px; overflow: hidden; box-shadow: 0 30px 80px rgba(0,0,0,0.45);
             transform: translateY(16px) scale(0.97); transition: transform 0.28s ease; }
  .mri-ov.show .mri-win { transform: none; }
  .mri-bar { position: relative; padding: 12px 120px; background: ${T.nested}; border-bottom: 1px solid ${T.border}; text-align: center; }
  .mri-dot { position: absolute; top: 50%; width: 13px; height: 13px; margin-top: -6.5px; border-radius: 50%; border: none; padding: 0; }
  .mri-red { left: 20px; background: #ff5f57; cursor: pointer; }
  .mri-red:hover::after { content: "×"; position: absolute; inset: 0; font-size: 11px; line-height: 13px; color: #6b0b05; font-weight: 700; }
  .mri-green { left: 42px; background: #28c840; }
  .mri-title { font-size: 0.95rem; font-weight: 600; color: ${T.text}; }
  .mri-dl { position: absolute; right: 18px; top: 50%; transform: translateY(-50%); background: transparent; border: none;
            color: ${T.text}; font-weight: 600; font-size: 0.9rem; cursor: pointer; font-family: inherit; }
  .mri-dl:hover { color: ${T.focus}; }
  .mri-body { padding: 16px 22px 20px; overflow: auto; color: ${T.text}; font-size: 0.9rem; }
  .mri-sum { color: ${T.muted}; line-height: 1.55; margin-bottom: 12px; }
  .mri-sum b { color: ${T.text}; }
  .mri-chart { background: ${T.nested}; border-radius: 12px; padding: 6px 8px 2px; margin-bottom: 14px; }
  .mri-chart svg { width: 100%; height: auto; display: block; }
  .mri-t { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
  .mri-t th { text-align: left; font-size: 0.75rem; color: ${T.muted}; font-weight: 600; padding: 6px 10px;
              border-bottom: 1px solid ${T.border}; position: sticky; top: -16px; background: ${T.card}; }
  .mri-t td { padding: 7px 10px; border-bottom: 1px solid ${T.border}; }
  .mri-t .r { text-align: right; }
  .mri-t tr:hover td { background: ${T.hover}; }
  .mri-t tr.then td { background: rgba(76,141,255,0.12); }
  .mri-t tr.then td:first-child { box-shadow: inset 3px 0 0 ${T.focus}; }
  .mri-t .sm { color: ${T.muted}; font-size: 0.78rem; margin-left: 6px; }
  .mri-tag { font-size: 0.66rem; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: ${T.focus};
             border: 1px solid ${T.focus}; border-radius: 6px; padding: 1px 6px; margin-left: 8px; }
  .mri-up { color: ${T.up}; font-weight: 600; } .mri-down { color: ${T.down}; font-weight: 600; } .mri-na { color: ${T.muted}; }`;
  return T;
}
function rowName(step, x) {           // what the first column says for one row
  const d = new Date(x.time);
  const full = when(x.time, true, step === "hour" || (x.kind === "now" && !x.time.endsWith("T00:00")));
  if (x.kind === "step" && step === "day")   // weekday too, so weekend gaps make sense: "Tue, Dec 22, 2026"
    return d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric" });
  if (x.kind !== "step" || step === "hour") return full.replace(" close", "");
  const closeDay = d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
  const name = step === "month" ? d.toLocaleDateString("en-US", { month: "long", year: "numeric" }) : String(d.getFullYear());
  return `${name}<span class="sm">close ${closeDay}</span>`;
}
function pct(v) {
  if (v == null) return '<span class="mri-na">–</span>';
  return `<span class="${v >= 0 ? "mri-up" : "mri-down"}">${v >= 0 ? "▲" : "▼"} ${sign(v.toFixed(2))}%</span>`;
}
function histChart(h, T, r) {         // a small line chart of the path, x spaced by real time
  const W = 860, H = 170, L = 70, R = 14, TOP = 14, BOT = 26;
  const pts = h.rows.map(x => ({ t: new Date(x.time).getTime(), p: x.price, x }));
  const t0 = pts[0].t, t1 = pts[pts.length - 1].t || t0 + 1;
  const lo = Math.min(...pts.map(q => q.p)), hi = Math.max(...pts.map(q => q.p)), pad = (hi - lo) * 0.08 || 1;
  const X = t => L + (W - L - R) * (t1 > t0 ? (t - t0) / (t1 - t0) : 1);
  const Y = p => TOP + (H - TOP - BOT) * (1 - (p - (lo - pad)) / (hi - lo + 2 * pad));
  const line = pts.map(q => `${X(q.t).toFixed(1)},${Y(q.p).toFixed(1)}`).join(" ");
  const area = `${X(pts[0].t)},${H - BOT} ${line} ${X(pts[pts.length - 1].t)},${H - BOT}`;
  const dots = pts.map(q => {
    const big = q.x.kind !== "step";
    return `<circle cx="${X(q.t).toFixed(1)}" cy="${Y(q.p).toFixed(1)}" r="${big ? 5 : 3}" fill="${big ? T.focus : T.card}" stroke="${T.focus}" stroke-width="2">` +
           `<title>${rowName(h.step, q.x).replace(/<[^>]+>/g, " ")}: ${money(r, q.p)}</title></circle>`;
  }).join("");
  const lab = (y, v) => `<text x="${L - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="${T.muted}">${money(r, v)}</text>`;
  const grid = y => `<line x1="${L}" x2="${W - R}" y1="${y}" y2="${y}" stroke="${T.border}"/>`;
  const xl = (x, s, a) => `<text x="${x}" y="${H - 8}" text-anchor="${a}" font-size="11" fill="${T.muted}">${s}</text>`;
  return `<svg viewBox="0 0 ${W} ${H}">${grid(Y(hi))}${grid(Y(lo))}${lab(Y(hi), hi)}${lab(Y(lo), lo)}` +
         `<polygon points="${area}" fill="${T.focus}" opacity="0.10"/>` +
         `<polyline points="${line}" fill="none" stroke="${T.focus}" stroke-width="2" stroke-linejoin="round"/>${dots}` +
         `${xl(L, when(h.then_time, false, h.step === "hour"), "start")}${xl(W - R, "now", "end")}</svg>`;
}
function closeHistory() {
  const ov = HP && HP.getElementById("mri-hist");
  if (!ov) return;
  ov.classList.remove("show");
  HP.removeEventListener("keydown", histKey, true);
  document.removeEventListener("keydown", histKey, true);
  setTimeout(() => ov.remove(), 220);
}
function histKey(e) { if (e.key === "Escape") { e.stopPropagation(); closeHistory(); } }
async function openHistory(metal, label) {
  if (!HP) return;
  closeHistory();
  const T = histStyle();
  const r = snap.metals.find(m => m.metal === metal) || { metal };
  const name = metal + (B.source === "etf" ? " (" + r.ticker + ")" : "");
  const ov = HP.createElement("div");
  ov.id = "mri-hist"; ov.className = "mri-ov";
  ov.innerHTML = `<div class="mri-win" role="dialog" aria-label="${name} ${label}">
      <div class="mri-bar"><button class="mri-dot mri-red" title="Close (Esc)"></button><span class="mri-dot mri-green"></span>
      <div class="mri-title">${name} · ${label} → now</div><button class="mri-dl" disabled>Download</button></div>
      <div class="mri-body"><div class="mri-sum">Loading…</div></div></div>`;
  HP.body.appendChild(ov);
  requestAnimationFrame(() => ov.classList.add("show"));
  ov.addEventListener("click", e => { if (e.target === ov) closeHistory(); });   // click outside the window
  ov.querySelector(".mri-red").onclick = closeHistory;
  HP.addEventListener("keydown", histKey, true);
  document.addEventListener("keydown", histKey, true);
  let h;
  try {
    // The lists are normally there already; right after the page opens, wait up to 15 s for them.
    for (let i = 0; i < 60 && !h; i++) {
      const box = readFeed("history");
      if (box && box.source === B.source) h = box.metals[metal][label];
      else await new Promise(done => setTimeout(done, 250));
    }
    if (!h) throw new Error("no answer yet, try again in a moment");
    if (h.error) throw new Error(h.error);
  } catch (e) {
    ov.querySelector(".mri-body").innerHTML = `<div class="mri-sum">Couldn't load the list (${e.message}).</div>`;
    return;
  }
  const step = h.step, total = (h.now - h.then) / h.then * 100;
  const hiRow = h.rows.reduce((a, b) => (b.price > a.price ? b : a)), loRow = h.rows.reduce((a, b) => (b.price < a.price ? b : a));
  const plain = x => rowName(step, x).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  ov.querySelector(".mri-title").textContent = `${name} · ${label} → now, ${STEP_TITLE[step]}`;
  const rows = [...h.rows].reverse();   // newest first, like the other tables
  const table = `<table class="mri-t"><thead><tr><th>${STEP_NAME[step][0].toUpperCase() + STEP_NAME[step].slice(1)}</th>` +
      `<th class="r">Price (${h.unit})</th><th class="r">Change vs previous ${STEP_NAME[step]}</th><th class="r">Change from here to now</th></tr></thead><tbody>` +
      rows.map(x => `<tr class="${x.kind}"><td>${rowName(step, x)}${x.kind === "then" ? `<span class="mri-tag">${label}</span>` : x.kind === "now" ? '<span class="mri-tag">Now</span>' : ""}</td>` +
        `<td class="r">${money(r, x.price)}</td><td class="r">${pct(x.chg_prev)}</td><td class="r">${x.kind === "now" ? '<span class="mri-na">–</span>' : pct(x.chg_now)}</td></tr>`).join("") +
      `</tbody></table>`;
  ov.querySelector(".mri-body").innerHTML =
    `<div class="mri-sum">From <b>${money(r, h.then)}</b> (${when(h.then_time, true, step === "hour")}) to <b>${money(r, h.now)}</b> now: ${pct(total)}. ` +
    `Highest <b>${money(r, hiRow.price)}</b> (${plain(hiRow)}), lowest <b>${money(r, loRow.price)}</b> (${plain(loRow)}). ` +
    `Each row is the last price of that ${STEP_NAME[step]} (its "close"); the highlighted row is the ${label} price on the card.` +
    `${h.note ? " " + h.note : ""}</div><div class="mri-chart">${histChart(h, T, r)}</div>${table}`;
  const dl = ov.querySelector(".mri-dl");
  dl.disabled = false;
  dl.onclick = () => {                // save the list as a CSV file (opens in Excel / Numbers / Sheets)
    const csv = ["Time (ET),Price,Change vs previous %,Change to now %,Row"].concat(h.rows.map(x =>
      [x.time.replace("T", " "), x.price, x.chg_prev == null ? "" : x.chg_prev.toFixed(4), x.chg_now.toFixed(4), x.kind].join(","))).join("\n");
    const a = HP.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = `${metal.toLowerCase()}_${label.replace(/ /g, "_")}_${B.source}.csv`;
    HP.body.appendChild(a); a.click(); a.remove();
  };
}
document.getElementById("panel").addEventListener("click", e => {
  const c = e.target.closest(".tc");
  if (c && selected) openHistory(selected, c.dataset.label);
});

function render() {
  const extra = (Date.now() - fetchedAt) / 1000;
  document.getElementById("board").innerHTML = snap.metals.map(r => {
    const age = r.price_source === "last close" ? "last close " + r.time
      : r.price_source ? Math.round(r.age_s + extra) + "s ago" + (r.live ? "" : " · market closed") : "no price yet";
    const ageText = r.age_s != null && r.age_s + extra > 5400 && r.price_source !== "last close"
      ? "last trade " + r.time.slice(5, 16).replace("T", " ") + " ET" : age;
    const ch = r.change_24h == null ? "" : ` · ${sign((r.change_24h * 100).toFixed(2))}% 24h`;
    const z = r.z == null ? "" : ` z ${sign(r.z.toFixed(2))}`;
    const label = B.source === "etf" ? `${r.ticker} <span>${r.unit}</span>` : `<span>${r.unit}</span>`;
    return `<div class="m${selected === r.metal ? " sel" : ""}" data-metal="${r.metal}"><img src="${B.icons[r.metal]}" alt="${r.metal}">
      <div><div class="name"><span class="live ${r.live && (isOnline() || lastOk === null) ? "" : "off"}"></span><b>${r.metal}</b> ${label}</div>
      <div class="prow"><span class="price">${money(r, r.price)}</span>${hourChip(r.etf_hour)}</div>
      <div class="sub"><span class="badge" style="background:${COLORS[r.signal] || "#5a5a5a"}">${r.signal}</span>${z}${ch}</div>
      <div class="sub">${ageText}</div></div></div>`;
  }).join("");
  document.querySelectorAll(".m").forEach(el => {
    el.onmouseenter = () => hoverOn(el.dataset.metal);
    el.onmouseleave = hoverOff;
    el.onclick = () => toggle(el.dataset.metal);
  });
  explain();
}
document.getElementById("board").onmouseleave = hoverOff;
render();
fit(400);   // a new frame starts at the browser's default 150 px; shrink it to the cards right away
watchFeed("board_key", B.key, d => {
  snap = d.board; fetchedAt = Date.now();
  if (selected) panel(false);   // new numbers in the open menu, without replaying the animation
});
setInterval(render, 1000);
</script></body></html>
"""
