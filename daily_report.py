"""Scheduled daily Telegram reporting for Stock & Crypto Signal Analyst Dashboard.

Run manually:
    TELEGRAM_BOT_TOKEN=*** python daily_report.py

Responsibilities:
- Load all Telegram users from SQLite.
- Build each user's report from their own stock/crypto watchlists.
- Send one Telegram report per user.
- Save each report to the reports table.

Streamlit remains the dashboard. telegram_bot.py remains the command bot. This file
is only for automated scheduled reports/cron workers.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from typing import Any

import pandas as pd
import requests

from database import get_all_users, get_watchlist, init_db, save_report, save_signal
from streamlit_app import (
    crypto_daily_report,
    enrich_news_items,
    fetch_crypto_news,
    fetch_yahoo_market_rss,
    format_news_message,
    format_scan_message,
    scan_crypto_watchlist,
    scan_watchlist,
)

DISCLAIMER = "This is for research and educational purposes only. It is not financial advice."
DEFAULT_STOCKS = ["AAPL", "TSLA", "NVDA"]
DEFAULT_CRYPTOS = ["BTC-USD", "ETH-USD", "SOL-USD"]
TELEGRAM_MAX_MESSAGE = 3900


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


def get_telegram_token() -> str:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set.")
    return token


def send_telegram_message(telegram_user_id: str, message: str) -> None:
    token = get_telegram_token()
    chunks = split_message(message)
    for chunk in chunks:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": telegram_user_id, "text": chunk},
            timeout=60,
        )
        response.raise_for_status()
        time.sleep(0.2)


def split_message(message: str, limit: int = TELEGRAM_MAX_MESSAGE) -> list[str]:
    if len(message) <= limit:
        return [message]
    chunks: list[str] = []
    remaining = message
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        cut = remaining.rfind("\n", 0, limit)
        if cut < 1000:
            cut = limit
        chunks.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    return chunks


def user_symbols(telegram_user_id: str, asset_type: str, defaults: list[str]) -> list[str]:
    rows = get_watchlist(telegram_user_id, asset_type)
    symbols = [row["symbol"] for row in rows]
    return symbols or defaults


def risk_summary(scan_frames: list[pd.DataFrame], limit: int = 6) -> str:
    rows: list[dict[str, Any]] = []
    for scan in scan_frames:
        if scan is None or scan.empty:
            continue
        for _, row in scan.iterrows():
            rows.append(
                {
                    "ticker": row.get("Ticker", "n/a"),
                    "signal": row.get("Signal", "n/a"),
                    "risk_level": row.get("Risk Level", "n/a"),
                    "confidence": row.get("Confidence %", None),
                    "reason": row.get("Risk Factors") or row.get("Justification") or "No risk reason available.",
                }
            )
    if not rows:
        return "Top risks:\n- No risk data available."

    rank = {"High": 3, "Medium": 2, "Low": 1, "n/a": 0, None: 0}
    rows.sort(key=lambda item: rank.get(str(item["risk_level"]), 0), reverse=True)
    lines = ["Top risks:"]
    for item in rows[:limit]:
        confidence = item["confidence"]
        confidence_text = f" | confidence {confidence:.0f}%" if isinstance(confidence, (int, float)) else ""
        lines.append(f"- {item['ticker']}: {item['risk_level']} risk | {item['signal']}{confidence_text} — {item['reason']}")
    return "\n".join(lines)


def save_scan_signals(telegram_user_id: str, asset_type: str, scan: pd.DataFrame) -> None:
    if scan.empty:
        return
    for _, row in scan.iterrows():
        confidence = row.get("Confidence %")
        if pd.isna(confidence):
            confidence = None
        save_signal(
            telegram_user_id,
            asset_type,
            str(row.get("Ticker", "")),
            str(row.get("Signal", "n/a")),
            float(confidence) if confidence is not None else None,
            str(row.get("Risk Level", "n/a")),
            str(row.get("Justification") or row.get("Risk Factors") or ""),
        )


def build_user_report(user: dict[str, Any]) -> str:
    telegram_user_id = str(user["telegram_user_id"])
    first_name = user.get("first_name") or "there"
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    stock_symbols = user_symbols(telegram_user_id, "stock", DEFAULT_STOCKS)
    crypto_symbols = user_symbols(telegram_user_id, "crypto", DEFAULT_CRYPTOS)

    stock_scan = scan_watchlist(stock_symbols, "3mo", "1d", 9, 21, 14, 20, 50, 20)
    crypto_news = fetch_crypto_news()
    crypto_scan = scan_crypto_watchlist(crypto_symbols, "3mo", "1d", 9, 21, 14, 20, 50, 20, crypto_news)
    market_news = enrich_news_items(fetch_yahoo_market_rss())

    save_scan_signals(telegram_user_id, "stock", stock_scan)
    save_scan_signals(telegram_user_id, "crypto", crypto_scan)

    sections = [
        f"Daily Market Report for {first_name}",
        f"Generated: {generated_at}",
        "",
        format_scan_message(stock_scan, "Stock signals"),
        "",
        format_scan_message(crypto_scan, "Crypto signals"),
        "",
        risk_summary([stock_scan, crypto_scan]),
        "",
        format_news_message("Latest market news", market_news, 5),
        "",
        format_news_message("Latest crypto news", crypto_news, 5),
        "",
        crypto_daily_report(crypto_scan, crypto_news),
        "",
        DISCLAIMER,
    ]
    return "\n".join(section for section in sections if section is not None)


def run_daily_reports() -> None:
    init_db()
    users = get_all_users()
    if not users:
        print("No Telegram users found. Nothing to send.")
        return

    sent = 0
    failed = 0
    for user in users:
        telegram_user_id = str(user.get("telegram_user_id", ""))
        if not telegram_user_id:
            continue
        try:
            print(f"Generating daily report for Telegram user {telegram_user_id}...")
            report = build_user_report(user)
            save_report(telegram_user_id, "daily_market_report", report)
            send_telegram_message(telegram_user_id, report)
            sent += 1
            print(f"Sent daily report to Telegram user {telegram_user_id}.")
        except requests.exceptions.ReadTimeout:
            failed += 1
            print(f"Telegram timeout while sending report to user {telegram_user_id}; continuing with next user.")
        except requests.exceptions.RequestException as exc:
            failed += 1
            print(f"Telegram/network error for user {telegram_user_id}: {exc}; continuing with next user.")
        except Exception as exc:
            failed += 1
            print(f"Failed daily report for user {telegram_user_id}: {exc}; continuing with next user.")

    print(f"Daily reports complete. Sent: {sent}. Failed: {failed}.")


if __name__ == "__main__":
    load_env_file()
    run_daily_reports()
