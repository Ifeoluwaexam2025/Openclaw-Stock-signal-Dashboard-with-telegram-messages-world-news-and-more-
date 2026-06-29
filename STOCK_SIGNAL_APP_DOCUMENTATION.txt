# Stock Signal Analyst Dashboard Documentation

**Project path:** `/home/breakthrough/stock_signal_app`  
**Main application file:** `streamlit_app.py`  
**Documentation date:** 2026-06-11  
**Status:** Working Streamlit research prototype, not financial advice.

---

## 1. Purpose of the App

The Stock Signal Analyst Dashboard is a research dashboard for monitoring stocks, ETFs, and market-sensitive tickers. It combines:

- historical price data from Yahoo Finance through `yfinance`,
- latest business/news headlines from Yahoo Finance,
- broad market and world news from Yahoo RSS feeds,
- optional Alpha Vantage market/news sentiment,
- technical indicators,
- analyst-style buy/sell/hold decision logic,
- optional LLM-generated forecast reports,
- Telegram alert buttons.

The goal is not to execute trades automatically. The app is designed to help a user quickly inspect market conditions, understand why a stock may be a buy, sell, or hold, and produce daily analysis reports.

---

## 2. What Was Done in the App

### 2.1 Existing App Located

The codebase was found at:

```text
/home/breakthrough/stock_signal_app
```

The app was already a Streamlit application using one main file:

```text
streamlit_app.py
```

It already had:

- watchlist scanning,
- Yahoo Finance historical prices,
- RSI,
- EMA-based signals,
- candlestick chart,
- simple backtest,
- Telegram message buttons.

### 2.2 App Renamed Conceptually

The dashboard title was updated from a basic stock signal dashboard to:

```text
Stock Signal Analyst Dashboard
```

This better reflects the new role of the app: not just signal detection, but analysis, forecasting, report generation, and market context interpretation.

### 2.3 News Features Added

The app now includes multiple news sources:

#### Yahoo Finance ticker news

Function added:

```python
fetch_yahoo_ticker_news(ticker)
```

Purpose:

- fetch recent news linked to a selected ticker,
- display business headlines relevant to the selected stock,
- provide news context to the analyst report.

Why chosen:

- Yahoo Finance is already used through `yfinance`,
- it keeps the app simple,
- no extra dependency was required.

#### Yahoo broad market/world RSS news

Function added:

```python
fetch_yahoo_market_rss()
```

Purpose:

- fetch broad business and world news,
- detect macroeconomic and geopolitical headlines that may affect market prices,
- provide general market context beyond ticker-specific news.

Why chosen:

- RSS is lightweight,
- no API key required,
- useful fallback even when Alpha Vantage is not configured.

#### Optional Alpha Vantage news sentiment

Function added:

```python
fetch_alpha_vantage_news(api_key, tickers, limit)
```

Purpose:

- use Alpha Vantage `NEWS_SENTIMENT`,
- get structured sentiment labels,
- enrich the app with better market/news classification when an API key is available.

Why chosen:

- Alpha Vantage directly supports market/news sentiment,
- it can provide ticker-related and macro-related financial headlines,
- it matches the requested requirement to use Alpha Vantage where necessary.

### 2.4 Important World News Classification Added

Function added:

```python
classify_market_impact(text)
```

The app classifies headlines into categories such as:

- `Macro / rates`,
- `Geopolitical`,
- `Corporate earnings`,
- `Technology / sector`,
- `General market`.

Logic:

- If a headline mentions rates, Fed, CPI, inflation, jobs, treasury, or recession, it is treated as macro/rates news.
- If it mentions war, tariffs, sanctions, elections, geopolitics, or oil, it is treated as geopolitical news.
- If it mentions earnings, revenue, profit, guidance, or forecast, it is treated as corporate earnings news.
- If it mentions AI, chips, semiconductors, technology, or cyber, it is treated as technology/sector news.

Why chosen:

