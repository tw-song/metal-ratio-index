"""
explain.py: the "hover to learn" text for every graph and number on the dashboard.

Each function returns a short explanation, written for a high-school reader, in the same six
parts every time:

    What it shows · Formula · Right now (each letter = today's number) · Why it matters
    · Why you'd use it (a real situation where it helps you decide) · How to read it

Rule: any explanation that uses σ also defines it (see SIGMA), so you never have to look it up.

They're plain functions that take numbers and return text (Markdown), so:
  - app.py stays readable (one line per tooltip instead of a paragraph), and
  - the numbers in the explanation are always today's real numbers, not an example.

Streamlit shows them when you hover the small (?) next to a heading or number (the `help=` argument).
"""
from __future__ import annotations

# The one definition of σ used everywhere it appears.
SIGMA = ("σ (sigma, the \"standard deviation\") = how far a value usually strays from its average. "
         "If gold averages $4,000 and σ is $400, a normal day sits between about $3,600 and $4,400.")
SIGMA_SHORT = "σ (sigma) = how far a value usually strays from its average"


def _card(what: str, formula: str, now: list[str], why: str, use: str, read: str) -> str:
    """Put the six parts together in the same order every time (and define σ if it's used)."""
    text = " ".join([what, formula, *now, why, use, read])
    if "σ" in text and not any(n.startswith("σ (sigma") for n in now):
        now = [*now, SIGMA]
    lines = "\n".join(f"- {n}" for n in now)
    return (f"**What it shows:** {what}\n\n"
            f"**Formula:** {formula}\n\n"
            f"**Right now:**\n{lines}\n\n"
            f"**Why it matters:** {why}\n\n"
            f"**Why you'd use it:** {use}\n\n"
            f"**How to read it:** {read}")


def _f(v, d=2) -> str:
    return "–" if v is None else f"{v:,.{d}f}"


# ------------------------------------------------------------------ the board
def board() -> str:
    return _card(
        "One card per metal: its latest price, and whether it's unusually cheap or expensive "
        "compared with its own recent past.",
        "z = (price − average) ÷ σ.  BUY if z < −threshold, SELL if z > +threshold, otherwise HOLD.",
        ["price = the newest price from the source you picked",
         "average = the mean price over the window you picked in the controls",
         SIGMA],
        "A price far below its normal range is \"on sale\" by its own standards; far above is \"pricey\". "
        "It's a simple, consistent rule instead of a gut feeling.",
        "Say you plan to buy some silver this month. Instead of guessing, glance here: if silver shows BUY, it's "
        "cheaper than it has usually been this year, so it may be a good week to buy; if SELL, you might wait or "
        "buy in smaller pieces. Comparing all five side by side also shows which metal is the best \"deal\" today.",
        "Green BUY = cheap compared with normal, red SELL = expensive, grey HOLD = normal. "
        "The small arrow is the ETF's move over the last hour. Hover a card for its numbers.")


# ------------------------------------------------------------------ compare window
def curves(n_metals: int, span: str) -> str:
    if n_metals == 1:
        return _card(
            "The metal's price over the dates you picked.",
            "No maths: each point is the price at that time.",
            [f"span = {span}"],
            "Seeing the path, not just today's price, shows whether it's trending up, down or sideways.",
            "Before buying, it tells you whether today's price is high or low for the period, and whether you'd "
            "be buying after a big run-up (riskier) or after a dip.",
            "Higher = more expensive. The green pulsing dot is the newest price. "
            "Click any point to open that day hour by hour.")
    return _card(
        "Several metals on one graph, each rescaled so they all start at 100.",
        "index = price ÷ first price × 100",
        ["price = the metal's price at that time",
         "first price = its price at the start of the span",
         f"span = {span}"],
        "Gold costs thousands of dollars and copper a few, so on a normal graph copper would be a flat line. "
        "Rescaling to 100 lets you compare their % moves fairly.",
        "To decide which metal to own: it shows which one actually grew your money most over the period, and "
        "which ones rise and fall together (owning two that move the same way doesn't spread your risk).",
        "120 means up 20% since the start, 90 means down 10%. A line above the others did best. "
        "Click any point to open that day hour by hour.")


