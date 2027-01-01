# 6. The dashboard (`app.py`)

Run it with `streamlit run app.py`, then open http://localhost:8501.

## How Streamlit works
Every time you change a control, Streamlit **re-runs the whole `app.py` from top to bottom**,
with the new values. So the code reads like a recipe:

```python
metals = st.multiselect("Metals to show", METALS, default=["Gold", "Silver"])  # 1. show a control
shown = view[metals]                                                           # 2. read what's chosen
st.plotly_chart(curves_chart(shown, ...))                                      # 3. draw the result
```

Re-running everything would mean re-downloading prices on every click, so two caches prevent that:

| Code | Remembers | For |
|---|---|---|
| `@st.cache_data(ttl=900)` on `load_prices` | price history | 15 minutes |
| `@st.cache_data(ttl=55)` on `load_live` | live spot prices | 55 seconds |

`ttl` means "time to live": after that, the saved answer expires and fresh data is fetched.
This is how the app **keeps monitoring prices**.

## Live streaming: no page refresh
A normal Streamlit page only changes when Python re-runs the script, and a re-run redraws everything.
To make prices flow in **without** that, the top of the page is a **live panel** (`src/live_panel.py`):
a small web page with its own JavaScript, embedded with `st.iframe`.

```
gold-api.com ─(every 10 s)─► recorder thread (src/live.py) ─► memory + data/live_ticks.csv
Yahoo 1-min bars ─────────────────────────┐            │
                                          ▼            ▼
               price_feed() in app.py (every 5 s, one per visitor)
                                          │  Streamlit's own connection to your browser
                                          ▼
               a hidden box on the page (src/live_feed.py)
                                          │  the panel's JavaScript looks once a second
                                          ▼
               Plotly.extendTraces adds only the new points
```

1. When the page loads, Python bakes the data so far (the "seed") into the panel.
2. Each delivery repeats the last 15 minutes, and the panel keeps only what's **newer than its last point**.
   After a pause (say your laptop slept), the delivery goes back to before the pause, so there's no gap.
3. New points are appended with `Plotly.extendTraces`. Nothing is redrawn, so your zoom and hover stay put.

**What's in the panel:**
- **Status line**: a green ● LIVE, "checked 3 s ago". It turns red with "Reconnecting…" if nothing new has arrived for 30 s.
- **Spot cards**: price, % change since the first reading on the chart, the exact time of the price, and a
  "seconds ago" counter that ticks every second.
- **1-minute chart** (last 24 h) of the selected metals, extended when new prices arrive.
- **Live ratio** against its rolling average and the BUY/SELL lines, with a live z-score and signal badge.
- **Live spot line**: every recorded gold-api.com reading.

**Why a hidden box and not the API?** The panel used to ask the API at `http://127.0.0.1:8000`. That address means
"this same computer", so it can't work on a public website: each visitor's browser would look on the visitor's own
computer. Streamlit's connection reaches every visitor, wherever the app runs.

**Starting the API for you:** `start_api()` (cached with `@st.cache_resource`, so it runs once) starts the
FastAPI app in a background thread on port 8000. If something is already listening there (for example, you ran
`uvicorn api:app` yourself), it uses that instead.

The panel is built **outside** the re-calculating part of the page, so it's only rebuilt when you change a control.

## The graphs re-calculate by themselves
There's no button or setting for this. The graph windows (compare, ratio, forecast) re-calculate
**every 30 seconds on their own**, without your browser refreshing.

