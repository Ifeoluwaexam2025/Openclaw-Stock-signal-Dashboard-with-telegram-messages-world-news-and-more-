"""Telegram bot command system for the Stock & Crypto Signal Analyst Dashboard.

Run manually with:
    TELEGRAM_BOT_TOKEN=... python telegram_bot.py

This module intentionally stays separate from Streamlit so dashboard reruns do not
spam Telegram or start duplicate bot loops.
"""

from __future__ import annotations

import os
import time
from typing import Any

import requests

from database import (
    add_to_watchlist,
    get_alert_preferences,
    get_user_settings,
    get_watchlist,
    init_db,
    register_user,
    remove_from_watchlist,
    save_report,
    save_signal,
    set_alert_preference,
    update_user_setting,
)
from paper_trading import calculate_portfolio_value, get_transaction_history
from signal_performance import summarize_signal_performance, get_signal_history, update_pending_signal_performance
from streamlit_app import (
    add_indicators,
    crypto_daily_report,
    enrich_news_items,
    fetch_crypto_news,
    fetch_stock_data,
    fetch_yahoo_market_rss,
    fetch_yahoo_ticker_news,
    format_news_message,
    format_scan_message,
    generate_analyst_report,
    parse_tickers,
    scan_crypto_watchlist,
    scan_watchlist,
    summarize_signal,
)

DISCLAIMER = "This is for research and educational purposes only. It is not financial advice."

DEFAULT_STOCKS = ["AAPL", "TSLA", "NVDA"]
DEFAULT_CRYPTOS = ["BTC-USD", "ETH-USD", "SOL-USD"]
ALERT_TYPES = ["Buy Signals", "Sell Signals", "High Risk News", "Daily Morning Report", "Crypto Volatility Alert"]
NEWS_CATEGORIES = ["Business News", "World News", "Stock Market News", "Crypto News", "Influential Figures", "Regulation News", "AI & Tech News"]

USER_STATES: dict[str, dict[str, str]] = {}


def load_env_file() -> None:
    env_path = ".env"
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def telegram_api(method: str, payload: dict[str, Any]) -> dict[str, Any]:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set.")
    try:
        response = requests.post(f"https://api.telegram.org/bot{token}/{method}", json=payload, timeout=60)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.ReadTimeout:
        # Let the polling loop decide whether to continue silently. Read timeouts
        # are common with long polling and should not stop the bot.
        raise
    except requests.exceptions.RequestException as exc:
        # Preserve the exception type for callers while adding one clear log line.
        print(f"Telegram API network error during {method}: {exc}")
        raise


def make_button(text: str, callback_data: str) -> dict[str, str]:
    return {"text": text, "callback_data": callback_data}


def keyboard(rows: list[list[tuple[str, str]]]) -> dict[str, Any]:
    return {"inline_keyboard": [[make_button(text, data) for text, data in row] for row in rows]}


def send_message(chat_id: str | int, text: str, reply_markup: dict[str, Any] | None = None) -> None:
    payload: dict[str, Any] = {"chat_id": chat_id, "text": text[:3900]}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    telegram_api("sendMessage", payload)


def answer_callback(callback_query_id: str, text: str = "") -> None:
    telegram_api("answerCallbackQuery", {"callback_query_id": callback_query_id, "text": text[:180]})


def normalize_crypto_symbol(symbol: str) -> str:
    clean = symbol.strip().upper().replace("/USD", "").replace("-USD", "")
    return f"{clean}-USD"


def normalize_symbols(raw: str, asset_type: str) -> list[str]:
    symbols = parse_tickers(raw)
    if asset_type == "crypto":
        return [normalize_crypto_symbol(symbol) for symbol in symbols]
    return [symbol.upper().replace("-USD", "") for symbol in symbols]


def ensure_user_from_message(message: dict[str, Any]) -> str:
    user = message.get("from", {})
    telegram_user_id = str(user.get("id") or message.get("chat", {}).get("id"))
    register_user(telegram_user_id, username=user.get("username"), first_name=user.get("first_name"))
    return telegram_user_id


