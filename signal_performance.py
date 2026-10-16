"""Signal snapshot and performance evaluation service.

This module tracks application-generated BUY/SELL/HOLD signals separately from
paper portfolio results. It stores what was known at signal/trade time and later
evaluates subsequent price movement without recalculating historical signals.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable

import pandas as pd

from database import get_connection, init_db

EVALUATION_HORIZONS = (1, 3, 7, 14, 30)
PCT_QUANT = Decimal("0.01")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_dt(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def decimal_or_none(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def pct(value: Decimal) -> Decimal:
    return value.quantize(PCT_QUANT, rounding=ROUND_HALF_UP)


def init_signal_performance_db() -> None:
    init_db()
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS signal_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                asset_type TEXT NOT NULL,
                signal_type TEXT NOT NULL,
                signal_confidence REAL,
                signal_price TEXT NOT NULL,
                signal_reason TEXT,
                forecast_direction TEXT,
                analyst_score INTEGER,
                rsi REAL,
                macd REAL,
                macd_signal REAL,
                macd_histogram REAL,
                sma_short REAL,
                sma_long REAL,
                bollinger_upper REAL,
                bollinger_middle REAL,
                bollinger_lower REAL,
                atr REAL,
                atr_pct REAL,
                adx REAL,
                indicator_data TEXT,
                linked_transaction_id INTEGER,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS signal_performance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                signal_id INTEGER NOT NULL,
                evaluation_horizon INTEGER NOT NULL,
                evaluation_price TEXT,
                evaluation_timestamp TEXT,
                return_percentage REAL,
                direction_success INTEGER,
                status TEXT NOT NULL DEFAULT 'PENDING',
                evaluated_at TEXT,
                UNIQUE(signal_id, evaluation_horizon)
            );

            CREATE INDEX IF NOT EXISTS idx_signal_snapshots_user_created ON signal_snapshots(user_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_signal_snapshots_symbol ON signal_snapshots(user_id, symbol);
            CREATE INDEX IF NOT EXISTS idx_signal_performance_signal ON signal_performance(signal_id);
            """
        )


def create_signal_snapshot(
    user_id: str,
    symbol: str,
    asset_type: str,
    signal_type: str,
    signal_price: Decimal | str | int | float,
    signal_confidence: int | float | None = None,
    technicals: dict[str, Any] | None = None,
    linked_transaction_id: int | None = None,
    created_at: str | None = None,
) -> int:
    init_signal_performance_db()
    signal = signal_type.upper()
    if signal not in {"BUY", "SELL", "HOLD"}:
        raise ValueError("signal_type must be BUY, SELL, or HOLD")
    price = decimal_or_none(signal_price)
    if price is None or price <= 0:
        raise ValueError("signal_price must be a valid positive price")
    technicals = technicals or {}
    now = created_at or utc_now()
    indicator_json = json.dumps(technicals, default=str, sort_keys=True)
    fields = {
        "signal_reason": technicals.get("signal_reason"),
        "forecast_direction": technicals.get("forecast_direction"),
        "analyst_score": technicals.get("analyst_score"),
        "rsi": technicals.get("rsi"),
        "macd": technicals.get("macd"),
        "macd_signal": technicals.get("macd_signal"),
        "macd_histogram": technicals.get("macd_histogram"),
        "sma_short": technicals.get("sma_short"),
        "sma_long": technicals.get("sma_long"),
        "bollinger_upper": technicals.get("bollinger_upper"),
        "bollinger_middle": technicals.get("bollinger_middle"),
        "bollinger_lower": technicals.get("bollinger_lower"),
        "atr": technicals.get("atr"),
        "atr_pct": technicals.get("atr_pct"),
        "adx": technicals.get("adx"),
    }
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO signal_snapshots (
                user_id, symbol, asset_type, signal_type, signal_confidence, signal_price,
                signal_reason, forecast_direction, analyst_score, rsi, macd, macd_signal,
                macd_histogram, sma_short, sma_long, bollinger_upper, bollinger_middle,
                bollinger_lower, atr, atr_pct, adx, indicator_data, linked_transaction_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(user_id), symbol.upper(), asset_type.lower(), signal, signal_confidence, str(price),
                fields["signal_reason"], fields["forecast_direction"], fields["analyst_score"],
                fields["rsi"], fields["macd"], fields["macd_signal"], fields["macd_histogram"],
                fields["sma_short"], fields["sma_long"], fields["bollinger_upper"], fields["bollinger_middle"],
                fields["bollinger_lower"], fields["atr"], fields["atr_pct"], fields["adx"], indicator_json,
                linked_transaction_id, now,
            ),
        )
        signal_id = int(cursor.lastrowid)
        conn.executemany(
            "INSERT OR IGNORE INTO signal_performance (signal_id, evaluation_horizon, status) VALUES (?, ?, 'PENDING')",
            [(signal_id, horizon) for horizon in EVALUATION_HORIZONS],
        )
    return signal_id