- These are common categories that move stock prices,
- they are understandable to a user,
- they work without requiring an external AI call for every headline.

### 2.5 Influential Figure News Detection Added

List added:

```python
INFLUENTIAL_FIGURES
```

Examples include:

- Jerome Powell,
- Federal Reserve,
- Elon Musk,
- Warren Buffett,
- Jensen Huang,
- Tim Cook,
- Satya Nadella,
- Mark Zuckerberg,
- Xi Jinping,
- Vladimir Putin,
- Christine Lagarde,
- Janet Yellen.

Function added:

```python
find_influential_figure(text)
```

Purpose:

- detect when a headline mentions a person or institution that could influence market direction,
- surface those headlines separately in the app.

Why chosen:

- influential figures can move stocks through policy decisions, public statements, company announcements, or geopolitical actions,
- separating this type of news makes the dashboard more useful for quick scanning.

### 2.6 Sentiment Estimation Added

Function added:

```python
estimate_text_sentiment(text)
```

It uses simple positive and negative keyword lists.

Positive examples:

- beat,
- rally,
- growth,
- upgrade,
- bullish,
- record,
- strong,
- profit,
- buyback.

Negative examples:

- miss,
- fall,
- drop,
- risk,
- lawsuit,
- downgrade,
- tariff,
- war,
- recession,
- inflation,
- layoffs.

Why chosen:

- works locally without paid services,
- gives a fast first-pass sentiment label,
- can be replaced later with stronger NLP/LLM sentiment scoring.

### 2.7 Technical Indicators Expanded

The app now calculates:

- RSI,
- MACD,
- MACD signal line,
- MACD histogram,
- short SMA,
- long SMA,
- Bollinger middle band,
- Bollinger upper band,
- Bollinger lower band,
- fast EMA,
- slow EMA.

Main function:

```python
add_indicators(...)
```

Why these indicators were chosen:

#### RSI

RSI helps detect whether a stock may be overbought or oversold.

- RSI below 30 usually suggests oversold conditions.
- RSI above 70 usually suggests overbought conditions.

It was chosen because it is simple, common, and useful for momentum/reversal analysis.

#### MACD

MACD compares short-term and longer-term momentum.

- A bullish MACD crossover can indicate improving momentum.
- A bearish MACD crossover can indicate weakening momentum.

It was chosen because it gives a clearer momentum signal than price alone.

#### SMA

The app uses short and long simple moving averages.

- Short SMA above long SMA suggests bullish trend structure.
- Short SMA below long SMA suggests bearish trend structure.

It was chosen because it helps identify trend direction.

#### Bollinger Bands

Bollinger Bands measure price location relative to recent volatility.

- Price near the lower band may suggest oversold or weak conditions.
- Price near the upper band may suggest overextension.

They were chosen because they add volatility context to the signal.

#### EMA

The original app used fast and slow EMAs. These remain useful for chart overlays and trend context.

EMAs respond faster than SMAs, so they can help visualize short-term trend movement.

### 2.8 Analyst Decision Logic Added

Function added:

```python
apply_decision_logic(enriched)
```

This function gives every row an analyst score and final signal.

#### Score logic

RSI:

- RSI below 30: `+2`
- RSI above 70: `-2`

MACD:

- bullish MACD crossover: `+2`
- bearish MACD crossover: `-2`
- MACD remains above signal: `+1`
- MACD remains below signal: `-1`

SMA:

- short SMA above long SMA: `+1`
- short SMA below long SMA: `-1`

Bollinger Bands:

- close near/below lower band: `+1`
- close near/above upper band: `-1`

#### Final signal logic

- Score `>= 2`: `BUY`
- Score `<= -2`: `SELL`
- Score between `-1` and `1`: `HOLD`

#### Forecast direction logic

- `BUY` becomes `Bullish`
- `SELL` becomes `Bearish`
- `HOLD` becomes `Sideways / mixed`

Why chosen:

