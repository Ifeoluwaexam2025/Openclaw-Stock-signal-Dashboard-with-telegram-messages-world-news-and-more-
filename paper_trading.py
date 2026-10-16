"""Paper trading / portfolio simulator service.

This module contains the business logic and SQLite persistence for simulated
trading. It never sends real brokerage orders and never touches real money.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable

import pandas as pd

from database import get_connection, init_db

DEFAULT_STARTING_BALANCE = Decimal("100000.00")
MONEY_QUANT = Decimal("0.01")
QTY_QUANT = Decimal("0.00000001")


class PaperTradingError(ValueError):
    """Raised for user-correctable paper trading errors."""


@dataclass(frozen=True)
class PriceQuote:
    symbol: str
    price: Decimal
    source: str
    timestamp: str
    note: str = ""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def money(value: Decimal | str | int | float) -> Decimal:
    return Decimal(str(value)).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def quantity(value: Decimal | str | int | float) -> Decimal:
    return Decimal(str(value)).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)


def decimal_from(value: Any, field_name: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise PaperTradingError(f"Invalid {field_name}.") from exc
    if parsed <= 0:
        raise PaperTradingError(f"{field_name.capitalize()} must be greater than zero.")
    return parsed


def _ensure_column(conn, table: str, column: str, definition: str) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_paper_trading_db() -> None:
    init_db()
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS paper_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT UNIQUE NOT NULL,
                starting_balance TEXT NOT NULL,
                cash_balance TEXT NOT NULL,
                realized_profit_loss TEXT DEFAULT '0.00',
                created_at TEXT,
                updated_at TEXT
            );

            CREATE TABLE IF NOT EXISTS paper_positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                asset_type TEXT NOT NULL,
                quantity TEXT NOT NULL,
                average_cost TEXT NOT NULL,
                created_at TEXT,
                updated_at TEXT,
                UNIQUE(user_id, symbol, asset_type)
            );

            CREATE TABLE IF NOT EXISTS paper_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                asset_type TEXT NOT NULL,
                transaction_type TEXT NOT NULL,
                quantity TEXT NOT NULL,
                execution_price TEXT NOT NULL,
                total_value TEXT NOT NULL,
                realized_profit_loss TEXT,
                timestamp TEXT
            );

            CREATE TABLE IF NOT EXISTS paper_portfolio_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                cash_balance TEXT NOT NULL,
                invested_value TEXT NOT NULL,
                total_value TEXT NOT NULL,
                unrealized_profit_loss TEXT NOT NULL,
                realized_profit_loss TEXT NOT NULL,
                timestamp TEXT
            );
            """
        )
        _ensure_column(conn, "paper_transactions", "signal_id", "INTEGER")
        _ensure_column(conn, "paper_transactions", "trade_source", "TEXT DEFAULT 'MANUAL'")


