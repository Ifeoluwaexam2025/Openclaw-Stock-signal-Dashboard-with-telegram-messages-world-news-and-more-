from decimal import Decimal
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import database
import paper_trading as pt


def fake_fetch(price):
    def _fetch(symbol, period, interval):
        return pd.DataFrame({"Close": [price]}, index=pd.to_datetime(["2026-01-01"]))
    return _fetch


class PaperTradingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.tmp.name) / "paper.db"

    def tearDown(self):
        database.DB_PATH = self.original_db_path
        self.tmp.cleanup()

    def test_first_purchase_and_persistence(self):
        pt.create_paper_account("u1", 1000)
        pt.execute_paper_buy("u1", "AAPL", "stock", 2, 100)
        portfolio = pt.calculate_portfolio_value("u1", fake_fetch(110))
        self.assertEqual(portfolio["cash"], Decimal("800.00"))
        self.assertEqual(portfolio["invested_value"], Decimal("220.00"))
        self.assertEqual(portfolio["unrealized_profit_loss"], Decimal("20.00"))
        self.assertEqual(pt.get_paper_account("u1")["cash_balance"], "800.00")

    def test_multiple_purchases_weighted_average(self):
        pt.create_paper_account("u1", 10000)
        pt.execute_paper_buy("u1", "AAPL", "stock", 10, 180)
        pt.execute_paper_buy("u1", "AAPL", "stock", 10, 200)
        position = pt.get_positions("u1")[0]
        self.assertEqual(position["quantity"], "20.00000000")
        self.assertEqual(position["average_cost"], "190.00")

    def test_partial_sale_realized_pl(self):
        pt.create_paper_account("u1", 10000)
        pt.execute_paper_buy("u1", "AAPL", "stock", 10, 100)
        result = pt.execute_paper_sell("u1", "AAPL", "stock", 4, 120)
        self.assertEqual(result["realized_profit_loss"], Decimal("80.00"))
        position = pt.get_positions("u1")[0]
        self.assertEqual(position["quantity"], "6.00000000")
        account = pt.get_paper_account("u1")
        self.assertEqual(account["cash_balance"], "9480.00")
        self.assertEqual(account["realized_profit_loss"], "80.00")

    def test_complete_sale_removes_position(self):
        pt.create_paper_account("u1", 1000)
        pt.execute_paper_buy("u1", "AAPL", "stock", 1, 100)
        pt.execute_paper_sell("u1", "AAPL", "stock", 1, 90)
        self.assertEqual(pt.get_positions("u1"), [])
        self.assertEqual(len(pt.get_transaction_history("u1")), 2)

    def test_insufficient_funds(self):
        pt.create_paper_account("u1", 100)
        with self.assertRaises(pt.PaperTradingError):
            pt.execute_paper_buy("u1", "AAPL", "stock", 2, 100)

    def test_sell_too_much(self):
        pt.create_paper_account("u1", 1000)
        pt.execute_paper_buy("u1", "AAPL", "stock", 1, 100)
        with self.assertRaises(pt.PaperTradingError):
            pt.execute_paper_sell("u1", "AAPL", "stock", 2, 100)

    def test_invalid_quantity(self):
        pt.create_paper_account("u1", 1000)
        with self.assertRaises(pt.PaperTradingError):
            pt.execute_paper_buy("u1", "AAPL", "stock", 0, 100)

    def test_missing_market_price(self):
        def empty_fetch(symbol, period, interval):
            return pd.DataFrame()
        with self.assertRaises(pt.PaperTradingError):
            pt.get_latest_price("AAPL", empty_fetch)

    def test_nan_market_price_is_rejected(self):
        def nan_fetch(symbol, period, interval):
            return pd.DataFrame({"Close": [float("nan")]})
        with self.assertRaises(pt.PaperTradingError):
            pt.get_latest_price("AAPL", nan_fetch)

    def test_crypto_symbol_normalization(self):
        symbol, asset_type = pt.normalize_symbol("btc", "crypto")
        self.assertEqual(symbol, "BTC-USD")
        self.assertEqual(asset_type, "crypto")

    def test_trade_quote_returns_crypto_price(self):
        quote = pt.get_latest_price("BTC-USD", fake_fetch(50000))
        self.assertEqual(quote.symbol, "BTC-USD")
        self.assertEqual(quote.price, Decimal("50000.00"))

    def test_multiple_users_separate_portfolios(self):
        pt.create_paper_account("u1", 1000)
        pt.create_paper_account("u2", 1000)
        pt.execute_paper_buy("u1", "AAPL", "stock", 1, 100)
        self.assertTrue(pt.get_positions("u1"))
        self.assertEqual(pt.get_positions("u2"), [])
        self.assertEqual(pt.calculate_portfolio_value("u2", fake_fetch(100))["cash"], Decimal("1000.00"))

    def test_reset_account(self):
        pt.create_paper_account("u1", 1000)
        pt.execute_paper_buy("u1", "AAPL", "stock", 1, 100)
        pt.record_portfolio_snapshot("u1", pt.calculate_portfolio_value("u1", fake_fetch(100)))
        pt.reset_paper_account("u1", 5000)
        self.assertEqual(pt.get_positions("u1"), [])
        self.assertEqual(pt.get_transaction_history("u1"), [])
        self.assertEqual(pt.get_portfolio_snapshots("u1"), [])
        account = pt.get_paper_account("u1")
        self.assertEqual(account["cash_balance"], "5000.00")


if __name__ == "__main__":
    unittest.main()