def link_signal_to_transaction(signal_id: int, transaction_id: int) -> None:
    init_signal_performance_db()
    with get_connection() as conn:
        conn.execute("UPDATE signal_snapshots SET linked_transaction_id = ? WHERE id = ?", (transaction_id, signal_id))
        conn.execute("UPDATE paper_transactions SET signal_id = ?, trade_source = 'SIGNAL' WHERE id = ?", (signal_id, transaction_id))


def get_signal_snapshot(signal_id: int) -> dict[str, Any] | None:
    init_signal_performance_db()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM signal_snapshots WHERE id = ?", (signal_id,)).fetchone()
    return dict(row) if row else None


def _prepare_price_data(data: pd.DataFrame, as_of: datetime) -> pd.DataFrame:
    if data is None or data.empty or "Close" not in data.columns:
        return pd.DataFrame()
    prepared = data.copy()
    prepared = prepared.dropna(subset=["Close"])
    if prepared.empty:
        return prepared
    idx = pd.to_datetime(prepared.index, utc=True, errors="coerce")
    prepared = prepared.loc[~idx.isna()].copy()
    prepared.index = idx[~idx.isna()]
    return prepared[prepared.index <= pd.Timestamp(as_of)]


def evaluate_signal_snapshot(
    signal_id: int,
    fetch_data: Callable[[str, str, str], pd.DataFrame],
    as_of: datetime | None = None,
) -> list[dict[str, Any]]:
    init_signal_performance_db()
    signal = get_signal_snapshot(signal_id)
    if not signal:
        return []
    now = as_of.astimezone(timezone.utc) if as_of else datetime.now(timezone.utc)
    created = parse_dt(signal["created_at"])
    data = _prepare_price_data(fetch_data(signal["symbol"], "3mo", "1d"), now)
    results: list[dict[str, Any]] = []
    signal_price = decimal_or_none(signal["signal_price"])
    if signal_price is None or signal_price <= 0:
        return []

    with get_connection() as conn:
        for horizon in EVALUATION_HORIZONS:
            target = created + timedelta(days=horizon)
            if now < target:
                status = "PENDING"
                conn.execute(
                    "UPDATE signal_performance SET status = ?, evaluated_at = ? WHERE signal_id = ? AND evaluation_horizon = ?",
                    (status, utc_now(), signal_id, horizon),
                )
                results.append({"signal_id": signal_id, "evaluation_horizon": horizon, "status": status})
                continue
            if data.empty:
                status = "UNAVAILABLE"
                conn.execute(
                    "UPDATE signal_performance SET status = ?, evaluated_at = ? WHERE signal_id = ? AND evaluation_horizon = ?",
                    (status, utc_now(), signal_id, horizon),
                )
                results.append({"signal_id": signal_id, "evaluation_horizon": horizon, "status": status})
                continue
            future_rows = data[data.index >= pd.Timestamp(target)]
            if future_rows.empty:
                status = "PENDING"
                conn.execute(
                    "UPDATE signal_performance SET status = ?, evaluated_at = ? WHERE signal_id = ? AND evaluation_horizon = ?",
                    (status, utc_now(), signal_id, horizon),
                )
                results.append({"signal_id": signal_id, "evaluation_horizon": horizon, "status": status})
                continue
            evaluation_timestamp = future_rows.index[0]
            eval_price = decimal_or_none(future_rows.iloc[0]["Close"])
            if eval_price is None or eval_price <= 0:
                status = "UNAVAILABLE"
                conn.execute(
                    "UPDATE signal_performance SET status = ?, evaluated_at = ? WHERE signal_id = ? AND evaluation_horizon = ?",
                    (status, utc_now(), signal_id, horizon),
                )
                results.append({"signal_id": signal_id, "evaluation_horizon": horizon, "status": status})
                continue
            return_pct = pct(((eval_price - signal_price) / signal_price) * Decimal("100"))
            success: int | None
            if signal["signal_type"] == "BUY":
                success = 1 if return_pct > 0 else 0
            elif signal["signal_type"] == "SELL":
                success = 1 if return_pct < 0 else 0
            else:
                success = None
            status = "EVALUATED"
            conn.execute(
                """
                INSERT INTO signal_performance (
                    signal_id, evaluation_horizon, evaluation_price, evaluation_timestamp,
                    return_percentage, direction_success, status, evaluated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(signal_id, evaluation_horizon) DO UPDATE SET
                    evaluation_price = excluded.evaluation_price,
                    evaluation_timestamp = excluded.evaluation_timestamp,
                    return_percentage = excluded.return_percentage,
                    direction_success = excluded.direction_success,
                    status = excluded.status,
                    evaluated_at = excluded.evaluated_at
                """,
                (signal_id, horizon, str(eval_price), str(evaluation_timestamp), float(return_pct), success, status, utc_now()),
            )
            result = {
                "signal_id": signal_id,
                "evaluation_horizon": horizon,
                "evaluation_price": str(eval_price),
                "return_percentage": float(return_pct),
                "direction_success": success,
                "status": status,
            }
            results.append(result)
    return results