- It is transparent,
- each decision can be explained,
- the score makes it easier to combine multiple indicators,
- it avoids depending only on one technical indicator.

### 2.9 Daily Multi-Stock Analysis Added

The scanner table now includes:

- ticker,
- signal,
- forecast direction,
- close price,
- RSI,
- MACD,
- MACD signal,
- short SMA,
- long SMA,
- Bollinger upper/lower values,
- analyst score,
- strategy return,
- buy-and-hold return,
- win rate,
- trade count,
- latest candle date,
- justification,
- risk factors.

Purpose:

- provide daily analysis across a watchlist,
- show the actual indicator values behind the decision,
- make the app useful as a report generator.

### 2.10 Analyst Forecast Report Added

Function added:

```python
generate_analyst_report(summary, ticker_news, market_news)
```

The app attempts to generate a report using an OpenAI-compatible LLM API if these environment variables are available:

```text
OPENAI_API_KEY
LLM_API_KEY
LLM_MODEL
LLM_BASE_URL
```

If no LLM key is available, the app uses:

```python
local_analyst_report(payload)
```

The report includes:

- final decision,
- forecast direction,
- technical indicator values,
- technical justification,
- business news context,
- world/news risk,
- risk factors,
- research disclaimer.

Why chosen:

- the user requested LLM-guided decision logic,
- the app can still work without an LLM key,
- the fallback keeps the app reliable and testable.

### 2.11 MACD Chart Added

Function added:

```python
build_macd_chart(data)
```

Purpose:

- show MACD line,
- show signal line,
- show histogram.

Why chosen:

- MACD is easier to understand visually,
- crossovers are clearer in chart form.

### 2.12 News Intelligence Tab Added

A new tab displays:

1. Latest Yahoo Finance Business News
2. Important World News Affecting Stock Prices
3. Influential Figure News That Could Pivot Prices

Purpose:

- separate news from charting,
- make market context easier to scan,
- support the analyst report with visible evidence.

### 2.13 Telegram Messages Updated

Telegram report messages now include:

- decision,
- forecast direction,
- close price,
- RSI,
- MACD,
- SMA,
- Bollinger range,
- strategy return,
- reason,
- risks,
- optional analyst report.

Why chosen:

- Telegram alerts should be useful even without opening the dashboard,
- the user gets signal plus reasoning.

### 2.14 `.env.example` Cleaned

The `.env.example` file had real-looking Telegram values. It was replaced with placeholders.

Current example values:

```text
TELEGRAM_BOT_TOKEN=your_t…here
TELEGRAM_CHAT_ID=your_telegram_chat_id_here
ALPHA_VANTAGE_API_KEY=your_a…here
```

Why chosen:

- credentials should not be stored in example files,
- safer for future sharing or version control.

---

## 3. What Was Not Possible or Not Fully Completed

### 3.1 True Live Market Data

The app uses Yahoo Finance through `yfinance`. This is good for research, but it is not broker-grade live data.

Limitations:

- data can be delayed,
- data availability depends on ticker/exchange,
- `1d` candles may update during market hours but should not be treated as execution-level real-time data.

To fix this later:

- integrate a broker API,
- use Polygon.io, IEX Cloud, Twelve Data, Alpaca, Interactive Brokers, or another paid market data provider.

### 3.2 Fully Autonomous Daily Scheduling

The app displays daily analysis when opened, but it does not yet run automatically every day by itself.

To fix this later:

- add a scheduled job using cron, systemd timer, GitHub Actions, or a hosted server,
- save generated reports to files or a database,
- send Telegram alerts automatically when signals change.

### 3.3 Persistent Signal History

The app does not currently save historical generated signals to a database.

To fix this later:

- add SQLite or PostgreSQL,
- store each daily scan result,
- build performance reports over time.

### 3.4 Advanced Backtesting

The backtest is still simple.

Current metrics:

- number of trades,
- strategy return,
- buy-and-hold return,
- win rate.