def start_keyboard() -> dict[str, Any]:
    return keyboard(
        [
            [("Stocks", "menu:stocks"), ("Crypto", "menu:crypto")],
            [("News", "menu:news"), ("Signals", "menu:signals")],
            [("Watchlist", "menu:watchlist"), ("Report", "menu:report")],
            [("Alerts", "menu:alerts"), ("Settings", "menu:settings")],
        ]
    )


def handle_start(message: dict[str, Any]) -> None:
    user_id = ensure_user_from_message(message)
    first_name = message.get("from", {}).get("first_name") or "there"
    send_message(
        message["chat"]["id"],
        f"Welcome, {first_name}. I’m your Stock & Crypto Signal Analyst bot.\n\nChoose an area below.\n\n{DISCLAIMER}",
        start_keyboard(),
    )
    USER_STATES.pop(user_id, None)


def handle_help(message: dict[str, Any]) -> None:
    ensure_user_from_message(message)
    send_message(
        message["chat"]["id"],
        "Available commands:\n"
        "/start - Register and open main menu\n"
        "/help - Show this help\n"
        "/stocks - Manage stock watchlist and analysis\n"
        "/crypto - Manage crypto watchlist and analysis\n"
        "/news - Choose news categories\n"
        "/signals - Latest Buy/Hold/Sell signals\n"
        "/watchlist - Show your saved watchlists\n"
        "/report - Generate stock, crypto, or full report\n"
        "/alerts - Configure alert preferences\n"
        "/settings - User timezone, currency, risk profile, report time, and frequency\n"
        "/signalstats - Read-only 7-day signal performance\n"
        "/performance - Read-only 7-day signal performance\n"
        "/signals SYMBOL - Latest signal snapshots for a symbol\n\n"
        f"{DISCLAIMER}",
    )


def handle_stocks(message: dict[str, Any]) -> None:
    ensure_user_from_message(message)
    send_message(
        message["chat"]["id"],
        "Stocks menu. Use buttons, or send comma-separated tickers after choosing Add Stock or Remove Stock.",
        keyboard(
            [
                [("Add Stock", "stock:add"), ("Remove Stock", "stock:remove")],
                [("View Stock Watchlist", "stock:view"), ("Analyze Stock", "stock:analyze")],
            ]
        ),
    )


def handle_crypto(message: dict[str, Any]) -> None:
    ensure_user_from_message(message)
    send_message(
        message["chat"]["id"],
        "Crypto menu. Send symbols like BTC, ETH, SOL after choosing Add Crypto or Remove Crypto. I convert them to Yahoo format internally.",
        keyboard(
            [
                [("Add Crypto", "crypto:add"), ("Remove Crypto", "crypto:remove")],
                [("View Crypto Watchlist", "crypto:view"), ("Analyze Crypto", "crypto:analyze")],
            ]
        ),
    )


def handle_news(message: dict[str, Any]) -> None:
    ensure_user_from_message(message)
    send_message(
        message["chat"]["id"],
        "Choose a news category.",
        keyboard(
            [
                [("Business News", "news:business"), ("World News", "news:world")],
                [("Stock Market News", "news:stock"), ("Crypto News", "news:crypto")],
                [("Influential Figures", "news:figures"), ("Regulation News", "news:regulation")],
                [("AI & Tech News", "news:ai_tech")],
            ]
        ),
    )


def handle_report(message: dict[str, Any]) -> None:
    ensure_user_from_message(message)
    send_message(
        message["chat"]["id"],
        "Choose report type.",
        keyboard(
            [[("Daily Stock Report", "report:stock"), ("Daily Crypto Report", "report:crypto")], [("Full Market Report", "report:full")]]
        ),
    )


def handle_alerts(message: dict[str, Any]) -> None:
    user_id = ensure_user_from_message(message)
    prefs = get_alert_preferences(user_id)
    pref_text = "\n".join([f"- {p['alert_type']}: {'on' if p['enabled'] else 'off'}" for p in prefs]) or "No preferences set yet."
    send_message(
        message["chat"]["id"],
        f"Alert preferences:\n{pref_text}\n\nTap to toggle.",
        keyboard([[(name, f"alert:toggle:{name}")] for name in ALERT_TYPES]),
    )