def update_pending_signal_performance(user_id: str, fetch_data: Callable[[str, str, str], pd.DataFrame], limit: int = 50) -> None:
    init_signal_performance_db()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT s.id FROM signal_snapshots s
            JOIN signal_performance p ON p.signal_id = s.id
            WHERE s.user_id = ? AND p.status IN ('PENDING', 'UNAVAILABLE')
            ORDER BY s.created_at ASC
            LIMIT ?
            """,
            (str(user_id), limit),
        ).fetchall()
    for row in rows:
        try:
            evaluate_signal_snapshot(int(row["id"]), fetch_data)
        except Exception:
            continue


def get_signal_history(
    user_id: str,
    symbol: str | None = None,
    asset_type: str | None = None,
    signal_type: str | None = None,
    linked: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    init_signal_performance_db()
    filters = ["s.user_id = ?"]
    params: list[Any] = [str(user_id)]
    if symbol:
        filters.append("s.symbol = ?")
        params.append(symbol.strip().upper())
    if asset_type and asset_type != "ALL":
        filters.append("s.asset_type = ?")
        params.append(asset_type.lower())
    if signal_type and signal_type != "ALL":
        filters.append("s.signal_type = ?")
        params.append(signal_type.upper())
    if linked == "LINKED":
        filters.append("s.linked_transaction_id IS NOT NULL")
    elif linked == "UNLINKED":
        filters.append("s.linked_transaction_id IS NULL")
    params.append(limit)
    query = f"""
        SELECT s.*,
            MAX(CASE WHEN p.evaluation_horizon = 1 THEN p.return_percentage END) AS return_1d,
            MAX(CASE WHEN p.evaluation_horizon = 7 THEN p.return_percentage END) AS return_7d,
            MAX(CASE WHEN p.evaluation_horizon = 30 THEN p.return_percentage END) AS return_30d,
            MAX(CASE WHEN p.evaluation_horizon = 7 THEN p.direction_success END) AS direction_success_7d,
            MAX(CASE WHEN p.evaluation_horizon = 7 THEN p.status END) AS status_7d
        FROM signal_snapshots s
        LEFT JOIN signal_performance p ON p.signal_id = s.id
        WHERE {' AND '.join(filters)}
        GROUP BY s.id
        ORDER BY s.created_at DESC, s.id DESC
        LIMIT ?
    """
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def summarize_signal_performance(user_id: str, horizon: int = 7, symbol: str | None = None, asset_type: str | None = None) -> dict[str, Any]:
    init_signal_performance_db()
    filters = ["s.user_id = ?", "p.evaluation_horizon = ?", "p.status = 'EVALUATED'"]
    params: list[Any] = [str(user_id), horizon]
    if symbol:
        filters.append("s.symbol = ?")
        params.append(symbol.strip().upper())
    if asset_type and asset_type != "ALL":
        filters.append("s.asset_type = ?")
        params.append(asset_type.lower())
    where_clause = " AND ".join(filters)
    with get_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT s.signal_type, s.symbol, s.asset_type, s.signal_confidence,
                   p.return_percentage, p.direction_success, s.created_at
            FROM signal_snapshots s
            JOIN signal_performance p ON p.signal_id = s.id
            WHERE {where_clause}
            """,
            params,
        ).fetchall()
    records = [dict(row) for row in rows]
    directional = [r for r in records if r["direction_success"] is not None]
    avg_return = sum((Decimal(str(r["return_percentage"])) for r in records), Decimal("0")) / Decimal(len(records)) if records else Decimal("0")
    success_rate = None
    if directional:
        success_rate = float((sum(int(r["direction_success"]) for r in directional) / len(directional)) * 100)
    by_type: list[dict[str, Any]] = []
    for signal_type in ("BUY", "SELL", "HOLD"):
        subset = [r for r in records if r["signal_type"] == signal_type]
        subset_dir = [r for r in subset if r["direction_success"] is not None]
        subset_avg = sum((Decimal(str(r["return_percentage"])) for r in subset), Decimal("0")) / Decimal(len(subset)) if subset else Decimal("0")
        by_type.append(
            {
                "Signal": signal_type,
                "Count": len(subset),
                f"Avg {horizon}D Return %": float(pct(subset_avg)),
                "Direction Success %": None if not subset_dir else round((sum(int(r["direction_success"]) for r in subset_dir) / len(subset_dir)) * 100, 1),
            }
        )
    best = max(records, key=lambda r: r["return_percentage"], default=None)
    worst = min(records, key=lambda r: r["return_percentage"], default=None)
    return {
        "horizon": horizon,
        "signals_evaluated": len(records),
        "buy_signals": sum(1 for r in records if r["signal_type"] == "BUY"),
        "sell_signals": sum(1 for r in records if r["signal_type"] == "SELL"),
        "hold_signals": sum(1 for r in records if r["signal_type"] == "HOLD"),
        "average_return_pct": float(pct(avg_return)),
        "direction_success_rate": None if success_rate is None else round(success_rate, 1),
        "best_signal": best,
        "worst_signal": worst,
        "by_type": by_type,
        "records": records,
    }


def confidence_buckets(user_id: str, horizon: int = 7) -> list[dict[str, Any]]:
    summary = summarize_signal_performance(user_id, horizon)
    buckets = [(50, 59), (60, 69), (70, 79), (80, 89), (90, 100)]
    rows = []
    for low, high in buckets:
        subset = [
            r for r in summary["records"]
            if r.get("signal_confidence") is not None and low <= float(r["signal_confidence"]) <= high and r.get("direction_success") is not None
        ]
        rate = None if not subset else round((sum(int(r["direction_success"]) for r in subset) / len(subset)) * 100, 1)
        rows.append({"Confidence": f"{low}-{high}%" if high < 100 else "90%+", "Signals": len(subset), "Direction Success %": rate})
    return rows
