"""SQLite persistence helpers for the Stock & Crypto Signal Analyst Dashboard.

The Telegram bot uses telegram_user_id as the user boundary. Never mix watchlists,
alerts, reports, or signals across users.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).with_name("stock_signal_app.db")

VALID_USER_SETTINGS = {
    "timezone",
    "currency",
    "risk_profile",
    "report_time",
    "notification_frequency",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_user_id TEXT UNIQUE NOT NULL,
                username TEXT,
                first_name TEXT,
                created_at TEXT,
                last_seen_at TEXT,
                timezone TEXT DEFAULT 'Europe/Helsinki',
                currency TEXT DEFAULT 'USD',
                risk_profile TEXT DEFAULT 'Balanced',
                report_time TEXT DEFAULT '09:00',
                notification_frequency TEXT DEFAULT 'daily'
            );

            CREATE TABLE IF NOT EXISTS watchlists (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_user_id TEXT NOT NULL,
                asset_type TEXT NOT NULL,
                symbol TEXT NOT NULL,
                created_at TEXT,
                UNIQUE(telegram_user_id, asset_type, symbol)
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_user_id TEXT NOT NULL,
                alert_type TEXT NOT NULL,
                enabled INTEGER DEFAULT 1,
                created_at TEXT,
                UNIQUE(telegram_user_id, alert_type)
            );

            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_user_id TEXT,
                asset_type TEXT,
                symbol TEXT,
                signal TEXT,
                confidence REAL,
                risk_level TEXT,
                reason TEXT,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS news_preferences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_user_id TEXT NOT NULL,
                category TEXT NOT NULL,
                enabled INTEGER DEFAULT 1,
                UNIQUE(telegram_user_id, category)
            );

            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_user_id TEXT,
                report_type TEXT,
                content TEXT,
                created_at TEXT
            );
            """
        )


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def register_user(telegram_user_id: str, username: str | None = None, first_name: str | None = None) -> dict[str, Any]:
    init_db()
    now = utc_now()
    user_id = str(telegram_user_id)
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO users (telegram_user_id, username, first_name, created_at, last_seen_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(telegram_user_id) DO UPDATE SET
                username = COALESCE(excluded.username, users.username),
                first_name = COALESCE(excluded.first_name, users.first_name),
                last_seen_at = excluded.last_seen_at
            """,
            (user_id, username, first_name, now, now),
        )
        row = conn.execute("SELECT * FROM users WHERE telegram_user_id = ?", (user_id,)).fetchone()
    return row_to_dict(row) or {}


def add_to_watchlist(telegram_user_id: str, asset_type: str, symbol: str) -> None:
    init_db()
    register_user(str(telegram_user_id))
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO watchlists (telegram_user_id, asset_type, symbol, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (str(telegram_user_id), asset_type.lower(), symbol.upper(), utc_now()),
        )


def remove_from_watchlist(telegram_user_id: str, asset_type: str, symbol: str) -> None:
    init_db()
    with get_connection() as conn:
        conn.execute(
            "DELETE FROM watchlists WHERE telegram_user_id = ? AND asset_type = ? AND symbol = ?",
            (str(telegram_user_id), asset_type.lower(), symbol.upper()),
        )


def get_watchlist(telegram_user_id: str, asset_type: str | None = None) -> list[dict[str, Any]]:
    init_db()
    user_id = str(telegram_user_id)
    with get_connection() as conn:
        if asset_type:
            rows = conn.execute(
                "SELECT * FROM watchlists WHERE telegram_user_id = ? AND asset_type = ? ORDER BY symbol",
                (user_id, asset_type.lower()),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM watchlists WHERE telegram_user_id = ? ORDER BY asset_type, symbol",
                (user_id,),
            ).fetchall()
    return [dict(row) for row in rows]


def set_alert_preference(telegram_user_id: str, alert_type: str, enabled: int | bool) -> None:
    init_db()
    register_user(str(telegram_user_id))
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO alerts (telegram_user_id, alert_type, enabled, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(telegram_user_id, alert_type) DO UPDATE SET enabled = excluded.enabled
            """,
            (str(telegram_user_id), alert_type, int(bool(enabled)), utc_now()),
        )


def get_alert_preferences(telegram_user_id: str) -> list[dict[str, Any]]:
    init_db()
    rows: list[sqlite3.Row]
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM alerts WHERE telegram_user_id = ? ORDER BY alert_type",
            (str(telegram_user_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def update_user_setting(telegram_user_id: str, key: str, value: str) -> None:
    init_db()
    if key not in VALID_USER_SETTINGS:
        raise ValueError(f"Unsupported user setting: {key}")
    register_user(str(telegram_user_id))
    with get_connection() as conn:
        conn.execute(
            f"UPDATE users SET {key} = ?, last_seen_at = ? WHERE telegram_user_id = ?",
            (value, utc_now(), str(telegram_user_id)),
        )


def get_user_settings(telegram_user_id: str) -> dict[str, Any]:
    init_db()
    register_user(str(telegram_user_id))
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT telegram_user_id, username, first_name, timezone, currency, risk_profile,
                   report_time, notification_frequency, created_at, last_seen_at
            FROM users WHERE telegram_user_id = ?
            """,
            (str(telegram_user_id),),
        ).fetchone()
    return row_to_dict(row) or {}


def get_all_users() -> list[dict[str, Any]]:
    """Return all registered Telegram users for scheduled reporting."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT telegram_user_id, username, first_name, timezone, currency, risk_profile,
                   report_time, notification_frequency, created_at, last_seen_at
            FROM users
            ORDER BY telegram_user_id
            """
        ).fetchall()
    return [dict(row) for row in rows]


def save_signal(
    telegram_user_id: str | None,
    asset_type: str,
    symbol: str,
    signal: str,
    confidence: float | None,
    risk_level: str | None,
    reason: str | None,
) -> None:
    init_db()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO signals (telegram_user_id, asset_type, symbol, signal, confidence, risk_level, reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (str(telegram_user_id) if telegram_user_id is not None else None, asset_type.lower(), symbol.upper(), signal, confidence, risk_level, reason, utc_now()),
        )


def save_report(telegram_user_id: str | None, report_type: str, content: str) -> None:
    init_db()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO reports (telegram_user_id, report_type, content, created_at) VALUES (?, ?, ?, ?)",
            (str(telegram_user_id) if telegram_user_id is not None else None, report_type, content, utc_now()),
        )