def handle_settings(message: dict[str, Any]) -> None:
    user_id = ensure_user_from_message(message)
    settings = get_user_settings(user_id)
    send_message(
        message["chat"]["id"],
        "Settings:\n"
        f"Timezone: {settings.get('timezone')}\n"
        f"Currency: {settings.get('currency')}\n"
        f"Risk profile: {settings.get('risk_profile')}\n"
        f"Report time: {settings.get('report_time')}\n"
        f"Notification frequency: {settings.get('notification_frequency')}\n\n"
        "Choose a setting to update.",
        keyboard(
            [
                [("Conservative", "setting:risk_profile:Conservative"), ("Balanced", "setting:risk_profile:Balanced"), ("Aggressive", "setting:risk_profile:Aggressive")],
                [("Timezone", "setting_prompt:timezone"), ("Currency", "setting_prompt:currency")],
                [("Report Time", "setting_prompt:report_time"), ("Frequency", "setting_prompt:notification_frequency")],
            ]
        ),
    )


def watchlist_symbols(user_id: str, asset_type: str, defaults: list[str]) -> list[str]:
    rows = get_watchlist(user_id, asset_type)
    return [row["symbol"] for row in rows] or defaults


def generate_scan_for_user(user_id: str, asset_type: str) -> tuple[str, Any]:
    if asset_type == "crypto":
        symbols = watchlist_symbols(user_id, "crypto", DEFAULT_CRYPTOS)
        news = fetch_crypto_news()
        scan = scan_crypto_watchlist(symbols, "3mo", "1d", 9, 21, 14, 20, 50, 20, news)
        for _, row in scan.iterrows():
            save_signal(user_id, "crypto", row["Ticker"], row["Signal"], row.get("Confidence %"), row.get("Risk Level"), row.get("Justification"))
        return format_scan_message(scan, "Your latest crypto signals"), scan

    symbols = watchlist_symbols(user_id, "stock", DEFAULT_STOCKS)
    scan = scan_watchlist(symbols, "3mo", "1d", 9, 21, 14, 20, 50, 20)
    for _, row in scan.iterrows():
        save_signal(user_id, "stock", row["Ticker"], row["Signal"], row.get("Confidence %"), row.get("Risk Level"), row.get("Justification"))
    return format_scan_message(scan, "Your latest stock signals"), scan


def handle_signals(message: dict[str, Any]) -> None:
    user_id = ensure_user_from_message(message)
    stock_text, _ = generate_scan_for_user(user_id, "stock")
    crypto_text, _ = generate_scan_for_user(user_id, "crypto")
    send_message(message["chat"]["id"], f"{stock_text}\n\n{crypto_text}")


def handle_watchlist(message: dict[str, Any]) -> None:
    user_id = ensure_user_from_message(message)
    stocks = [row["symbol"] for row in get_watchlist(user_id, "stock")]
    cryptos = [row["symbol"] for row in get_watchlist(user_id, "crypto")]
    send_message(
        message["chat"]["id"],
        "Your watchlists:\n"
        f"Stocks: {', '.join(stocks) if stocks else 'none yet'}\n"
        f"Crypto: {', '.join(cryptos) if cryptos else 'none yet'}",
    )


def get_news_by_category(category: str) -> list[dict[str, Any]]:
    market_news = enrich_news_items(fetch_yahoo_market_rss())
    crypto_news = fetch_crypto_news()
    if category == "crypto":
        return crypto_news
    if category == "figures":
        return [item for item in market_news + crypto_news if item.get("influential_figure")]
    if category == "regulation":
        return [item for item in market_news + crypto_news if "regulation" in str(item.get("impact", "")).lower() or "sec" in str(item.get("title", "")).lower()]
    if category == "ai_tech":
        return [item for item in market_news if item.get("impact") == "Technology / sector" or "AI" in item.get("title", "")]
    if category == "world":
        return [item for item in market_news if item.get("impact") in ["Macro / rates", "Geopolitical"]]
    return market_news