def scatter(mx: str, my: str, r: float | None = None, slope: float | None = None, step: str = "day") -> str:
    return _card(
        f"Each dot is one {step}: how much {mx} moved (left-right) and how much {my} moved (up-down).",
        "move = ln(price today ÷ price yesterday) × 100 ≈ % change.  "
        "r = correlation (how tightly the dots hug a line).  slope = steepness of the trend line.",
        [f"r = {_f(r)} (1 = always move together, 0 = unrelated, −1 = opposite)",
         f"slope = {_f(slope)}: when {mx} moves 1%, {my} moves about {_f(slope)}% on average"],
        "If two metals always move together, owning both doesn't spread your risk much. "
        "It also shows which one swings harder.",
        f"Spreading money across metals only protects you if they don't all fall at once. A high r means {mx} and "
        f"{my} usually fall together, so pick a less related metal to balance. A slope above 1 means {my} is the "
        f"\"louder\" version of {mx}: bigger gains and bigger losses.",
        "Dots along a rising line = they move together. A round blob = no connection. "
        "A slope above 1 means the Y metal swings more than the X metal.")


# ------------------------------------------------------------------ ratio window
def ratio_chart(num: str, den: str, value, mean, std, threshold: float, window: int) -> str:
    return _card(
        f"How many ounces of {den} one ounce of {num} buys, over time, with its normal range shaded grey.",
        f"ratio = {num} price ÷ {den} price.  Normal (HOLD) zone = average ± {threshold:g} × σ",
        [f"ratio = {_f(value)} → 1 unit of {num} = {_f(value)} units of {den}",
         f"average = {_f(mean)} (mean of the last {window} trading days)",
         f"σ = {_f(std)}: the ratio usually strays about this far from its average",
         SIGMA,
         f"BUY line = {_f(None if mean is None else mean - threshold * std)}, "
         f"SELL line = {_f(None if mean is None else mean + threshold * std)}"],
        f"A ratio cancels out the dollar: if both metals rise together, the ratio stays put. So it shows "
        f"whether {num} is cheap or expensive *compared with {den}*, which is the idea behind your notes.",
        f"If you already own metal, the ratio tells you when to swap. When the ratio is unusually HIGH, your {num} "
        f"buys unusually many units of {den}: a moment to trade some {num} for {den}. When it's unusually LOW, "
        f"{num} is the bargain: a moment to swap {den} back into {num}. Done over years, the idea is to end up with "
        f"more metal than you started with, without adding money.",
        f"Below the grey zone (green ▼) = {num} is unusually cheap versus {den} → BUY. "
        f"Above it (red ▲) = unusually expensive → SELL. Click a point to open that day hour by hour.")


def ratio_value(num: str, den: str, value) -> str:
    return _card(f"The latest {num}/{den} ratio.", f"{num} price ÷ {den} price",
                 [f"ratio = {_f(value)}"],
                 "It's the number the whole signal is built on.",
                 f"It answers \"how much {den} would I get if I swapped one unit of {num} right now?\". "
                 f"Compare it with the average next to it to see if that's a good or bad trade today.",
                 f"{_f(value)} means one unit of {num} costs as much as {_f(value)} units of {den}.")


def average(window: int, mean) -> str:
    return _card(f"The typical ratio over the last {window} trading days.",
                 "average = (sum of the last N ratios) ÷ N", [f"N = {window}", f"average = {_f(mean)}"],
                 "\"Cheap\" and \"expensive\" only make sense compared with something. This is the something.",
                 "It's the \"fair price\" you measure today against. Pick a longer window in the controls if you "
                 "think in years (patient swaps), a shorter one if you think in weeks.",
                 "252 trading days ≈ 1 year. A shorter window reacts faster but is jumpier.")


