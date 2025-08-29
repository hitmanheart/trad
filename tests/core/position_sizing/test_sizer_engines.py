import queue
import unittest

from datetime import datetime

import numpy as np
import pandas as pd

from core.data.structures import MarketData, Portfolio
from core.events import SignalEvent
from core.position_sizing.sizer_engines import FixedPositionSizer, RiskParityPositionSizer


class TestPositionSizers(unittest.TestCase):
    def setUp(self):
        """Set up test fixtures, if any."""
        self.start_date = datetime(2020, 1, 1)
        self.initial_capital = 100000.0
        self.event_queue = queue.Queue()

        # Create a mock MarketData object with multi-index columns
        symbols = ["AAPL", "GOOG"]
        fields = ["open", "high", "low", "close", "volume"]
        columns = pd.MultiIndex.from_product([symbols, fields], names=["symbol", "field"])

        dates = pd.to_datetime([datetime(2019, 12, i + 1) for i in range(30)])

        aapl_close = 150 + np.random.randn(30).cumsum()
        goog_close = 2800 + np.random.randn(30).cumsum()

        price_data = {
            ("AAPL", "close"): aapl_close,
            ("GOOG", "close"): goog_close,
            ("AAPL", "open"): aapl_close - np.random.rand(30),
            ("GOOG", "open"): goog_close - np.random.rand(30),
            ("AAPL", "high"): aapl_close + np.random.rand(30),
            ("GOOG", "high"): goog_close + np.random.rand(30),
            ("AAPL", "low"): aapl_close - np.random.rand(30),
            ("GOOG", "low"): goog_close - np.random.rand(30),
            ("AAPL", "volume"): np.random.randint(10000, 20000, 30),
            ("GOOG", "volume"): np.random.randint(5000, 10000, 30),
        }

        self.market_data_df = pd.DataFrame(price_data, index=dates, columns=columns)
        self.market_data = MarketData(self.market_data_df)

        # Create a mock Portfolio object
        self.portfolio = Portfolio(
            initial_capital=self.initial_capital,
            start_date=self.start_date,
            position_sizer=None,  # Will be set in each test
            event_queue=self.event_queue,
            market_data=self.market_data,
        )

    def test_fixed_position_sizer(self):
        """
        Tests the FixedPositionSizer.
        """
        fixed_sizer = FixedPositionSizer(default_quantity=10)
        self.portfolio.position_sizer = fixed_sizer

        signal_event = SignalEvent(strategy_tag="test_strategy", symbol="AAPL", signal_type="LONG", strength=1.0)

        sized_order = self.portfolio.position_sizer.size_order(self.portfolio, signal_event, self.market_data)

        self.assertIsNotNone(sized_order)
        self.assertEqual(sized_order.quantity, 10)
        self.assertEqual(sized_order.symbol, "AAPL")
        # self.assertEqual(sized_order.side, OrderSide.BUY) # Sizer does not set the side

    def test_risk_parity_position_sizer_volatility(self):
        """
        Tests the _calculate_volatility method of RiskParityPositionSizer.
        """
        risk_parity_sizer = RiskParityPositionSizer()
        volatility = risk_parity_sizer._calculate_volatility("AAPL", self.market_data_df.index[-1], self.market_data)
        self.assertIsInstance(volatility, float)
        self.assertTrue(np.isfinite(volatility))  # Check for nan or inf
        self.assertGreater(volatility, 0)

    def test_risk_parity_position_sizer_weights(self):
        """
        Tests the _risk_parity_weights method of RiskParityPositionSizer.
        """
        risk_parity_sizer = RiskParityPositionSizer()
        # Create a covariance matrix for testing
        close_prices = self.market_data_df.xs("close", level="field", axis=1)
        cov_matrix = close_prices.pct_change().cov()
        weights = risk_parity_sizer._risk_parity_weights(cov_matrix)
        self.assertIsInstance(weights, np.ndarray)
        self.assertEqual(len(weights), 2)
        self.assertAlmostEqual(np.sum(weights), 1.0, places=5)

    def test_risk_parity_position_sizer_sizing(self):
        """
        Tests the size_order method of RiskParityPositionSizer.
        """
        risk_parity_sizer = RiskParityPositionSizer()
        self.portfolio.position_sizer = risk_parity_sizer

        signal_event = SignalEvent(strategy_tag="test_strategy", symbol="AAPL", signal_type="LONG", strength=1.0)

        self.portfolio.market_data = self.market_data

        sized_order = self.portfolio.position_sizer.size_order(self.portfolio, signal_event, self.market_data)

        self.assertIsNotNone(sized_order)
        self.assertGreaterEqual(sized_order.quantity, 0)
        self.assertEqual(sized_order.symbol, "AAPL")


if __name__ == "__main__":
    unittest.main()