Missing metrics:

- max drawdown,
- Sharpe ratio,
- Sortino ratio,
- profit factor,
- average win/loss,
- volatility,
- slippage,
- transaction fees,
- position sizing.

### 3.5 Professional LLM Tool Calling / Agent Loop

The app has LLM-guided reporting, but not a fully independent multi-step AI agent with memory, tool calls, retries, and scheduled report workflows.

To improve this:

- add a backend agent service,
- store reports and decisions,
- allow the agent to compare yesterday vs today,
- use retrieval over saved news/history,
- require the model to output structured JSON decisions.

### 3.6 Strong News Sentiment

The local sentiment method is keyword-based. It is useful as a fallback, but not as strong as a real sentiment model.

To improve this:

- rely more on Alpha Vantage sentiment labels,
- add FinBERT or another financial sentiment model,
- ask the LLM to classify each headline with structured output.

### 3.7 No Real Trading Integration

The app does not place trades.

This is intentional.

Reason:

- the dashboard is a research tool,
- automated trading requires strong risk controls, compliance thinking, paper trading, and broker integration.

---

## 4. Possible Improvements

### 4.1 Add Database Storage

Use SQLite first because it is simple.

Store:

- ticker,
- date,
- close price,
- indicator values,
- signal,
- forecast direction,
- analyst report,
- risk factors,
- news headlines used.

Benefit:

- allows historical comparison,
- makes reports auditable,
- enables signal performance tracking.

### 4.2 Add Automatic Daily Reports

Create a scheduled task that runs every market day.

Output options:

- save Markdown report,
- save PDF report,
- send Telegram summary,
- email summary.

Benefit:

- turns the app from manual dashboard into daily analyst assistant.

### 4.3 Add Stronger Risk Management

Add:

- stop-loss suggestion,
- take-profit zone,
- volatility-adjusted position sizing,
- max portfolio exposure,
- earnings date warning,
- gap risk warning.

Benefit:

- decisions become more practical and safer.

### 4.4 Add Earnings and Calendar Events

Use sources for:

- earnings dates,
- dividend dates,
- Fed meetings,
- CPI releases,
- jobs reports.

Benefit:

- many stock moves happen around scheduled events.

### 4.5 Add More Indicators

Possible indicators:

- ATR,
- VWAP,
- OBV,
- stochastic oscillator,
- ADX,
- volume breakout,
- support/resistance levels.

Benefit:

- better signal confirmation.

### 4.6 Use Structured LLM Output

Instead of free-text reports, ask the LLM for JSON:

```json
{
  "decision": "BUY",
  "confidence": 0.72,
  "forecast_direction": "Bullish",
  "reasons": [],
  "risks": [],
  "invalidating_conditions": []
}
```

Benefit:

- easier to display,
- easier to test,
- easier to compare day over day.

### 4.7 Build a Proper Backend

Current app is one Streamlit file. Later architecture could be:

- FastAPI backend,
- React frontend,
- PostgreSQL database,
- scheduled worker,
- Redis queue,
- LLM analysis service.

Benefit:

- more scalable,
- easier to deploy,
- better for long-term use.

### 4.8 Add PDF/Word Report Export

The app can later include buttons to export:

- daily Markdown report,
- PDF report,
- Word `.docx` report.

Possible libraries:

- `python-docx` for Word,
- `reportlab` or `weasyprint` for PDF,
- `pandoc` if installed.

---

## 5. Step-by-Step Guide to Make This App From Scratch

### Step 1: Create the Project Folder

```bash
mkdir -p /home/breakthrough/stock_signal_app
cd /home/breakthrough/stock_signal_app
```

Reason:

- keeps all app files in one directory.

### Step 2: Create a Python Virtual Environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Reason:

- isolates dependencies from the system Python installation.

### Step 3: Create `requirements.txt`

```text
streamlit>=1.35
yfinance>=0.2.60
pandas>=2.2
numpy>=1.26
plotly>=5.22
requests>=2.32
```