def generate_report_for_user(user_id: str, report_type: str) -> str:
    stock_text, _ = generate_scan_for_user(user_id, "stock")
    crypto_text, crypto_scan = generate_scan_for_user(user_id, "crypto")
    crypto_news = fetch_crypto_news()
    if report_type == "stock":
        content = f"Daily Stock Report\n\n{stock_text}\n\n{DISCLAIMER}"
    elif report_type == "crypto":
        content = f"Daily Crypto Report\n\n{crypto_text}\n\n{crypto_daily_report(crypto_scan, crypto_news)}\n\n{DISCLAIMER}"
    else:
        content = f"Full Market Report\n\n{stock_text}\n\n{crypto_text}\n\n{format_news_message('Top Market News', enrich_news_items(fetch_yahoo_market_rss()), 5)}\n\n{format_news_message('Top Crypto News', crypto_news, 5)}\n\n{DISCLAIMER}"
    save_report(user_id, report_type, content)
    return content


def handle_signal_performance_command(message: dict[str, Any], command: str, args: list[str]) -> None:
    user_id = ensure_user_from_message(message)
    chat_id = message["chat"]["id"]
    try:
        update_pending_signal_performance(user_id, fetch_stock_data, limit=10)
    except Exception:
        pass
    if command == "/signals" and args:
        symbol = args[0].upper()
        rows = get_signal_history(user_id, symbol=symbol, limit=10)
        if not rows:
            send_message(chat_id, f"No signal snapshots found for {symbol}.")
            return
        lines = [f"Latest Signal Snapshots — {symbol}"]
        for row in rows:
            linked = "linked" if row.get("linked_transaction_id") else "unlinked"
            lines.append(
                f"{row['created_at']} — {row['signal_type']} @ ${row['signal_price']} "
                f"conf {row.get('signal_confidence', 'N/A')}% | 7D {row.get('return_7d', 'pending')} | {linked}"
            )
        send_message(chat_id, "\n".join(lines))
        return

    stats = summarize_signal_performance(user_id, horizon=7)
    rate = "N/A" if stats["direction_success_rate"] is None else f"{stats['direction_success_rate']:.1f}%"
    content = (
        "Signal Performance — 7 Days\n"
        "Historical paper-trading and signal performance do not guarantee future results.\n\n"
        f"Evaluated: {stats['signals_evaluated']}\n"
        f"Direction Success: {rate}\n"
        f"Average Post-Signal Return: {stats['average_return_pct']:+.2f}%\n"
        f"BUY: {stats['buy_signals']} signals\n"
        f"SELL: {stats['sell_signals']} signals\n"
        f"HOLD: {stats['hold_signals']} signals\n\n"
        "Read-only. No real or Telegram trades are placed."
    )
    send_message(chat_id, content)


def handle_paper_portfolio_command(message: dict[str, Any], command: str) -> None:
    user_id = ensure_user_from_message(message)
    chat_id = message["chat"]["id"]
    try:
        portfolio = calculate_portfolio_value(user_id, fetch_stock_data)
    except Exception as exc:
        send_message(chat_id, f"Could not load paper portfolio: {exc}")
        return

    if command in {"/portfolio", "/balance"}:
        content = (
            "PAPER TRADING — SIMULATED MONEY\n"
            "Read-only Telegram portfolio summary.\n\n"
            f"Value: ${portfolio['total_value']:,.2f}\n"
            f"Cash: ${portfolio['cash']:,.2f}\n"
            f"Invested: ${portfolio['invested_value']:,.2f}\n"
            f"Realized P/L: ${portfolio['realized_profit_loss']:,.2f}\n"
            f"Unrealized P/L: ${portfolio['unrealized_profit_loss']:,.2f}\n"
            f"Total P/L: ${portfolio['total_return']:,.2f} ({portfolio['total_return_pct']:+.2f}%)\n\n"
            "Educational simulator only. No real trades are placed."
        )
        send_message(chat_id, content)
        return

    if command == "/positions":
        positions = portfolio["positions"]
        if not positions:
            send_message(chat_id, "No open paper positions yet.")
            return
        lines = ["Open Paper Positions"]
        for row in positions[:20]:
            lines.append(
                f"{row['Symbol']} ({row['Asset Type']}): {row['Quantity']} @ avg ${row['Average Cost']:,.2f} | "
                f"price ${row['Current Price']:,.2f} | value ${row['Market Value']:,.2f} | P/L ${row['Unrealized P/L']:,.2f} ({row['Return %']:+.2f}%)"
            )
        send_message(chat_id, "\n".join(lines))
        return

    if command == "/trades":
        trades = get_transaction_history(user_id, limit=15)
        if not trades:
            send_message(chat_id, "No paper trades yet.")
            return
        lines = ["Latest Paper Trades"]
        for trade in trades:
            pl = trade.get("realized_profit_loss")
            pl_text = f" | Realized P/L ${pl}" if pl not in {None, ""} else ""
            lines.append(
                f"{trade['timestamp']} — {trade['transaction_type']} {trade['quantity']} {trade['symbol']} "
                f"@ ${trade['execution_price']} = ${trade['total_value']}{pl_text}"
            )
        send_message(chat_id, "\n".join(lines))