def normalize_symbol(symbol: str, asset_type: str | None = None) -> tuple[str, str]:
    cleaned = symbol.strip().upper()
    if not cleaned:
        raise PaperTradingError("Symbol is required.")
    inferred_type = (asset_type or "").strip().lower()
    if inferred_type not in {"stock", "crypto", ""}:
        raise PaperTradingError("Asset type must be stock or crypto.")
    common_crypto = {"BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "AVAX", "LINK", "TON", "MATIC", "DOT", "LTC", "BCH"}
    if inferred_type == "crypto" and "-" not in cleaned:
        cleaned = f"{cleaned}-USD"
    if not inferred_type:
        inferred_type = "crypto" if cleaned.endswith("-USD") or cleaned in common_crypto else "stock"
        if inferred_type == "crypto" and "-" not in cleaned:
            cleaned = f"{cleaned}-USD"
    return cleaned, inferred_type


def row_to_dict(row: Any) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def create_paper_account(user_id: str, starting_balance: Decimal | str | int | float = DEFAULT_STARTING_BALANCE) -> dict[str, Any]:
    init_paper_trading_db()
    balance = money(starting_balance)
    if balance <= 0:
        raise PaperTradingError("Starting balance must be greater than zero.")
    now = utc_now()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO paper_accounts (user_id, starting_balance, cash_balance, realized_profit_loss, created_at, updated_at)
            VALUES (?, ?, ?, '0.00', ?, ?)
            """,
            (str(user_id), str(balance), str(balance), now, now),
        )
    return get_paper_account(user_id)


def get_paper_account(user_id: str, auto_create: bool = True) -> dict[str, Any]:
    init_paper_trading_db()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM paper_accounts WHERE user_id = ?", (str(user_id),)).fetchone()
    if row is None and auto_create:
        return create_paper_account(user_id)
    account = row_to_dict(row)
    if not account:
        raise PaperTradingError("Paper account not found.")
    return account


def get_positions(user_id: str) -> list[dict[str, Any]]:
    init_paper_trading_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM paper_positions WHERE user_id = ? ORDER BY asset_type, symbol",
            (str(user_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def get_transaction_history(
    user_id: str,
    symbol: str | None = None,
    transaction_type: str | None = None,
    asset_type: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    init_paper_trading_db()
    filters = ["user_id = ?"]
    params: list[Any] = [str(user_id)]
    if symbol:
        filters.append("symbol = ?")
        params.append(symbol.strip().upper())
    if transaction_type and transaction_type != "ALL":
        filters.append("transaction_type = ?")
        params.append(transaction_type.upper())
    if asset_type and asset_type != "ALL":
        filters.append("asset_type = ?")
        params.append(asset_type.lower())
    params.append(limit)
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM paper_transactions WHERE {' AND '.join(filters)} ORDER BY timestamp DESC, id DESC LIMIT ?",
            params,
        ).fetchall()
    return [dict(row) for row in rows]


def get_latest_price(symbol: str, fetch_data: Callable[[str, str, str], pd.DataFrame]) -> PriceQuote:
    data = fetch_data(symbol, "5d", "1d")
    if data is None or data.empty or "Close" not in data.columns:
        raise PaperTradingError(f"No recent market price available for {symbol}.")
    close_series = data["Close"].dropna()
    if close_series.empty:
        raise PaperTradingError(f"No valid close price available for {symbol}.")
    raw_price = close_series.iloc[-1]
    price = money(raw_price)
    if price <= 0:
        raise PaperTradingError(f"Invalid latest price for {symbol}.")
    latest_index = close_series.index[-1]
    timestamp = str(latest_index)
    return PriceQuote(symbol=symbol, price=price, source="Yahoo Finance via existing data layer", timestamp=timestamp, note="Latest available close price; may be delayed or from previous market session.")


def execute_paper_buy(
    user_id: str,
    symbol: str,
    asset_type: str,
    qty: Decimal | str | int | float,
    price: Decimal | str | int | float,
    signal_id: int | None = None,
    trade_source: str = "MANUAL",
) -> dict[str, Any]:
    init_paper_trading_db()
    symbol, asset_type = normalize_symbol(symbol, asset_type)
    buy_qty = quantity(decimal_from(qty, "quantity"))
    execution_price = money(decimal_from(price, "price"))
    total_value = money(buy_qty * execution_price)
    now = utc_now()
    with get_connection() as conn:
        account = conn.execute("SELECT * FROM paper_accounts WHERE user_id = ?", (str(user_id),)).fetchone()
        if account is None:
            create_paper_account(user_id)
            account = conn.execute("SELECT * FROM paper_accounts WHERE user_id = ?", (str(user_id),)).fetchone()
        cash = money(account["cash_balance"])
        if cash < total_value:
            raise PaperTradingError(f"Insufficient virtual cash. Required ${total_value}, available ${cash}.")
        position = conn.execute(
            "SELECT * FROM paper_positions WHERE user_id = ? AND symbol = ? AND asset_type = ?",
            (str(user_id), symbol, asset_type),
        ).fetchone()
        if position:
            old_qty = quantity(position["quantity"])
            old_avg = money(position["average_cost"])
            new_qty = quantity(old_qty + buy_qty)
            new_avg = money(((old_qty * old_avg) + (buy_qty * execution_price)) / new_qty)
            conn.execute(
                "UPDATE paper_positions SET quantity = ?, average_cost = ?, updated_at = ? WHERE id = ?",
                (str(new_qty), str(new_avg), now, position["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO paper_positions (user_id, symbol, asset_type, quantity, average_cost, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (str(user_id), symbol, asset_type, str(buy_qty), str(execution_price), now, now),
            )
        conn.execute(
            "UPDATE paper_accounts SET cash_balance = ?, updated_at = ? WHERE user_id = ?",
            (str(money(cash - total_value)), now, str(user_id)),
        )
        cursor = conn.execute(
            """
            INSERT INTO paper_transactions (user_id, symbol, asset_type, transaction_type, quantity, execution_price, total_value, realized_profit_loss, timestamp, signal_id, trade_source)
            VALUES (?, ?, ?, 'BUY', ?, ?, ?, NULL, ?, ?, ?)
            """,
            (str(user_id), symbol, asset_type, str(buy_qty), str(execution_price), str(total_value), now, signal_id, trade_source.upper()),
        )
    return {"id": int(cursor.lastrowid), "symbol": symbol, "asset_type": asset_type, "quantity": buy_qty, "price": execution_price, "total_value": total_value, "signal_id": signal_id, "trade_source": trade_source.upper()}


def execute_paper_sell(
    user_id: str,
    symbol: str,
    asset_type: str,
    qty: Decimal | str | int | float,
    price: Decimal | str | int | float,
    signal_id: int | None = None,
    trade_source: str = "MANUAL",
) -> dict[str, Any]:
    init_paper_trading_db()
    symbol, asset_type = normalize_symbol(symbol, asset_type)
    sell_qty = quantity(decimal_from(qty, "quantity"))
    execution_price = money(decimal_from(price, "price"))
    proceeds = money(sell_qty * execution_price)
    now = utc_now()
    with get_connection() as conn:
        account = conn.execute("SELECT * FROM paper_accounts WHERE user_id = ?", (str(user_id),)).fetchone()
        if account is None:
            raise PaperTradingError("Paper account not found.")
        position = conn.execute(
            "SELECT * FROM paper_positions WHERE user_id = ? AND symbol = ? AND asset_type = ?",
            (str(user_id), symbol, asset_type),
        ).fetchone()
        if position is None:
            raise PaperTradingError(f"You do not own {symbol}.")
        owned_qty = quantity(position["quantity"])
        avg_cost = money(position["average_cost"])
        if sell_qty > owned_qty:
            raise PaperTradingError(f"Cannot sell {sell_qty}; you only own {owned_qty} {symbol}.")
        realized_pl = money((execution_price - avg_cost) * sell_qty)
        remaining_qty = quantity(owned_qty - sell_qty)
        if remaining_qty <= 0:
            conn.execute("DELETE FROM paper_positions WHERE id = ?", (position["id"],))
        else:
            conn.execute(
                "UPDATE paper_positions SET quantity = ?, updated_at = ? WHERE id = ?",
                (str(remaining_qty), now, position["id"]),
            )
        cash = money(account["cash_balance"])
        realized_total = money(account["realized_profit_loss"]) + realized_pl
        conn.execute(
            "UPDATE paper_accounts SET cash_balance = ?, realized_profit_loss = ?, updated_at = ? WHERE user_id = ?",
            (str(money(cash + proceeds)), str(money(realized_total)), now, str(user_id)),
        )
        cursor = conn.execute(
            """
            INSERT INTO paper_transactions (user_id, symbol, asset_type, transaction_type, quantity, execution_price, total_value, realized_profit_loss, timestamp, signal_id, trade_source)
            VALUES (?, ?, ?, 'SELL', ?, ?, ?, ?, ?, ?, ?)
            """,
            (str(user_id), symbol, asset_type, str(sell_qty), str(execution_price), str(proceeds), str(realized_pl), now, signal_id, trade_source.upper()),
        )
    return {"id": int(cursor.lastrowid), "symbol": symbol, "asset_type": asset_type, "quantity": sell_qty, "price": execution_price, "total_value": proceeds, "realized_profit_loss": realized_pl, "signal_id": signal_id, "trade_source": trade_source.upper()}


def calculate_portfolio_value(user_id: str, fetch_data: Callable[[str, str, str], pd.DataFrame] | None = None) -> dict[str, Any]:
    account = get_paper_account(user_id)
    positions = get_positions(user_id)
    cash = money(account["cash_balance"])
    starting = money(account["starting_balance"])
    realized = money(account.get("realized_profit_loss") or "0.00")
    invested_value = Decimal("0.00")
    unrealized = Decimal("0.00")
    position_rows: list[dict[str, Any]] = []
    price_warnings: list[str] = []

    for position in positions:
        qty = quantity(position["quantity"])
        avg_cost = money(position["average_cost"])
        current_price: Decimal | None = None
        price_note = ""
        if fetch_data is not None:
            try:
                quote = get_latest_price(position["symbol"], fetch_data)
                current_price = quote.price
                price_note = f"{quote.source}; {quote.note} Timestamp: {quote.timestamp}"
            except PaperTradingError as exc:
                price_warnings.append(str(exc))
        if current_price is None:
            current_price = avg_cost
            price_note = "Market price unavailable; using average cost for display only."
        market_value = money(qty * current_price)
        cost_value = money(qty * avg_cost)
        row_unrealized = money(market_value - cost_value)
        row_return = Decimal("0.00") if cost_value == 0 else ((market_value - cost_value) / cost_value * Decimal("100"))
        invested_value += market_value
        unrealized += row_unrealized
        position_rows.append(
            {
                "Symbol": position["symbol"],
                "Asset Type": position["asset_type"],
                "Quantity": float(qty),
                "Average Cost": float(avg_cost),
                "Current Price": float(current_price),
                "Market Value": float(market_value),
                "Unrealized P/L": float(row_unrealized),
                "Return %": float(row_return.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                "Price Note": price_note,
            }
        )
    invested_value = money(invested_value)
    unrealized = money(unrealized)
    total_value = money(cash + invested_value)
    total_return = money(total_value - starting)
    total_return_pct = Decimal("0.00") if starting == 0 else (total_return / starting * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {
        "account": account,
        "cash": cash,
        "starting_balance": starting,
        "invested_value": invested_value,
        "total_value": total_value,
        "unrealized_profit_loss": unrealized,
        "realized_profit_loss": realized,
        "total_return": total_return,
        "total_return_pct": total_return_pct,
        "positions": position_rows,
        "price_warnings": price_warnings,
    }


def record_portfolio_snapshot(user_id: str, portfolio: dict[str, Any]) -> None:
    init_paper_trading_db()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO paper_portfolio_snapshots (user_id, cash_balance, invested_value, total_value, unrealized_profit_loss, realized_profit_loss, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(user_id),
                str(portfolio["cash"]),
                str(portfolio["invested_value"]),
                str(portfolio["total_value"]),
                str(portfolio["unrealized_profit_loss"]),
                str(portfolio["realized_profit_loss"]),
                utc_now(),
            ),
        )


def get_portfolio_snapshots(user_id: str, limit: int = 365) -> list[dict[str, Any]]:
    init_paper_trading_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM paper_portfolio_snapshots WHERE user_id = ? ORDER BY timestamp ASC LIMIT ?",
            (str(user_id), limit),
        ).fetchall()
    return [dict(row) for row in rows]


def reset_paper_account(user_id: str, starting_balance: Decimal | str | int | float = DEFAULT_STARTING_BALANCE) -> None:
    init_paper_trading_db()
    balance = money(starting_balance)
    if balance <= 0:
        raise PaperTradingError("Starting balance must be greater than zero.")
    now = utc_now()
    with get_connection() as conn:
        conn.execute("DELETE FROM paper_positions WHERE user_id = ?", (str(user_id),))
        conn.execute("DELETE FROM paper_transactions WHERE user_id = ?", (str(user_id),))
        conn.execute("DELETE FROM paper_portfolio_snapshots WHERE user_id = ?", (str(user_id),))
        conn.execute(
            """
            INSERT INTO paper_accounts (user_id, starting_balance, cash_balance, realized_profit_loss, created_at, updated_at)
            VALUES (?, ?, ?, '0.00', ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                starting_balance = excluded.starting_balance,
                cash_balance = excluded.cash_balance,
                realized_profit_loss = '0.00',
                updated_at = excluded.updated_at
            """,
            (str(user_id), str(balance), str(balance), now, now),
        )
