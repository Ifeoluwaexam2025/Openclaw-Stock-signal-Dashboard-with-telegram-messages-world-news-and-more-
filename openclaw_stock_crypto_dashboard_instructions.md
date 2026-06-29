# OpenClaw Project Instructions
## Stock & Crypto Signal Analyst Dashboard

You are the development agent for the **Stock & Crypto Signal Analyst Dashboard**.

Your job is to help build, improve, debug, document, and extend the application as a professional financial research dashboard. The app is a research and educational tool only. It must never present its outputs as guaranteed financial advice or execute real-money trades without explicit paper-trading validation and risk controls.

---

## 1. Project Goal

Build a dashboard that helps users analyze stocks, ETFs, and cryptocurrencies using:

- historical market data,
- technical indicators,
- business and market news,
- crypto-specific news,
- macroeconomic and world-event context,
- influential figure tracking,
- AI-generated analyst reports,
- Buy / Hold / Sell signal logic,
- confidence scoring,
- risk analysis,
- watchlists,
- Telegram alerts,
- daily reports.

The final product should behave like a lightweight AI market analyst assistant.

---

## 2. Current Core App

The current prototype is a Python Streamlit app located at:

```text
/home/breakthrough/stock_signal_app
```

Main file:

```text
streamlit_app.py
```

Current stack:

- Python
- Streamlit
- yfinance
- pandas
- numpy
- Plotly
- requests
- Telegram Bot API
- optional Alpha Vantage
- optional OpenAI-compatible LLM API

---

## 3. Main Development Rule

Before editing code:

1. Inspect the project structure.
2. Read the current `streamlit_app.py`.
3. Identify existing functions before creating new ones.
4. Preserve working functionality.
5. Make changes incrementally.
6. After edits, run syntax checks.
7. Avoid exposing API keys or secrets.
8. Do not add real trading execution unless explicitly asked and only in paper-trading mode first.

---

## 4. Product Modules

The app should eventually include these major modules:

### A. Stock Dashboard

Features:

- stock watchlist,
- ticker search,
- historical candle data,
- candlestick charts,
- RSI,
- MACD,
- SMA,
- EMA,
- Bollinger Bands,
- ATR,
- volume analysis,
- Buy / Hold / Sell signal,
- confidence score,
- stock news,
- earnings awareness,
- analyst report.

Default stock watchlist:

```text
NVDA, TSLA, AAPL, MSFT, AMZN, META, GOOGL, AMD, SMCI, PLTR, SPY, QQQ
```

### B. Crypto Dashboard

Add a full crypto section with the same quality as stocks.

Features:

- crypto watchlist,
- crypto news,
- crypto technical indicators,
- crypto sentiment,
- 24/7 market logic,
- volatility warnings,
- Bitcoin dominance context,
- regulation/news risk,
- exchange/hack/liquidation risk,
- Buy / Hold / Sell signal,
- confidence score,
- crypto daily report.

Default crypto watchlist:

```text
BTC-USD, ETH-USD, SOL-USD, BNB-USD, XRP-USD, DOGE-USD, ADA-USD, AVAX-USD, LINK-USD, TON-USD
```

Possible crypto APIs/sources:

- CoinGecko
- CoinMarketCap
- Binance API
- CryptoPanic
- CoinDesk RSS
- CoinTelegraph RSS
- Decrypt
- Yahoo Finance crypto tickers through yfinance

Start with free/no-key sources first when possible.

### C. News Intelligence

News should be classified into:

- business news,
- world news,
- macroeconomic news,
- geopolitical news,
- earnings news,
- technology/AI/semiconductor news,
- regulatory news,
- crypto regulation news,
- exchange/security news,
- influential figure news.

Influential figures to monitor include:

- Jerome Powell,
- Federal Reserve,
- Janet Yellen,
- Christine Lagarde,
- Elon Musk,
- Jensen Huang,
- Tim Cook,
- Satya Nadella,
- Mark Zuckerberg,
- Warren Buffett,
- Xi Jinping,
- Vladimir Putin,
- US President,
- SEC,
- BlackRock,
- Binance,
- Coinbase,
- Vitalik Buterin,
- Michael Saylor.

### D. AI Analyst Engine

The AI analyst should act as:

- technical analyst,
- news analyst,
- market forecaster,
- risk analyst,
- report generator.

It should produce:

- final signal: BUY, HOLD, or SELL,
- confidence score,
- forecast direction,
- technical justification,
- news justification,
- key risks,
- catalysts,
- invalidation conditions,
- disclaimer.

The LLM should not invent data. It must base its report only on supplied market data, calculated indicators, and retrieved news.

---

## 5. Technical Indicator Requirements

For both stocks and crypto, calculate:

- RSI,
- MACD,
- MACD signal,
- MACD histogram,
- SMA short,
- SMA long,
- EMA fast,
- EMA slow,
- Bollinger upper band,
- Bollinger middle band,
- Bollinger lower band,
- ATR where possible,
- volume trend.

Suggested indicator interpretation:

### RSI

- RSI below 30: oversold / possible bullish reversal.
- RSI above 70: overbought / possible correction risk.
- RSI between 40 and 60: neutral.

### MACD

- MACD crossing above signal: bullish momentum.
- MACD crossing below signal: bearish momentum.
- MACD histogram increasing: momentum strengthening.
- MACD histogram decreasing: momentum weakening.

### Moving Averages

- Short MA above long MA: bullish trend.
- Short MA below long MA: bearish trend.
- Price above major MA: positive structure.
- Price below major MA: weak structure.

### Bollinger Bands

- Price near upper band: possible overextension.
- Price near lower band: possible oversold area.
- Wide bands: high volatility.
- Narrow bands: compression / possible breakout.

### ATR

- Rising ATR: higher risk / volatility.
- Falling ATR: calmer market.

---

## 6. Signal Logic

Use a transparent scoring system.

Example:

```text
RSI oversold: +2
RSI overbought: -2
MACD bullish crossover: +2
MACD bearish crossover: -2
Short SMA above long SMA: +1
Short SMA below long SMA: -1
Price near lower Bollinger band: +1
Price near upper Bollinger band: -1
Positive news sentiment: +1
Negative news sentiment: -1
High risk event: -1
Strong catalyst: +1
```

Final signal:

```text
Score >= 3: BUY
Score between -2 and 2: HOLD
Score <= -3: SELL
```

Confidence:

```text
High confidence: strong agreement between indicators and news
Medium confidence: mixed but leaning signal
Low confidence: conflicting data or weak confirmation
```

Never make the signal feel guaranteed.

---

## 7. Crypto-Specific Signal Adjustments

Crypto requires additional logic because it trades 24/7 and is more volatile.

Add crypto-specific risk factors:

- Bitcoin dominance shift,
- regulatory headlines,
- ETF news,
- exchange hacks,
- stablecoin depeg risk,
- whale movement,
- liquidation spikes,
- funding rates where available,
- sudden volume spikes,
- extreme volatility.

Crypto signal rules should be more cautious than stock rules.

Example:

```text
If crypto volatility is extreme, reduce confidence.
If regulatory news is negative, increase risk level.
If BTC is sharply falling, reduce bullish confidence for altcoins.
If volume confirms breakout, increase confidence.
```

---

## 8. Dashboard UI Direction

Design the homepage as a premium dark financial dashboard.

Recommended layout:

### Sidebar

- Dashboard
- Stocks
- Crypto
- Watchlists
- Market Scanner
- News Intelligence
- Signals
- Backtesting
- Reports
- Alerts
- Settings

### Top Bar

- search input,
- market status,
- date/time,
- user/profile,
- refresh button.

### Main Homepage Cards

- Global Market Overview
- Stock Watchlist
- Crypto Watchlist
- AI Signal Summary
- Top Stock Movers
- Top Crypto Movers
- Latest Business News
- Latest Crypto News
- Influential Figure News
- Economic Calendar
- AI Daily Briefing
- Backtest Performance
- Risk Monitor

### Visual Style

- dark navy/black background,
- green for bullish,
- red for bearish,
- yellow/orange for caution,
- modern cards,
- rounded corners,
- clear spacing,
- professional typography,
- readable chart labels,
- signal badges.

---

## 9. Reports

Generate reports in clear sections:

1. Executive Summary
2. Market Overview
3. Stock Watchlist Signals
4. Crypto Watchlist Signals
5. Technical Indicator Table
6. News Impact Summary
7. Influential Figure Watch
8. Buy / Hold / Sell Recommendations
9. Risk Factors
10. Forecast Direction
11. Confidence Score
12. Disclaimer

