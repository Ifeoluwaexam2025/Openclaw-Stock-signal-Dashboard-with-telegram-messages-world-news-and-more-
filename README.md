# Stock Signal Dashboard

This is the first working prototype for a stock signal application. It fetches historical stock candles from Yahoo Finance through the `yfinance` Python library, scans multiple tickers, draws red and green candlestick charts, calculates simple technical indicators, marks buy/sell signals, runs a small backtest, and can send signal updates through a Telegram bot.

This is a research tool, not financial advice. Do not trade real money from these signals without deeper testing, risk controls, and live-paper validation.

## Tech Stack Chosen

- Python: core application language.
- Streamlit: fast dashboard framework for the first prototype.
- yfinance: Yahoo Finance data access for historical OHLCV candles.
- pandas and numpy: data cleaning, indicators, and backtesting math.
- Plotly: interactive red/green candlestick charts and buy/sell markers.
- requests: Telegram Bot API calls.

I chose Streamlit first because it gets the useful app on screen quickly. If the idea proves useful, the next version can split into FastAPI for the backend and React for the frontend.

## What I Built

1. Created a new project folder: `stock_signal_app/`.
2. Added `requirements.txt` with the Python dependencies.
3. Added `.env.example` showing the Telegram environment variables needed.
4. Added `streamlit_app.py` as the main application.
5. Added a multi-stock scanner using a default watchlist of active large-cap and market ETF tickers.
6. Added Telegram setup through either sidebar fields or `.env` values.
7. Added explicit Telegram buttons for scanner updates, test messages, and selected-stock alerts.
8. Added this README with setup, run, Telegram, and implementation notes.

## Features

- Multi-ticker watchlist input.
- Default watchlist: `NVDA`, `TSLA`, `AAPL`, `MSFT`, `AMZN`, `META`, `GOOGL`, `AMD`, `SMCI`, `PLTR`, `SPY`, `QQQ`.
- Period selector: `3mo`, `6mo`, `1y`, `2y`, `5y`.
- Interval selector: `1d` or `1wk`.
- Red and green candlestick chart.
- Fast EMA and slow EMA overlays.
- RSI calculation.
- Buy marker when the fast EMA crosses above the slow EMA and RSI is not overbought.
- Sell marker when the fast EMA crosses below the slow EMA or RSI is very high.
- Backtest snapshot with trades, strategy return, buy-and-hold return, and win rate.
- Telegram test button.
- Telegram scanner update button.
- Telegram selected-stock signal button.

## Setup

From this directory:

If your machine does not already have Python packaging tools installed, install them first on Ubuntu/Debian:

```bash
sudo apt update
sudo apt install python3-pip python3.12-venv
```

Then create the app environment:

```bash
cd /home/breakthrough/stock_signal_app
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
streamlit run streamlit_app.py
```

Streamlit will print a local URL, usually:

```text
http://localhost:8501
```

## Stock Data Freshness

The app gets candle data from Yahoo Finance through `yfinance`. The freshness depends on the ticker, exchange, market session, and interval you choose.

For the current app:

- `1d` interval means each candle represents one trading day. During an open market session, the latest daily candle can update during the day, but it is not a broker-grade live feed.
- `1wk` interval means each candle represents one week, so the newest candle is the current or most recent trading week.
- The scanner table includes `Latest Candle`. That date is the timestamp Yahoo returned for the newest candle used by the app.
- If `Latest Candle` is today, the data is from the current trading day, subject to Yahoo/exchange delay.
- If `Latest Candle` is yesterday or older, the market may be closed, the ticker may not have traded today, the chosen interval may be weekly, or Yahoo may not have returned newer data.

Yahoo Finance says real-time data is available for some instruments during exchange market hours, and Yahoo also publishes exchange/provider delay information by market. So the answer is not always "seconds old" or "15 minutes old" for every symbol. For US stocks and ETFs, treat this app as a research scanner, not an execution-grade source. If you need second-by-second or guaranteed low-latency data, use a brokerage API or a paid market data provider.

Useful references:

- Yahoo Help: real-time data in Yahoo Finance: <https://help.yahoo.com/kb/finance-for-web/check-real-time-data-yahoo-finance-web-sln2321.html>
- Yahoo Help: exchanges and data providers: <https://help.yahoo.com/kb/SLN2310.html>

## Telegram Bot Setup

You need two values:

- `TELEGRAM_BOT_TOKEN`: the token from BotFather.
- `TELEGRAM_CHAT_ID`: the ID of the Telegram chat where the bot should send messages.