How: everything below the live window is one Python function, `dashboard()`, wrapped in a Streamlit
**fragment**: `st.fragment(run_every=30)(dashboard)()`. A fragment is a piece of the page that Streamlit can
re-run on its own. Every 30 s it re-runs just that function: new prices in, graphs redrawn. The controls and
the live window above stay as they are. Your zoom on a graph is kept (Plotly's `uirevision`).

Why 30 s and not every second? The minute prices are re-downloaded at most once a minute (see the cache
table above), so re-calculating faster would mostly redraw the same numbers. The live window and the board
are the parts that update every few seconds. The line under the live window shows how fresh the newest price is.

## Page layout: one page, no sidebar
Everything is on a single scrolling page, in bordered **windows** (`st.container(border=True)`).

```
┌ Controls: STICKY HEADER, stays at the top while you scroll ────────┐
│ price source · metals · date span                                    │
│ ratio (from your metals) · average window · BUY/SELL ±σ              │
└──────────────────────────────────────────────────────────────────────┘
┌ All metals: live price and signal (5 cards, update by themselves) ┐
┌ Live prices (streams, never refreshes) ─────────────────────┐
┌ Compare metals ── curves chart (click a day → hour by hour), Metal X/Y + scatter ┐
┌ Ratio and signal ── cards, ratio chart (click a day → hour by hour), z-score chart ┐
┌ Forecast σ ── its own controls, cone + most-likely / calm / stormy lines, backtest ┐
┌ Compare sources ── every source's price per metal, gaps, spread, gap-over-time chart ┐
▸ How it works (click to open)
```

### Icons instead of emojis
Every heading and metal card uses a simple flat SVG picture from `assets/icons/`: one ingot per metal
(with its chemical symbol: Au, Ag, Pt, Pd, Cu) and one line icon per section. `icon_uri()` reads a file
and turns it into a **data URI** (the picture's bytes written into the page as text), and `heading()` puts
the picture in front of the heading text. SVG is a text format for drawings, so the icons stay sharp at any size.

### The all-metals board
A row of five cards right under the controls (`build_board_html` in `src/live_panel.py`). Each card shows:
the metal's icon, its **live spot price** (pulsing green dot = live), the change over 24 hours, how many
seconds ago the price was published, and a **BUY / HOLD / SELL** badge with its z-score.

The signal is your rule applied to each metal's **own** price:
`z = (live price − rolling average) ÷ σ`, using the window and threshold from the controls.
z below −threshold → BUY (unusually cheap); above +threshold → SELL (unusually expensive).
The average and σ come from daily futures history (`board_snapshot` in `src/live.py`). The board gets new
numbers from the hidden box every 5 s and re-draws itself every second, without refreshing the page.

**The small arrow beside the price** (for example `▼ -1.6% GLD 1h`) is the metal's **ETF** change over the
last hour: the newest 1-minute ETF price compared with the one 60 minutes before it (`etf_hour_change` in
`src/live.py`). A green up-arrow means the ETF rose, a red down-arrow means it fell; the number is always in
plain text so you don't need to see colour to read it. Hover it for the exact times.

*Why ETFs, and why "last trading hour"?* The big price is the 24-hour spot price, but ETFs (GLD, SLV, PPLT,
PALL, CPER) are what most people actually buy, and they only trade 9:30–16:00 New York time. Outside those
hours there are no new ETF trades, so the arrow shows the **last hour the market was open** (e.g. 15:00→16:00)
and the tooltip says "market closed". The ETF minute prices are re-downloaded at most once a minute.

### Green halo on the latest point
Every time-series graph has a green dot on its newest point, with a ring that grows and fades every 1.6 s.
- `add_halo()` adds a one-point trace with a `uid` starting with `halo`.
- Plotly gives each trace's SVG group the class `trace scatter trace` followed by the uid, so one CSS rule,
  `g[class*="tracehalo"] path.point { animation: halo 1.6s infinite }`, animates the ring's outline width and fade.
- In the live window, the halos **move** with the data: after new points arrive, `Plotly.restyle` slides each
  halo to the newest point.

### All metal pairs
Every graph and description follows the metals you pick. For example, choosing Platinum over Palladium makes the
ratio caption say "BUY: the ratio is unusually low, so Platinum is cheap compared with Palladium". All 20
pairs were tested on both price sources.

### How the sticky header works
1. The controls container gets a key: `st.container(border=True, key="controls")`.
   Streamlit turns the key into a CSS class on that element: `st-key-controls`.
2. A small `<style>` block (added with `st.html`) makes it **sticky**: "scroll normally, but once you
   reach this distance from the top, stay there". `top: 3.75rem` is the height of Streamlit's own top bar,
   so the header pins just below it.
3. `z-index: 999` keeps it above the graphs, a solid background stops the graphs showing through,
   and a soft shadow shows where the header ends.

Two lessons from getting this to work (both found by screenshotting the real page with a test browser):
- **A sticky element can only travel inside its parent.** Streamlit wraps the controls in an extra box of
  exactly the same height, so making the controls themselves sticky did nothing: there was no room to move.
  The rule therefore targets the wrapper, `div:has(> .st-key-controls)`, whose parent is the whole tall page.
  (`:has(> X)` means "a div that directly contains X".)
- **Never write anything that looks like an HTML tag inside the `<style>` block, even in a comment.**
  A comment containing `trace` + `<uid>` made Streamlit's safety filter (which blocks code hidden in pages)
  delete the entire style block. That one comment was why neither the sticky header nor the halo pulse worked.

### The look: copied from the Draftor site
The page is styled like the Draftor site: a dark charcoal page (#181818), slightly
lighter cards (#1f1f1f) with thin faint borders and 12 px rounded corners, inner boxes in #262626, light grey text
(#e6e6e6), muted grey descriptions (#9a9a9a), a blue accent (#4c8dff) and the computer's own system font. The top
has Draftor's small uppercase label ("METAL RATIO INDEX") over a big title.
- `.streamlit/config.toml` sets the theme colours and font for Streamlit's own parts (sliders, dropdowns, buttons).
  Only a dark theme is set, because Draftor is dark-only. The file is read when the server starts: restart
  `streamlit run` after changing it.
- The `<style>` block in `app.py` styles the rest: the windows (`st.container(key="win_...")` becomes the CSS
  class `st-key-win_...`), the number boxes, the header, the Sources list.
- The same colours are written into `THEME_CSS` in `src/live_panel.py` for the board and the live window,
  because those are separate little pages (iframes) that can't see the main page's styles.
- Graphs get a transparent background, faint grid lines and the same font in `style()`.

### Top bar: title, About Me and light/dark mode
- **One bar at the very top**, like Draftor's navigation: **METAL RATIO INDEX** on the left; **About Me** and the
  **sun / moon button** on the right. It stays at the top when you scroll, and the controls stick right under it.
  The title's left edge and the button's right edge line up exactly with the page content below.
- **Streamlit's own top bar is hidden** (it held the "Deploy" button and a ⋮ menu, which are developer tools, not
  part of the app). Two layers: `toolbarMode = "viewer"` in `.streamlit/config.toml` hides the developer buttons, and
  the page CSS hides the bar itself (`header[data-testid="stHeader"] {display: none}`) and removes the space it
  reserved (`.stMainBlockContainer {padding-top: 0}`).
- How the bar is built: `st.container(key="topbar", horizontal=True, vertical_alignment="center")` puts the three
  items in one row; the title stretches (`width="stretch"`) and pushes the other two to the right edge. CSS makes the
  bar sticky (`top: 0`), gives it the page colour across the full window width (a wide `box-shadow`) and a thin line
  underneath.
- **About Me** is the same link and folder icon as on Draftor: it opens the biography site in a new tab.
- The **sun / moon button** copies the biography site's theme button (the same icons). Dark mode is Draftor's
  palette; light mode is the biography site's light grey. `apply_theme()` remembers **this visitor's** choice
  (`src/visitor_theme.py`) and starts a fresh run (`st.rerun()`), because Streamlit sends the colours at the start
  of each run. Other visitors keep their own theme. The choice is also written in the page's address (`?theme=light`),
  so it's still there after a reload.
- The **browser-tab icon** is `assets/icons/favicon.png`: three ingots (gold, silver, copper) on a transparent
  background, drawn in `favicon.svg` and turned into a PNG with Chrome.

### A flush light/dark switch
Before, the parts of the page changed colour at different moments (measured: Streamlit's background at ~330 ms,
the windows at ~550 ms, the board at ~725 ms), and the board and live window were rebuilt from scratch. Now it's
one smooth cross-fade:

1. **The frames aren't rebuilt.** If a frame's HTML is exactly the same as last run, the browser keeps it. So the
   board's and live window's starting data is kept per visitor (`stable_seed()` in `app.py`) and only rebuilt when
   a control they depend on changes, not on a theme switch. They keep fetching new prices on their own anyway.
2. **The frames follow the theme themselves.** The page CSS sets `--mri-theme: dark | light`; each frame checks it
   8 times a second (`watchTheme()` in `src/live_panel.py`) and switches its colours (the live window also
   re-colours its graphs with `Plotly.relayout`).
3. **One cross-fade for everything.** A small script on the page (bottom of `app.py`) uses the browser's
   **View Transitions** feature: on the click, the browser keeps showing a picture of the old page; the script waits
   until the new theme is fully in place (marker flipped, Streamlit finished re-running, frames switched), then the
   browser fades the old picture into the new page in 0.45 s. Measured: everything is switched at ~560 ms, then a
   single fade until ~1050 ms.
4. **No dimming.** Streamlit normally greys out the page while it re-runs; `[data-stale="true"] {opacity: 1}` turns
   that off.

*Lesson learned:* while a view transition shows its picture, the browser pauses `requestAnimationFrame`, so the
script waits with `setTimeout` instead (the first version used `requestAnimationFrame`, never finished, and the
browser cancelled it after 4 s). Browsers without View Transitions still get a 0.4 s colour fade on every element.

### Pop-up windows (tables and hour by hour)
Tables and the hour-by-hour view open in a **window over the page**, like the Resume window on the biography site:
the page dims, and a rounded window opens with a title bar: **red dot = close**, green dot, the title in the middle,
and **Download** (saves the table as a CSV file, which opens in Excel or Numbers) on the right.
- "Open ... table" buttons replace the old fold-out tables. Clicking a day on a graph opens its hour-by-hour window.
- It's Streamlit's `st.dialog`, restyled with CSS: the red dot is Streamlit's own close button, so it really closes.
  You can also click outside the window or press Esc.
- The graphs re-run every 30 s, so the open window is remembered in `st.session_state.window` and re-opened on each
  run until you close it (`close_window()`). Closing it also clears the clicked point, so you can click the same
  day again.

### Hover to learn
Every window title has a grey description with a **(?)** at the end, and so does every number box and chart
heading. Hover it to get the same six parts each time, written for a high-school reader:
**What it shows · Formula · Right now** (each letter = today's actual number) **· Why it matters · Why you'd use it
· How to read it.** "Why you'd use it" is a real situation where the number helps you decide something (e.g. "planning
to buy silver this month? ..."). Any explanation that uses **σ** also defines it: σ (sigma, the standard deviation) =
how far a value usually strays from its average.
- The text lives in `src/explain.py`: one small function per thing, which takes today's numbers and returns
  the explanation. `app.py` passes it to Streamlit's `help=` argument.
- In the live window, each graph title has an **(i)**: hover for the same six parts.
- On the board, hover a card: the strip under the cards explains that metal with its own numbers. (A pop-up
  can't spill out of the board's small frame, so the explanation gets its own space.)
- Graph tooltips also say what a value means, e.g. "87.23 → 1 Gold = 87.23 Silver" or "z = +2.3 σ from the average".

### Then vs now (hover or click a board card)
Each board card also knows what that metal cost **24 hours, 30 days, 6 months, 1 year, 5 years and 20 years ago**.

- **Hover a card:** the card glows blue and a strip slides open under the cards: first that metal's price **now**
  (outlined in blue), then its six past prices, each with its change since then (green ▲ = higher now, red ▼ =
  lower now). Move off the cards and it slides shut; there is no strip at all when nothing is hovered. (A short
  150 ms delay before closing stops it flickering as you move from one card to the next.)
- **Click a card:** the card lights up (blue outline, lifted a little) and a menu **slides down** under the cards,
  with a small arrow pointing at the card you clicked. The six then-vs-now cards rise in one after another; under
  them are the formula and the full "how its BUY/HOLD/SELL signal is worked out" explanation.
  Click the card again, the × button, or press **Esc** to close; click another card to switch.
- **Where the price came from** (Metal price mode): a line at the top of the menu says which source gave the
  live price (gold-api.com, or Swissquote if gold-api.com didn't answer) and what Swissquote says right now, e.g.
  "Cross-check: Swissquote says $3,602.12 (bid $3,601.87 / ask $3,602.37), −0.03% apart ✓ agree". It turns into a
  red ⚠ if the two are more than 0.5% apart. Copper has no second source (Swissquote doesn't quote it).
- **Formula:** change % = (price now − price then) ÷ price then × 100. So +100 % = doubled, −50 % = halved.
- **24 hours ago** comes from the 1-minute bars (that exact minute, shown with its time). Older ones use the daily
  close; if that day was a weekend or holiday, the last trading day before it.
- **No made-up numbers:** before the data starts (the platinum, palladium and copper ETFs began in 2010–2011) the
  card says "No data" and when the fund started.
- **Hover a card in the menu** for the full sum, e.g. "($3,598.90 − $619.10) ÷ $619.10 × 100 = +481.31 %. So
  $1,000 of gold bought then would be worth about $5,813 today."
- In futures mode the comparison uses futures prices for both "then" and "now" (same source, fair comparison);
  the board card itself shows the live spot price, so the two "now" prices can differ by a few dollars. That's why
  the hover strip says "Gold now (futures)".

**Click one of the six cards in the menu** (each glows blue when you hover it) and a window opens over the whole
page, in the same style as the other pop-up windows (red dot = close, green dot, centred title, Download on the
right). It lists every step from that moment up to now:

| Card | The window lists |
|---|---|
| 24 hours ago | hour by hour (the last price of each hour) |
| 30 days ago | day by day (each trading day's close, with its weekday) |
| 6 months ago, 1 year ago | month by month (each month's last close) |
| 5 years ago, 20 years ago | year by year (each year's last close) |

At the top: a one-line summary (start price → now, highest and lowest), then a small line chart of the path.
The list is newest first; the **Now** row is at the top and the row matching the card you clicked is highlighted
in blue at the bottom. Two change columns: *vs the previous row* (how much that hour/day/month/year moved) and
*from here to now* (what you'd have gained or lost buying at that point). Close it with the red dot, Esc, or a
click outside; the menu underneath stays open. **Download** saves the list as a CSV file.

*Why the window is drawn differently:* the board is a small frame run by JavaScript, so a click there can't open a
Streamlit (Python) pop-up. But the frame is allowed to reach the main page (the same permission it uses to resize
itself), so `openHistory()` builds the window directly on the main page, styled to match. Its numbers come from the
The lists arrive in a second hidden box, refreshed every minute (`history_feed()` in `app.py`). Other programs can use
`GET /live/history?metal=Gold&source=futures&period=6 months ago`. Both run `lookback.breakdown()`.

**How it's built.** `src/lookback.py` does the maths. `live._board_stats()` adds the result to every card's data
(once a minute), so the board's 5-second updates carry it too. Everything else happens in the board's JavaScript
(`src/live_panel.py`, `BOARD`): `mini()` draws the hover row, `hoverOn()`/`hoverOff()` slide it open and shut,
`panel()` draws the menu, `toggle()` opens and closes it.

**Two tricks worth knowing:**
- *Sliding open to "whatever height it needs".* CSS can't animate `height: auto`. Instead the menu is a grid whose
  row animates from `0fr` (nothing) to `1fr` (its full height), with `overflow: hidden` on the inside.
- *Letting the board's frame shrink again.* The board lives in an iframe set to `height="content"`. Streamlit grows
  it when the content grows, but it measures with `document.documentElement.scrollHeight`, which is never smaller
  than the frame itself, so it would never shrink back. While the menu moves, `fit()` sets the frame's height to
  the content's height on every animation frame; changing the size makes Streamlit measure again and agree.
  The same happens once when the board first loads, because a new frame starts at the browser's default 150 px.

**Why it's useful:** one price alone ("gold is $3,600") doesn't tell you if that's high or low. Side by side with
several pasts, you see the short-term wiggle and the long-term trend at once, e.g. a 1 % drop today inside a
+100 % rise over 5 years.

### Sources
Under the board, a **Sources** window lists every place the numbers come from, grouped by platform, with
clickable links (they open in a new tab): gold-api.com (one link per metal), Swissquote (one per metal, no copper), Yahoo Finance pages for every futures
contract and ETF, the ETF fund companies, the yfinance library, and background reading on the maths. Rows marked
**IN USE** feed the price source you picked. A source that isn't answering loses its highlight and says what isn't working (re-checked every 30 s). The list is in `src/references.py`; every link was checked.

### One price source for everything
**Price source** switches the whole page, not just some graphs:

| | Metal price (spot & futures) | ETF share price |
|---|---|---|
| Board | live spot from gold-api.com ($/oz, copper $/lb) | latest 1-minute ETF price (GLD, SLV, PPLT, PALL, CPER; $/share) |
| Board's average & σ | daily futures history | daily ETF history |
| Live window | futures minute prices + the gold-api spot line | ETF minute prices only (no spot line) |
| Compare, ratio, forecast | futures | ETFs |

In ETF mode, the board's green "live" dot only glows while the market is open (9:30 AM – 4:00 PM ET); otherwise
it shows the time of the last trade. The 1-hour arrow is the ETF's move in both modes (that's what it measures).

The header uses two compact rows, so it doesn't cover too much of the screen. The old **Chart style** picker
was removed: it only swapped lines for dots, which added nothing.

## Controls

| Control | What it does |
|---|---|
| **Price source** | Metal price (spot & futures) or ETF share price. Switches the whole page (see above) |
| **Metals** | Any of the five metals. **The order you pick them in sets the ratio**: the first goes on top |
| **Date span** | **1D, 5D** (1-minute bars), 1M, 3M, 6M, 1Y, 5Y, 10Y, Max, or Custom. Daily spans end with today's latest price |
| **Ratio** | Built from the metals you picked: Gold then Silver → Gold/Silver; Platinum then Silver → Platinum/Silver. With 3+ metals, choose the pair here. With 1 metal there's no ratio, and the ratio window asks for a second |
| **Average over** | Rolling window: 20, 60, 120, 252 (≈1 year) or 504 trading days |
| **Signal at ± how many σ** | The BUY/SELL threshold (default 1) |
| *(in the Forecast window)* **Forecast what?** | Only what you picked in **Metals**: each picked metal, plus their ratio when you picked two or more. Pick nothing and the window shows no graph, just a note asking you to pick a metal |
| **Method** | EWMA or Historical (see [05-forecasting.md](05-forecasting.md)) |
| **Look back** | How many days the Historical method uses |
| **From (x) / To (y)** | The forecast window |

## The windows

### Compare metals
- **One metal:** its price chart, in its own units.
- **Several metals:**
  1. **Curves chart:** all metals rescaled to start at 100, on one axis.
  2. **Scatter chart:** choose Metal X and Metal Y. Each dot is one day: X's daily % move (left–right)
     against Y's (up–down). A dashed trend line shows the overall relationship.
     - **Correlation r**: 1 = always move together, 0 = unrelated, −1 = opposite.
     - **Slope**: "when X moves 1%, Y moves on average ...%".
- **Click any day on the curves chart** to open an **Hour by hour** box under it: that day's price at every
  hour, labelled 12:00 AM, 1:00 AM, 2:00 AM, ... (New York time). Futures trade almost around the clock, so you
  see nearly 24 hours; ETFs only trade 9:30 AM – 4:00 PM. With several metals, the lines are rescaled to start
  at 100 at the day's first hour. Double-click an empty part of the chart to clear the pick.
  - *How the click works:* `st.plotly_chart(..., on_select="rerun", selection_mode="points")` re-runs the page
    with the clicked point, `clicked_day()` reads its date, and `day_view()` downloads that day's hourly prices
    (`get_hourly` in `src/data_sources.py`, cached for 10 min).
  - *Why the lines have invisible dots:* Plotly can only select **dots** (markers), not plain lines. So the
    "Lines" style adds a transparent dot on every point (`clickable()` in `app.py`); the one you click
    becomes visible, which also marks the day you picked.
  - *Limit:* Yahoo only keeps hourly prices for about the last 2 years. Older days show a message instead.

### Ratio & signal
- Five cards: current ratio, average, σ, z-score, and a **BUY / HOLD / SELL** badge.
- On **1D/5D**: the minute-by-minute ratio, with flat lines for the average, the SELL line and the BUY line.
- On daily spans: the ratio, its rolling average (dashed), the grey **HOLD zone** (average ± threshold·σ),
  green ▼ markers on BUY days and red ▲ markers on SELL days.
- **Click any day on the ratio chart** to see that day's ratio hour by hour (same as in Compare metals).
- Below it, a separate **z-score chart**, with dotted lines at ± threshold.

### Forecast σ
- **It follows your Metals pick.** Pick only Silver and it forecasts Silver's σ; pick Gold and Silver and it starts on the Gold/Silver ratio (Gold and Silver are in the list too). With no metals picked there is nothing to forecast, so it shows no graph until you choose one. Same rule for every metal.
- Four cards: trading days, typical daily move, **predicted σ for x → y**, and the 68% likely range on day y.
- If y is already in the past, a blue box says whether reality landed inside the prediction.
- **Cone chart:** recent history (about 3× as long as the forecast, at least 90 days, so the prediction gets
  room), then the shaded ±1σ / ±2σ bands widening toward y, and three kinds of **prediction lines**:
  - **Most likely (flat)** (white dashed): today's value carried forward. See "Is the flat line really a
    prediction?" in [05-forecasting.md](05-forecasting.md): yes, and it's the best-tested one.
  - **Stormy-market path** (orange) with its ±1σ lines (dashed): what the series has typically done on stormy
    days, learned from history, and the range around it using a jumpy day's σ (the most volatile 10%).
  - **Calm-market path** (green) with its ±1σ lines (dotted): the same for calm days (the calmest 10% σ).
  - A pink line shows **what actually happened**, if y is in the past.
- **Accuracy check** under the graph: on the series you picked, how often the calm/stormy path beat the flat
  line over 5 years of past forecasts (`path_accuracy()` in `src/forecast.py`, remembered for 6 hours).
- **"Prediction for y" table:** rows for calm, today's flat line, stormy, and the **blend for today** (the
  calm and stormy paths mixed by how stormy the market is now): the typical daily move, σ for x → y, the low /
  most likely / high values (±1σ) and the 95% range.
  *Why show calm and stormy?* Today's σ is only an estimate, and volatility itself changes. The two extra
  cases show how much the range could shrink or grow.
- **Backtest** (always at least one year, so there's enough to judge): how often the real move landed inside ±1σ and ±2σ over your date span,
  compared with the ideal 68% / 95%. The scatter shows every real move between the predicted ±1σ lines.

### Compare sources: how far apart are the prices?
Every source the app uses, side by side for each metal (all five, whatever you picked in Metals).

- **The fairness rule: same moment.** Futures arrive ~10 minutes late. Comparing them with this second's spot price
  would mix "the sources disagree" with "the price moved in 10 minutes". So every source's newest price is compared
  with what gold-api.com said at (nearly) the same time, within 3 minutes.
- **Summary table** (one row per metal):

  | Measure | Formula | How to read it |
  |---|---|---|
  | Swissquote gap % | (Swissquote − gold-api.com) ÷ gold-api.com × 100 | Two spot sources: should be within ~0.1%; ⚠ beyond 0.5% |
  | Futures gap % | (futures − gold-api.com) ÷ gold-api.com × 100 | Usually a little above 0 (**contango**: later delivery costs storage and interest); below 0 (**backwardation**) = the metal is scarce right now |
  | ETF tracking gap (pts) | ETF 24h % change − yardstick's 24h % change, same 24 hours | ETFs are priced per share, so only their % moves compare. Near 0 = the fund tracks the metal well |
  | Spread % | biggest gap − smallest gap (gold-api.com counts as 0) | How far apart **all** the sources are for that metal |
  | Spot sources | ✓ agree within 0.5%, or ⚠ | Copper says "only one spot source" (Swissquote has no copper) |

- **Metal in detail:** pick a metal to see each source's price, unit, time, gap in $ and %, its own 24-hour change
  and a note on what the source is. The yardstick for 24-hour changes is gold-api.com once the app has recorded a
  full day of its prices; until then it's the futures, and the note says "measured vs futures".
- **Gap over time chart:** the Swissquote and futures gaps in 5-minute steps, with a line at 0 and a shaded ±0.5%
  "agree" band. A line sitting steadily above 0 is a real premium (normal for futures); a sudden spike means one
  source lagged for a moment. The Swissquote line grows as the app records its readings (saved in
  `data/check_ticks.csv`, 7 days kept).

### How it works
A collapsible section at the bottom of the page with a short summary of the method and the key terms.

## Chart design choices
- **Fixed colors per metal** (Gold blue, Silver orange, Platinum aqua, Palladium yellow, Copper pink),
  so a metal looks the same on every chart. The palette is tested for color-blind readers.
- **Each metal also gets its own marker shape** (circle, square, diamond, triangle, ×), so color is never
  the only clue.
- **Never two y-axes on one chart.** Different scales get rescaled to 100, or a separate chart (the z-score).
- **Hover tooltips** on every chart. **Data tables** sit in a "Show ... table" box under each chart, newest
  first, with plain-English headers that include units: "Gold ($/oz)", "Average (252 days)",
  "Standard deviation (σ)", "Z-score (σ from average)", "Actual 22-day move (%)". Dates show as 2026-12-22
  and hours as 1:00 AM (`data_table()` in `app.py` renames the computer-style column names).
- BUY/SELL use green/red **plus** an icon and a label.

## Errors are handled, not crashed
- No price data → a red error message, and the app stops cleanly.
- Same metal picked twice for a ratio, or not enough history → a yellow warning.
- Live price unavailable → that card says "unavailable"; everything else still works.