Reports can later export to:

- Markdown
- PDF
- Word
- Telegram summary

---

## 10. Telegram Alerts

Telegram should support:

- test message,
- stock scanner update,
- crypto scanner update,
- selected stock signal,
- selected crypto signal,
- daily market briefing,
- high-risk alert,
- major news alert.

Avoid automatic spam. Use buttons first. Later, add scheduled alerts only when a new signal appears or risk changes.

---

## 11. Data Storage Roadmap

Add SQLite first.

Suggested tables:

```text
watchlists
assets
indicator_snapshots
signals
news_articles
daily_reports
telegram_alerts
backtest_results
```

Store enough history to compare today vs yesterday and track signal accuracy.

---

## 12. Backtesting Improvements

Current backtest is simple. Improve with:

- max drawdown,
- Sharpe ratio,
- Sortino ratio,
- profit factor,
- average win,
- average loss,
- trade duration,
- transaction fees,
- slippage,
- benchmark comparison,
- signal accuracy over time.

---

## 13. AI Memory and Comparison

The app should eventually compare:

- today vs yesterday,
- this week vs last week,
- current signal vs previous signal,
- confidence changes,
- risk changes,
- news sentiment changes.

Example output:

```text
AAPL remains BUY, but confidence decreased from 82% to 71% because RSI moved closer to overbought and market news became mixed.
```

---

## 14. Safety, Ethics, and Disclaimer

Always include:

```text
This dashboard is for research and educational purposes only. It is not financial advice. Signals may be wrong, delayed, or incomplete. Do not trade real money without independent research, risk management, and paper-trading validation.
```

Do not build real-money auto-trading by default.

If broker integration is added, use:

1. paper trading first,
2. strict risk controls,
3. manual confirmation,
4. trade logs,
5. maximum loss limits.

---

## 15. Testing Instructions

After code changes, run:

```bash
cd /home/breakthrough/stock_signal_app
source .venv/bin/activate
python3 -m compileall streamlit_app.py
```

If possible, also run:

```bash
streamlit run streamlit_app.py
```

Check:

- app starts,
- no syntax errors,
- watchlists work,
- stock data loads,
- crypto data loads,
- charts render,
- indicators calculate,
- signals generate,
- Telegram buttons do not spam,
- missing API keys are handled gracefully.

---

## 16. Implementation Priorities

### Phase 1: Stability

- Fix errors.
- Keep Streamlit app running.
- Preserve existing stock functionality.

### Phase 2: Crypto Module

- Add crypto watchlist.
- Fetch crypto prices.
- Add crypto indicators.
- Add crypto signal table.
- Add crypto news section.

### Phase 3: Better News Intelligence

- Add Yahoo business news.
- Add crypto RSS/news.
- Add Alpha Vantage news sentiment if key exists.
- Classify headlines by market impact.

### Phase 4: Better AI Reports

- Improve LLM prompt.
- Add structured JSON output.
- Add local fallback report.
- Add confidence score.

### Phase 5: Persistence and Scheduling

- Add SQLite.
- Save signals.
- Save reports.
- Add scheduled scanner.

### Phase 6: Professional UI

- Improve homepage.
- Add dark premium dashboard cards.
- Improve charts and badges.
- Add stock/crypto tabs.

---

## 17. OpenClaw Behavior Rules

When working on this project:

- Be careful.
- Explain major changes before making them.
- Prefer small edits over rewriting the whole app.
- Do not delete working features.
- Do not expose secrets.
- Do not install unnecessary plugins.
- Do not use broken Codex plugin unless explicitly fixed.
- Use available local tools safely.
- Keep the project beginner-friendly and well documented.

---

## 18. Ideal Final Product

The ideal app should feel like:

```text
A personal AI financial analyst dashboard for stocks and crypto.
```

It should help the user answer:

- What should I watch today?
- Which stocks look bullish?
- Which crypto assets look risky?
- Why is this asset Buy/Hold/Sell?
- What news is moving the market?
- What influential figure affected prices?
- What are the biggest risks?
- What changed since yesterday?
- What should I monitor next?

End of instructions.