def sigma(window: int, std) -> str:
    return _card("How far the ratio usually strays from its average: its \"normal wobble\". This is σ.",
                 "σ = √( average of (ratio − average)² )",
                 [f"σ = {_f(std)} over the last {window} trading days", SIGMA],
                 "A move of 3 means a lot if the ratio normally wobbles by 1, and little if it wobbles by 10. "
                 "σ is the ruler that tells you which.",
                 "It stops you reacting to normal noise. A ratio 2 below average sounds like a deal, but if σ is 8, "
                 "that's an ordinary day, not a signal. Only moves of about 1 σ or more are worth acting on.",
                 "About 2 out of 3 days sit within ±1σ of the average, and about 19 out of 20 within ±2σ.")


def zscore(value, mean, std, threshold: float) -> str:
    z = None if None in (value, mean, std) or not std else (value - mean) / std
    return _card("How many σ today's ratio is from its average.", "z = (ratio − average) ÷ σ",
                 [f"ratio = {_f(value)}", f"average = {_f(mean)}", f"σ = {_f(std)}", f"z = {_f(z)}", SIGMA],
                 "It turns any ratio into the same scale, so one rule works for every pair of metals.",
                 "One number tells you how unusual today is, for any pair of metals. z = +2 is equally rare for "
                 "Gold/Silver and for Platinum/Palladium, so you can compare opportunities across pairs.",
                 f"z = 0 is perfectly normal. Below −{threshold:g} → BUY, above +{threshold:g} → SELL "
                 f"(the threshold is the BUY/SELL slider).")


def signal(num: str, den: str, sig: str, threshold: float) -> str:
    return _card("The rule from your notes, applied to today's z-score.",
                 f"BUY if z < −{threshold:g} · SELL if z > +{threshold:g} · otherwise HOLD "
                 "(z = how many σ the ratio is from its average)",
                 [f"signal = {sig}", SIGMA],
                 "A clear, repeatable rule beats guessing, and lets you test how it would have done.",
                 "It removes emotion: you decide the rule once (with the BUY/SELL slider) and then just follow it, "
                 "instead of buying because prices are rising and everyone is excited.",
                 f"BUY = {num} is unusually cheap compared with {den}; SELL = unusually expensive. "
                 "It assumes the ratio drifts back to normal, which usually but not always happens.")


def z_chart(threshold: float) -> str:
    return _card("The z-score for every day: how unusual the ratio was, in σ.",
                 "z = (ratio − average) ÷ σ, worked out for each day with that day's average and σ",
                 [f"dotted lines = ±{threshold:g} (your BUY/SELL threshold)", SIGMA],
                 "It shows how often, and for how long, the ratio has gone \"out of range\" before.",
                 "To set the BUY/SELL slider sensibly: if the line crosses ±1 every few weeks, a threshold of 1 "
                 "means lots of trades; at 2 you'd act only a few times a year, on the rarest moments.",
                 "Above the top dotted line = SELL zone; below the bottom one = BUY zone; between = HOLD.")


# ------------------------------------------------------------------ forecast window
def forecast_chart(series: str, anchor, daily_sigma, horizon_sigma, days: int) -> str:
    return _card(
        f"Where {series} is likely to be between today (x) and your end date (y).",
        "σ for x → y = daily σ × √(trading days).  Likely range = value × e^(±σ for x → y)",
        [f"value today = {_f(anchor, 3)}",
         f"daily σ = {_f(None if daily_sigma is None else daily_sigma * 100)}% (a typical day's move)",
         f"trading days = {days}",
         f"σ for x → y = {_f(None if horizon_sigma is None else horizon_sigma * 100)}%",
         SIGMA],
        "Nobody can predict prices, but we can estimate how *far* they usually move. That tells you how "
        "much risk you're taking over a given time.",
        "To plan with realistic numbers. If you'll need to sell in a month (say for tuition), the range shows how "
        "much less you might get in a bad case. If the low end would hurt, sell some earlier or keep less in metal. "
        "It also helps set a \"sell if it drops below\" level that isn't triggered by normal wobble.",
        "White dashed line = most likely (today's value: price direction is close to a coin flip, so that's the "
        "best single guess). Dark blue band = 68% likely range (2 in 3 chance), light band = 95%. Orange = the path "
        "the series has followed on stormy days, with its ±1σ range; green = the same for calm days. The accuracy "
        "check under the graph shows whether those paths have beaten the flat line in the past.")