Reason for each dependency:

- `streamlit`: dashboard UI,
- `yfinance`: Yahoo Finance price/news data,
- `pandas`: tabular data handling,
- `numpy`: numerical calculations,
- `plotly`: interactive charts,
- `requests`: Telegram, Alpha Vantage, RSS/API HTTP calls.

### Step 4: Install Dependencies

```bash
pip install -r requirements.txt
```

Reason:

- installs everything needed to run the app.

### Step 5: Create `.env.example`

```text
TELEGRAM_BOT_TOKEN=your_t…here
TELEGRAM_CHAT_ID=your_telegram_chat_id_here
ALPHA_VANTAGE_API_KEY=your_a…here
# OPENAI_API_KEY=your_o…here
# LLM_API_KEY=your_l…here
# LLM_MODEL=gpt-4o-mini
# LLM_BASE_URL=https://api.openai.com/v1
```

Reason:

- documents environment variables without exposing real secrets.

### Step 6: Create `.gitignore`

```text
.env
.venv/
__pycache__/
*.pyc
.streamlit/
```

Reason:

- prevents secrets, virtual environments, and generated cache files from being committed.

### Step 7: Build the Streamlit Layout

In `streamlit_app.py`, start with:

- imports,
- page config,
- default watchlist,
- title,
- sidebar settings.

Reason:

- Streamlit makes it fast to create a working dashboard without a separate frontend/backend.

### Step 8: Add Environment Loading

Create:

```python
load_env_file()
```

Reason:

- allows `.env` values to be loaded without extra packages.

### Step 9: Add Yahoo Finance Price Fetching

Create:

```python
fetch_stock_data(ticker, period, interval)
```

Reason:

- retrieves OHLC candle data used for charts, indicators, and signals.

### Step 10: Add Indicator Calculations

Create:

```python
calculate_rsi(close)
add_indicators(...)
```

Add:

- RSI,
- EMA,
- MACD,
- SMA,
- Bollinger Bands.

Reason:

- indicators convert raw price data into interpretable trading signals.

### Step 11: Add Decision Logic

Create:

```python
apply_decision_logic(enriched)
```

Reason:

- combines all indicator values into one clear `BUY`, `SELL`, or `HOLD` decision.

### Step 12: Add Signal Summary Object

Create a dataclass:

```python
SignalSummary
```

Reason:

- keeps all final values for one ticker organized,
- makes Telegram messages and reports easier to generate.

### Step 13: Add Watchlist Scanner

Create:

```python
scan_watchlist(...)
```

Reason:

- lets the app analyze many stocks at once,
- creates the daily analysis table.

### Step 14: Add Charts

Create:

```python
build_chart(data, ticker)
build_macd_chart(data)
```

Reason:

- charts make the signal easier to verify visually.

### Step 15: Add Backtesting

Create:

```python
backtest(data)
```

Reason:

- provides a rough historical performance snapshot.

Important note:

- this backtest is simple and should not be treated as production-grade.

### Step 16: Add Yahoo Ticker News

Create:

```python
fetch_yahoo_ticker_news(ticker)
```

Reason:

- stock prices often move because of company-specific headlines.

### Step 17: Add Market/World News

Create:

```python
fetch_yahoo_market_rss()
```

Reason:

- world and macro news can move the whole market, even if a company has no direct headline.

### Step 18: Add Alpha Vantage News

Create:

```python
fetch_alpha_vantage_news(api_key, tickers, limit)
```

Reason:

- Alpha Vantage provides structured financial news sentiment when a key is available.

### Step 19: Add News Classification

Create:

```python
estimate_text_sentiment(text)
classify_market_impact(text)
find_influential_figure(text)
```

Reason:

- transforms raw headlines into useful dashboard categories.

### Step 20: Add LLM Analyst Report

Create:

```python
generate_analyst_report(summary, ticker_news, market_news)
local_analyst_report(payload)
```