def handle_text_state(message: dict[str, Any], user_id: str, text: str) -> bool:
    state = USER_STATES.get(user_id)
    if not state:
        return False
    chat_id = message["chat"]["id"]
    action = state.get("action")
    asset_type = state.get("asset_type")
    if action in {"add", "remove"} and asset_type in {"stock", "crypto"}:
        symbols = normalize_symbols(text, asset_type)
        for symbol in symbols:
            if action == "add":
                add_to_watchlist(user_id, asset_type, symbol)
            else:
                remove_from_watchlist(user_id, asset_type, symbol)
        USER_STATES.pop(user_id, None)
        verb = "Added" if action == "add" else "Removed"
        send_message(chat_id, f"{verb}: {', '.join(symbols)}")
        return True
    if action == "setting":
        key = state.get("key")
        if key:
            update_user_setting(user_id, key, text.strip())
            USER_STATES.pop(user_id, None)
            send_message(chat_id, f"Updated {key} to {text.strip()}.")
            return True
    return False


def handle_message(message: dict[str, Any]) -> None:
    text = (message.get("text") or "").strip()
    if not text:
        return
    user_id = ensure_user_from_message(message)
    if handle_text_state(message, user_id, text):
        return

    parts = text.split()
    command = parts[0].lower()
    args = parts[1:]
    if command == "/start":
        handle_start(message)
    elif command == "/help":
        handle_help(message)
    elif command == "/stocks":
        handle_stocks(message)
    elif command == "/crypto":
        handle_crypto(message)
    elif command == "/news":
        handle_news(message)
    elif command == "/signals" and args:
        handle_signal_performance_command(message, command, args)
    elif command == "/signals":
        handle_signals(message)
    elif command == "/watchlist":
        handle_watchlist(message)
    elif command == "/report":
        handle_report(message)
    elif command == "/alerts":
        handle_alerts(message)
    elif command == "/settings":
        handle_settings(message)
    elif command in {"/portfolio", "/balance", "/positions", "/trades"}:
        handle_paper_portfolio_command(message, command)
    elif command in {"/signalstats", "/performance"}:
        handle_signal_performance_command(message, command, args)
    else:
        send_message(message["chat"]["id"], "I didn't understand that yet. Use /help to see commands.")