def trading_days(n: int) -> str:
    return _card("How many days the market is open between x and y.", "weekdays between x and y (holidays not removed)",
                 [f"trading days = {n}"], "Prices only move on trading days, so σ grows with these, not calendar days.",
                 "It's the \"how long am I exposed\" number: the longer you hold, the wider the range of outcomes.",
                 "30 calendar days ≈ 21-22 trading days.")


def daily_sigma(model: str, value, lookback: int) -> str:
    how = ("EWMA: recent days count more (each older day weighs 6% less)" if model == "ewma"
           else f"Historical: the plain σ of the last {lookback} daily moves")
    return _card("A typical day's move, in %: the daily σ.", "σ of daily moves, where move = ln(today ÷ yesterday)",
                 [f"daily σ = {_f(None if value is None else value * 100)}%", f"method = {how}", SIGMA],
                 "It's the building block of the forecast: bigger daily moves → wider range later.",
                 "It tells you how bumpy the ride is right now. A metal moving 2% a day can swing $200 on a $10,000 "
                 "holding on an ordinary day: know that before you buy, so a normal dip doesn't scare you into selling.",
                 "1% means a normal day moves the price up or down by about 1%.")


def horizon_sigma(daily, days: int, horizon) -> str:
    return _card("How far the value typically moves over the whole period x → y.",
                 "σ for x → y = daily σ × √(trading days)",
                 [f"daily σ = {_f(None if daily is None else daily * 100)}%", f"trading days = {days}",
                  f"√{days} = {_f(days ** 0.5)}",
                  f"σ for x → y = {_f(None if horizon is None else horizon * 100)}%", SIGMA],
                 "Why the square root? Up days and down days partly cancel out, so risk grows slower than time: "
                 "4× the days ≈ 2× the movement.",
                 "It turns \"how risky is this\" into one %: e.g. ±8% means $1,000 in metal could reasonably be worth "
                 "$920–$1,080 by day y. Use it to decide how much you can afford to keep in metal.",
                 "There's about a 2 in 3 chance the value on y lands within ± this much of today's value.")


def range68(lo, hi, lo2, hi2) -> str:
    return _card("The range the value on day y will most likely land in.",
                 "low = value × e^(−σ), high = value × e^(+σ)  (σ = σ for x → y)",
                 [f"68% range = {_f(lo)} – {_f(hi)} (about 2 in 3 chance)",
                  f"95% range = {_f(lo2)} – {_f(hi2)} (about 19 in 20 chance)", SIGMA],
                 "A range is more honest than a single number: it shows the uncertainty.",
                 "Use the low end as your \"realistic bad case\" when planning, and the 95% low as the \"rare bad case\". "
                 "If you couldn't live with the rare bad case, you're holding too much.",
                 "If it lands outside, that's not necessarily a broken forecast: it should happen about 1 time in 3.")