Reason:

- gives the app an analyst/forecaster role,
- explains the decision in human language,
- falls back to local reporting if no LLM key is available.

### Step 21: Add Telegram Buttons

Create:

```python
send_telegram_message(...)
format_scan_message(...)
format_single_signal_message(...)
```

Reason:

- allows the user to manually send daily scanner updates or single-stock reports.

Manual buttons were chosen instead of automatic sending because Streamlit reruns the script often, and automatic sending could spam Telegram.

### Step 22: Run the App

```bash
cd /home/breakthrough/stock_signal_app
source .venv/bin/activate
streamlit run streamlit_app.py
```

Reason:

- starts the dashboard locally.

### Step 23: Validate the App

Run:

```bash
python3 -m compileall streamlit_app.py
```

Then test import:

```bash
python - <<'PY'
import streamlit_app as app
print('import ok')
print(app.parse_tickers('aapl, msft, nvda'))
PY
```

Reason:

- catches syntax errors,
- confirms the module imports successfully.

---

## 6. Feature Logic Summary

### Watchlist Scanner

Logic:

1. Read tickers from sidebar.
2. Fetch Yahoo Finance price data for each ticker.
3. Calculate indicators.
4. Apply decision scoring.
5. Return table sorted by signal priority and score.

Why chosen:

- gives a quick daily overview of multiple stocks.

### Detailed Stock Report

Logic:

1. User selects one ticker.
2. App fetches price data and news.
3. App calculates technical indicators.
4. App builds a signal summary.
5. App generates analyst report.
6. App displays chart, MACD, backtest, and news tabs.

Why chosen:

- lets the user move from broad scanning to deeper analysis.

### Buy/Sell/Hold Signal

Logic:

- Score strongly positive: buy.
- Score strongly negative: sell.
- Mixed score: hold.

Why chosen:

- transparent and explainable,
- avoids hidden black-box signals.

### News Intelligence

Logic:

- Fetch headlines,
- estimate sentiment,
- classify market impact,
- detect influential figures,
- show separate news sections.

Why chosen:

- news often explains price movement that indicators alone cannot explain.

### LLM-Guided Report

Logic:

- Build JSON payload from indicators, signal, risks, business news, and market news.
- Send to LLM if configured.
- Use local fallback if no key or if request fails.

Why chosen:

- supports the requested analyst/forecaster/report-generator role,
- keeps the app usable even without API credentials.

---

## 7. How to Configure Optional Services

### Telegram

Add to `.env`:

```text
TELEGRAM_BOT_TOKEN=your_real_bot_token
TELEGRAM_CHAT_ID=your_real_chat_id
```

Then restart Streamlit.

### Alpha Vantage

Add to `.env`:

```text
ALPHA_VANTAGE_API_KEY=your_real_alpha_vantage_key
```

Or paste it in the sidebar.

### LLM

For OpenAI-compatible APIs:

```text
OPENAI_API_KEY=your_real_key
LLM_MODEL=gpt-4o-mini
LLM_BASE_URL=https://api.openai.com/v1
```

Alternative:

```text
LLM_API_KEY=your_real_key
LLM_MODEL=your_model
LLM_BASE_URL=https://your-provider/v1
```

---

## 8. Validation Already Performed

The following validation was performed after the update:

```bash
python3 -m compileall streamlit_app.py
```

Result:

- compile succeeded.

A Python import test was also run:

```python
import streamlit_app as app
```

Result:

- import succeeded.

A sample ticker data test was run using AAPL.

Result:

- Yahoo Finance returned sample rows,
- indicators were calculated,
- a sample signal was generated,
- news function was callable.

---

## 9. Important Disclaimer

This app is a research and analysis tool only. It does not provide financial advice. Signals can be wrong. News can be delayed or incomplete. Technical indicators can fail during volatile markets. Any real trading decision should include independent research, risk controls, and ideally paper trading before live capital is used.