Step by step:

1. Open Telegram.
2. Search for `@BotFather`.
3. Send:

```text
/newbot
```

4. BotFather will ask for a display name. Send something like:

```text
Stock Signal Bot
```

5. BotFather will ask for a username. It must end with `bot`, for example:

```text
my_stock_signal_bot
```

6. BotFather will reply with a token that looks similar to:

```text
123456789:ABCDEF_your_real_token_here
```

That value is your `TELEGRAM_BOT_TOKEN`.

7. Open a chat with your new bot.
8. Press `Start` or send any message, for example:

```text
hello
```

9. Open this URL in your browser, replacing `YOUR_BOT_TOKEN` with the token from BotFather:

```text
https://api.telegram.org/botYOUR_BOT_TOKEN/getUpdates
```

10. Look for a response containing `chat`, then `id`. It will look roughly like this:

```json
{
  "message": {
    "chat": {
      "id": 123456789
    }
  }
}
```

The number is your `TELEGRAM_CHAT_ID`.

If `getUpdates` returns an empty `result`, send another message to your bot and refresh the URL.

11. You can either paste the bot token and chat ID into the Streamlit sidebar, or save them in `.env`.

For permanent local config, copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

12. Edit `.env`:

```text
TELEGRAM_BOT_TOKEN=your_real_bot_token
TELEGRAM_CHAT_ID=your_real_chat_id
```

13. Restart Streamlit if you edited `.env`.
14. Use `Send Telegram test message`, `Send scanner update to Telegram`, or `Send selected stock signal to Telegram`.

The app intentionally uses buttons instead of automatic checkbox sending so it does not spam Telegram on every Streamlit rerun.

## Signal Logic

The first strategy is intentionally simple:

- `BUY`: fast EMA crosses above slow EMA and RSI is below 70.
- `SELL`: fast EMA crosses below slow EMA or RSI rises above 75.
- `HOLD`: no fresh signal on the latest candle.

This is a baseline strategy, not a final prediction engine. The next step is to compare multiple strategies and only keep ones that survive backtesting.

## Suggested Next Steps

1. Save signal history to SQLite.
2. Send Telegram notifications only when a new signal appears, not every button click.
3. Add a scheduled scanner process that runs every market day.
4. Add more strategies: MACD, Bollinger Bands, breakout with volume confirmation.
5. Add stronger backtesting metrics: max drawdown, average trade, profit factor, Sharpe ratio.
6. Add paper-trading mode before any real broker integration.
7. Later, add ML classification for probability-based buy/sell/hold signals.

## Files

- `streamlit_app.py`: the app.
- `requirements.txt`: dependencies.
- `.env.example`: Telegram configuration template.
- `README.md`: this documentation.

## Telegram Multi-User Bot Commands

A separate Telegram bot runner is available in `telegram_bot.py`. It uses SQLite via `database.py` and stores data in `stock_signal_app.db`.

Run manually:

```bash
cd /home/breakthrough/stock_signal_app
source .venv/bin/activate
TELEGRAM_BOT_TOKEN=your_token_here python telegram_bot.py
```

The bot is intentionally separate from Streamlit so dashboard reruns do not send repeated Telegram messages.

### Supported Commands

- `/start` — register/update Telegram user and show main inline menu.
- `/help` — explain commands.
- `/stocks` — add, remove, view, or analyze stock watchlist.
- `/crypto` — add, remove, view, or analyze crypto watchlist. Symbols like `BTC` are saved internally as `BTC-USD`.
- `/news` — choose business, world, stock market, crypto, influential figure, regulation, or AI/tech news.
- `/signals` — show latest Buy/Hold/Sell signals for the user's saved stock and crypto watchlists.
- `/watchlist` — show the user's saved stock and crypto watchlists.
- `/report` — generate daily stock, daily crypto, or full market report.
- `/alerts` — toggle alert preferences: Buy Signals, Sell Signals, High Risk News, Daily Morning Report, Crypto Volatility Alert.
- `/settings` — update risk profile and prompt for timezone, currency, report time, or notification frequency.

Every Telegram user has an isolated watchlist keyed by `telegram_user_id`. The bot does not share one user's watchlist with another user.

All reports include: "This is for research and educational purposes only. It is not financial advice."

## Deployment: Dashboard, Telegram Bot, and Daily Reports

The app now has three separated entry points:

- `streamlit_app.py` — Streamlit dashboard web app.
- `telegram_bot.py` — Telegram command bot for `/start`, `/stocks`, `/crypto`, `/signals`, `/report`, `/alerts`, `/settings`, etc.
- `daily_report.py` — automated scheduled daily Telegram reports for all registered users.

### Daily Report Runner

Manual run:

```bash
cd /home/breakthrough/stock_signal_app
source .venv/bin/activate
TELEGRAM_BOT_TOKEN=*** python daily_report.py
```

`daily_report.py` will:

- load all Telegram users from `stock_signal_app.db`
- read each user's saved stock and crypto watchlists
- run existing signal logic
- generate stock signals, crypto signals, top risks, news summary, confidence scores, and disclaimer
- send one report to each Telegram user
- save each report in the `reports` table
- continue to the next user if one user fails

Required environment variable:

```bash
TELEGRAM_BOT_TOKEN=your_bot_token
```

Optional environment variables used by the broader dashboard logic:

```bash
OPENAI_API_KEY=...
ALPHA_VANTAGE_API_KEY=...
```

### Render Deployment

A starter `render.yaml` is included with:

- Streamlit web service: `streamlit_app.py`
- Telegram bot worker: `telegram_bot.py`
- Daily cron job: `daily_report.py`

Important SQLite note: Render services may use ephemeral filesystems depending on plan/configuration. For production persistence, attach a persistent disk where supported or migrate the database layer to managed Postgres. Do not hardcode secrets in `render.yaml`; set `TELEGRAM_BOT_TOKEN` and API keys in Render environment variables.

The daily cron schedule in `render.yaml` is:

```yaml
schedule: "0 6 * * *"
```

That is 06:00 UTC daily. Adjust it in Render if you want a different report time.

## Paper Trading / Portfolio Simulator

The dashboard includes a simulated-money paper trading page:

- Open Streamlit and choose **Trading** in the sidebar.
- The default virtual starting balance is `$100,000`.
- Use the **Trade** tab to manually confirm simulated BUY/SELL orders.
- Positions, cash, transactions, realized P/L, snapshots, and reset state are persisted in SQLite.
- No brokerage connection exists and no real orders are placed.

Safety label shown in the UI:

```text
PAPER TRADING — SIMULATED MONEY
This simulator is for educational purposes only. Trades use virtual funds and do not constitute financial advice or real market transactions.
```

Paper trading uses the existing Yahoo Finance/yfinance data layer through `fetch_stock_data()`. If a current price is unavailable, the UI explains the issue instead of silently using zero.

### Paper Trading Telegram Commands

Read-only Telegram commands are available:

```text
/portfolio
/balance
/positions
/trades
```

Telegram does not support BUY or SELL commands. Trades must be explicitly confirmed in the web dashboard.

### Paper Trading Tests

```bash
cd /home/breakthrough/stock_signal_app
source .venv/bin/activate
python3 -m unittest tests.test_paper_trading -v
```

## Signal → Paper Trade → Performance Tracking

The Trading page includes a **Signal Performance** section that measures how application-generated BUY/SELL/HOLD recommendations behaved after they were captured.

Flow:

1. The analysis dashboard generates a signal from the existing technical indicators.
2. Click **Paper Trade** to prefill the Trading page.
3. The user still chooses quantity and confirms a simulated BUY/SELL manually.
4. If confirmed from a signal, the app stores a point-in-time signal snapshot and links it to the paper transaction.
5. Later, signal performance is evaluated separately from portfolio P/L.

Tracked horizons:

- 1 day
- 3 days
- 7 days
- 14 days
- 30 days

Evaluation method:

- Signal snapshots store only information available at signal/trade time.
- Future return uses the first available close on or after the target horizon date.
- This handles weekends and market holidays by using the next available trading row for stocks.
- Crypto uses the same existing Yahoo Finance data layer and can evaluate continuously available daily rows.
- BUY direction success means return after the horizon is positive.
- SELL direction success means return after the horizon is negative.
- HOLD signals report subsequent movement but are not counted as direction success/failure.
- Pending horizons are not counted until enough future price data exists.

Signal performance is intentionally separate from paper portfolio performance. Portfolio metrics answer: “How did my simulated trades perform?” Signal metrics answer: “How did the app’s recommendations perform after they were generated?”

Read-only Telegram commands:

```text
/signalstats
/performance
/signals AAPL
```

Historical paper-trading and signal performance do not guarantee future results. For educational purposes only; not financial advice.
