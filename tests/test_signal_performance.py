from datetime import datetime, timezone
from decimal import Decimal
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import database
import paper_trading as pt
import signal_performance as sp


def price_frame(items):
    dates = pd.to_datetime([d for d, _ in items], utc=True)
    return pd.DataFrame({"Close": [p for _, p in items]}, index=dates)


class SignalPerformanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.tmp.name) / "signals.db"

    def tearDown(self):
        database.DB_PATH = self.original_db_path
        self.tmp.cleanup()

    def test_signal_snapshot_creation(self):
        sid = sp.create_signal_snapshot(
            "u1", "AAPL", "stock", "BUY", 100, 78,
            {"rsi": 58, "macd": 1.2, "sma_short": 99, "sma_long": 95},
            created_at="2026-01-01T00:00:00+00:00",
        )
        row = sp.get_signal_snapshot(sid)
        self.assertEqual(row["signal_type"], "BUY")
        self.assertEqual(row["signal_confidence"], 78)
        self.assertEqual(row["rsi"], 58)

    def test_linking_signal_to_paper_transaction(self):
        pt.create_paper_account("u1", 1000)
        sid = sp.create_signal_snapshot("u1", "AAPL", "stock", "BUY", 100, 70)
        trade = pt.execute_paper_buy("u1", "AAPL", "stock", 1, 100, sid, "SIGNAL")
        sp.link_signal_to_transaction(sid, trade["id"])
        tx = pt.get_transaction_history("u1")[0]
        self.assertEqual(tx["signal_id"], sid)
        self.assertEqual(tx["trade_source"], "SIGNAL")
        self.assertEqual(sp.get_signal_snapshot(sid)["linked_transaction_id"], trade["id"])

    def test_manual_trade_without_signal(self):
        pt.create_paper_account("u1", 1000)
        trade = pt.execute_paper_buy("u1", "AAPL", "stock", 1, 100)
        tx = pt.get_transaction_history("u1")[0]
        self.assertIsNone(tx["signal_id"])
        self.assertEqual(tx["trade_source"], "MANUAL")
        self.assertEqual(trade["trade_source"], "MANUAL")

    def test_buy_direction_evaluation(self):
        sid = sp.create_signal_snapshot("u1", "AAPL", "stock", "BUY", 100, 75, created_at="2026-01-01T00:00:00+00:00")
        def fetch(symbol, period, interval):
            return price_frame([("2026-01-01", 100), ("2026-01-02", 102), ("2026-01-08", 110)])
        results = sp.evaluate_signal_snapshot(sid, fetch, datetime(2026, 1, 9, tzinfo=timezone.utc))
        one_day = [r for r in results if r["evaluation_horizon"] == 1][0]
        self.assertEqual(one_day["status"], "EVALUATED")
        self.assertEqual(one_day["direction_success"], 1)
        self.assertEqual(one_day["return_percentage"], 2.0)

    def test_sell_direction_evaluation(self):
        sid = sp.create_signal_snapshot("u1", "AAPL", "stock", "SELL", 100, 75, created_at="2026-01-01T00:00:00+00:00")
        def fetch(symbol, period, interval):
            return price_frame([("2026-01-02", 95)])
        results = sp.evaluate_signal_snapshot(sid, fetch, datetime(2026, 1, 3, tzinfo=timezone.utc))
        self.assertEqual([r for r in results if r["evaluation_horizon"] == 1][0]["direction_success"], 1)

    def test_pending_future_evaluations(self):
        sid = sp.create_signal_snapshot("u1", "AAPL", "stock", "BUY", 100, created_at="2026-01-01T00:00:00+00:00")
        def fetch(symbol, period, interval):
            return price_frame([("2026-01-01", 100)])
        results = sp.evaluate_signal_snapshot(sid, fetch, datetime(2026, 1, 1, 12, tzinfo=timezone.utc))
        self.assertTrue(all(r["status"] == "PENDING" for r in results))

    def test_weekend_uses_next_available_trading_day(self):
        sid = sp.create_signal_snapshot("u1", "AAPL", "stock", "BUY", 100, created_at="2026-01-02T00:00:00+00:00")
        def fetch(symbol, period, interval):
            return price_frame([("2026-01-02", 100), ("2026-01-05", 103)])
        results = sp.evaluate_signal_snapshot(sid, fetch, datetime(2026, 1, 6, tzinfo=timezone.utc))
        one_day = [r for r in results if r["evaluation_horizon"] == 1][0]
        self.assertEqual(one_day["status"], "EVALUATED")
        self.assertEqual(one_day["return_percentage"], 3.0)

    def test_crypto_evaluation(self):
        sid = sp.create_signal_snapshot("u1", "BTC-USD", "crypto", "BUY", 50000, 80, created_at="2026-01-01T00:00:00+00:00")
        def fetch(symbol, period, interval):
            return price_frame([("2026-01-02", 51000)])
        result = sp.evaluate_signal_snapshot(sid, fetch, datetime(2026, 1, 3, tzinfo=timezone.utc))[0]
        self.assertEqual(result["return_percentage"], 2.0)

    def test_missing_price_data(self):
        sid = sp.create_signal_snapshot("u1", "AAPL", "stock", "BUY", 100, created_at="2026-01-01T00:00:00+00:00")
        def fetch(symbol, period, interval):
            return pd.DataFrame()
        result = sp.evaluate_signal_snapshot(sid, fetch, datetime(2026, 1, 3, tzinfo=timezone.utc))[0]
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_multiple_users_and_signals_same_symbol(self):
        sp.create_signal_snapshot("u1", "AAPL", "stock", "BUY", 100, created_at="2026-01-01T00:00:00+00:00")
        sp.create_signal_snapshot("u1", "AAPL", "stock", "SELL", 110, created_at="2026-01-02T00:00:00+00:00")
        sp.create_signal_snapshot("u2", "AAPL", "stock", "BUY", 100, created_at="2026-01-01T00:00:00+00:00")
        self.assertEqual(len(sp.get_signal_history("u1", symbol="AAPL")), 2)
        self.assertEqual(len(sp.get_signal_history("u2", symbol="AAPL")), 1)

    def test_confidence_grouping(self):
        for conf, price in [(55, 100), (65, 100), (75, 100)]:
            sid = sp.create_signal_snapshot("u1", f"T{conf}", "stock", "BUY", price, conf, created_at="2026-01-01T00:00:00+00:00")
            def fetch(symbol, period, interval):
                return price_frame([("2026-01-08", 101)])
            sp.evaluate_signal_snapshot(sid, fetch, datetime(2026, 1, 9, tzinfo=timezone.utc))
        buckets = sp.confidence_buckets("u1", 7)
        self.assertEqual(sum(row["Signals"] for row in buckets), 3)

    def test_prevention_of_lookahead_bias(self):
        sid = sp.create_signal_snapshot("u1", "AAPL", "stock", "BUY", 100, created_at="2026-01-01T00:00:00+00:00")
        def fetch(symbol, period, interval):
            return price_frame([("2026-01-02", 101), ("2026-01-08", 120)])
        results = sp.evaluate_signal_snapshot(sid, fetch, datetime(2026, 1, 3, tzinfo=timezone.utc))
        seven = [r for r in results if r["evaluation_horizon"] == 7][0]
        self.assertEqual(seven["status"], "PENDING")

    def test_portfolio_metrics_remain_separate(self):
        pt.create_paper_account("u1", 1000)
        sid = sp.create_signal_snapshot("u1", "AAPL", "stock", "BUY", 100, created_at="2026-01-01T00:00:00+00:00")
        pt.execute_paper_buy("u1", "AAPL", "stock", 1, 100, sid, "SIGNAL")
        portfolio = pt.calculate_portfolio_value("u1", lambda s, p, i: price_frame([("2026-01-02", 110)]))
        stats = sp.summarize_signal_performance("u1", 7)
        self.assertIn("total_value", portfolio)
        self.assertEqual(stats["signals_evaluated"], 0)


if __name__ == "__main__":
    unittest.main()