def handle_callback(callback: dict[str, Any]) -> None:
    data = callback.get("data", "")
    message = callback.get("message", {})
    user = callback.get("from", {})
    user_id = str(user.get("id"))
    register_user(user_id, username=user.get("username"), first_name=user.get("first_name"))
    chat_id = message.get("chat", {}).get("id")
    answer_callback(callback.get("id", ""))

    if data == "menu:stocks":
        handle_stocks({"chat": {"id": chat_id}, "from": user})
    elif data == "menu:crypto":
        handle_crypto({"chat": {"id": chat_id}, "from": user})
    elif data == "menu:news":
        handle_news({"chat": {"id": chat_id}, "from": user})
    elif data == "menu:signals":
        handle_signals({"chat": {"id": chat_id}, "from": user})
    elif data == "menu:watchlist":
        handle_watchlist({"chat": {"id": chat_id}, "from": user})
    elif data == "menu:report":
        handle_report({"chat": {"id": chat_id}, "from": user})
    elif data == "menu:alerts":
        handle_alerts({"chat": {"id": chat_id}, "from": user})
    elif data == "menu:settings":
        handle_settings({"chat": {"id": chat_id}, "from": user})
    elif data in {"stock:add", "stock:remove", "crypto:add", "crypto:remove"}:
        asset_type, action = data.split(":")
        USER_STATES[user_id] = {"asset_type": asset_type, "action": action}
        send_message(chat_id, f"Send comma-separated {asset_type} symbols to {action}. Example: {'AAPL, TSLA, NVDA' if asset_type == 'stock' else 'BTC, ETH, SOL'}")
    elif data in {"stock:view", "crypto:view"}:
        asset_type = data.split(":")[0]
        rows = get_watchlist(user_id, asset_type)
        send_message(chat_id, f"Your {asset_type} watchlist: {', '.join(row['symbol'] for row in rows) if rows else 'none yet'}")
    elif data in {"stock:analyze", "crypto:analyze"}:
        asset_type = data.split(":")[0]
        text, _ = generate_scan_for_user(user_id, asset_type)
        send_message(chat_id, text)
    elif data.startswith("news:"):
        category = data.split(":", 1)[1]
        send_message(chat_id, format_news_message(f"{category.replace('_', ' ').title()} Headlines", get_news_by_category(category), 8))
    elif data.startswith("report:"):
        report_type = data.split(":", 1)[1]
        send_message(chat_id, generate_report_for_user(user_id, report_type))
    elif data.startswith("alert:toggle:"):
        alert_type = data.split(":", 2)[2]
        current = {row["alert_type"]: row["enabled"] for row in get_alert_preferences(user_id)}
        new_enabled = 0 if current.get(alert_type, 0) else 1
        set_alert_preference(user_id, alert_type, new_enabled)
        send_message(chat_id, f"{alert_type}: {'enabled' if new_enabled else 'disabled'}")
    elif data.startswith("setting:risk_profile:"):
        value = data.split(":", 2)[2]
        update_user_setting(user_id, "risk_profile", value)
        send_message(chat_id, f"Risk profile updated to {value}.")
    elif data.startswith("setting_prompt:"):
        key = data.split(":", 1)[1]
        USER_STATES[user_id] = {"action": "setting", "key": key}
        send_message(chat_id, f"Send the new value for {key}.")


def poll_updates() -> None:
    init_db()
    offset = None
    print("Telegram bot polling started. Press Ctrl+C to stop.")
    while True:
        payload: dict[str, Any] = {"timeout": 60}
        if offset is not None:
            payload["offset"] = offset
        try:
            data = telegram_api("getUpdates", payload)
            for update in data.get("result", []):
                offset = update["update_id"] + 1
                try:
                    if "message" in update:
                        handle_message(update["message"])
                    elif "callback_query" in update:
                        handle_callback(update["callback_query"])
                except requests.exceptions.ReadTimeout:
                    print("Telegram request timed out while handling an update; continuing polling.")
                    continue
                except requests.exceptions.ConnectionError as exc:
                    print(f"Telegram connection error while handling an update: {exc}. Retrying in 5 seconds.")
                    time.sleep(5)
                    continue
                except requests.exceptions.RequestException as exc:
                    print(f"Telegram network error while handling an update: {exc}. Retrying in 5 seconds.")
                    time.sleep(5)
                    continue
        except requests.exceptions.ReadTimeout:
            # Long-poll read timeouts are temporary; immediately continue polling.
            continue
        except requests.exceptions.ConnectionError as exc:
            print(f"Telegram connection error during polling: {exc}. Retrying in 5 seconds.")
            time.sleep(5)
            continue
        except requests.exceptions.RequestException as exc:
            print(f"Telegram network error during polling: {exc}. Retrying in 5 seconds.")
            time.sleep(5)
            continue


if __name__ == "__main__":
    load_env_file()
    poll_updates()
