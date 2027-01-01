# 9. Glossary

## Finance and statistics
| Term | Meaning |
|---|---|
| **Spot price** | The price for buying the metal right now |
| **Futures** | A contract to buy or sell later at an agreed price; tracks the metal closely (`GC=F` = gold) |
| **ETF** | Exchange-Traded Fund: a share that holds the metal, traded like a stock (`GLD`, `SLV`) |
| **Ticker** | The short code for something traded (`GLD`, `SI=F`) |
| **Ratio** | One price ÷ another |
| **GSR** | Gold-to-Silver Ratio: ounces of silver one ounce of gold buys |
| **Mean / average** | Sum ÷ count |
| **Variance** | The average squared distance from the mean |
| **Standard deviation (σ)** | √variance: the typical distance from the mean. ~68% of values within ±1σ, ~95% within ±2σ |
| **Rolling window** | A fixed number of recent days that slides forward one day at a time |
| **z-score** | (value − mean) ÷ σ |
| **Mean reversion** | The tendency of something to drift back toward its average (not guaranteed!) |
| **Log return** | ln(today ÷ yesterday), roughly the daily % change, and adds up over days |
| **Volatility** | σ of returns: how jumpy a price is. Usually given "annualized" (× √252) |
| **EWMA** | Exponentially Weighted Moving Average: recent data counts more (λ = 0.94) |
| **√time rule** | σ over h days = daily σ × √h |
| **Trading day** | A weekday the market is open. ~252 per year |
| **Backtest** | Testing a method on past data, using only what was known at each point in time |
| **Calibrated** | Forecast ranges contain reality as often as they claim (68% for ±1σ) |
| **Correlation (r)** | −1 to +1: how closely two things move together |
| **Fat tails** | Extreme moves happen more often than the bell curve predicts |

## Programming
| Term | Meaning |
|---|---|
| **Library / package** | Code someone else wrote that we install and reuse |
| **Virtual environment (.venv)** | A private folder of libraries for one project |
| **DataFrame** | A pandas table: rows (dates) × columns (metals) |
| **Series** | One column of a DataFrame |
| **NaN** | "Not a Number": a missing value |
| **Vectorized** | Math applied to a whole column at once, without writing a loop |
| **Cache** | A saved copy of data, reused instead of fetched again |
| **TTL** | "Time to live": how long a cached copy stays valid |
| **API** | A way for programs to request data from another program over the web |
| **Endpoint** | One URL of an API, like `/forecast` |
| **JSON** | A text format for structured data: `{"key": value}` |
| **HTTP status code** | A number in every web reply: 200 OK, 400 bad request, 503 service unavailable |
| **robots.txt** | A file where a website says what automated programs may read |
| **Dataclass** | A Python class that mainly holds named fields (`Forecast`) |
| **Decorator** | A line starting with `@` that adds behavior to a function (`@st.cache_data`, `@app.get`) |
| **Fixture** | Test setup data that pytest creates for each test |
| **Monkeypatch** | Temporarily replacing a function during a test |
| **Headless** | Running without a visible window or browser |