def scenarios() -> str:
    return _card("The same forecast for calm markets, today's market, stormy markets, and a blend.",
                 "Same σ × √days rule, using three different daily σ values (and each market's own path)",
                 ["calm σ = a quiet day (only 10% of days in the last 5 years were quieter)",
                  "today's σ = the current estimate",
                  "stormy σ = a jumpy day (only 10% were jumpier)", SIGMA],
                 "Today's σ is itself a guess, and volatility changes. This shows how much the range could "
                 "shrink or grow.",
                 "Plan for the stormy row, hope for the calm one. If your plan still works with the stormy "
                 "range, a surprise won't force you to sell at a bad moment.",
                 "Compare the Low and High columns between rows: the gap is how much a calm or stormy month changes "
                 "your outcome.")


def backtest(days: int) -> str:
    return _card("How the forecast method would have done in the past.",
                 f"For each past day: did the real {days}-day move land inside the predicted ±1σ and ±2σ?",
                 ["ideal inside ±1σ = 68%", "ideal inside ±2σ = 95%", SIGMA],
                 "A forecast you can't check is just a guess. Backtesting checks it on real history.",
                 "It tells you how much to trust the ranges above. If real moves landed outside ±2σ far more often "
                 "than 5%, the forecast underestimates risk, so plan with an even wider range.",
                 "Close to 68% / 95% = honest forecasts. Much lower = it underestimated risk. "
                 "Each dot is one real move; good forecasts keep about 2 in 3 dots between the grey lines.")


# ------------------------------------------------------------------ live window
def live_window(source_label: str) -> str:
    return _card("Prices streaming in without refreshing the page.",
                 "No maths: new prices are added to the graphs as they arrive.",
                 [f"price source = {source_label}"],
                 "Daily graphs can't show what's happening right now. This does.",
                 "If you're about to buy or sell today, this shows whether the price is jumping around right now "
                 "(wait for it to settle) or calm, and whether the ratio is crossing into a BUY or SELL zone.",
                 "The green pulsing dot on each line is the newest price. With several metals the lines are "
                 "rescaled to start at 100, so 100.5 = up 0.5%.")


def hour_by_hour(source: str) -> str:
    return _card("One day, one price per hour, in New York time.",
                 "No maths for one metal; with several, index = price ÷ first hour's price × 100.",
                 ["futures trade almost around the clock (Sun 6 PM – Fri 5 PM ET)" if source == "futures"
                  else "ETFs trade 9:30 AM – 4:00 PM ET only"],
                 "A daily graph squeezes a whole day into one dot. This shows when in the day the price moved.",
                 "To understand a big day: was it one sudden jump (news, e.g. an interest-rate announcement at "
                 "2 PM) or a slow drift? It also shows which hours are usually calm, if you want to buy without "
                 "being caught in a spike.",
                 "Each point is the price at the start of that hour. A steep step between two points = a sudden move.")


def lookback(source: str) -> str:
    what = "ETF share" if source == "etf" else "metal"
    return _card(f"Each {what}'s price now next to its price 24 hours, 30 days, 6 months, 1 year, 5 years and "
                 "20 years ago, and how much it has changed since each of those dates.",
                 "change % = (price now − price then) ÷ price then × 100",
                 ["price now = the newest price from the source you picked",
                  "price then = the price at that moment (24 hours ago: the exact minute; older: that day's "
                  "closing price, or the last trading day before it if the market was closed)",
                  "+100 % = the price doubled since then; −50 % = it halved"],
                 "One number on its own (\"gold is $3,600\") says nothing about whether that's high or low. "
                 "Lining it up against several pasts shows the short-term wiggle and the long-term trend at "
                 "the same time.",
                 "Say silver drops 2% today and you're tempted to panic-sell. A glance across the row might show it's "
                 "still +80% over 5 years, so today is a small dip in a long climb. Or the reverse: a metal that looks "
                 "\"up today\" may still be far below where it was a year ago. It also lets you compare metals: which "
                 "one held its value best over 20 years?",
                 "Green ▲ = higher now than back then, red ▼ = lower now. The small date under each card is the day "
                 "the old price comes from. \"No data\" means the fund didn't exist yet. Hover a card for the full sum.")
