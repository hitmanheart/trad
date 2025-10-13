"""测试方法"""

import queue
import unittest
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from zcore.position_sizing.sizer_engines import FixedPositionSizer, RiskParityPositionSizer
from zinfra.persistence.structures import MarketData, Portfolio
from zservices.events import SignalEvent


class TestPositionSizers(unittest.TestCase):
    def setUp(self):
        self.start_date = datetime(2020, 1, 1)

        self.initial_capital = 100000.0

        self.event_queue = queue.Queue()

        # Construct multi-field market data for two stocks over 30 days

        dates = pd.date_range(self.start_date - timedelta(days=29), self.start_date, freq="D")

        aapl_close = 150 + np.cumsum(np.random.randn(len(dates)))

        goog_close = 1000 + np.cumsum(np.random.randn(len(dates)))

        price_data = {
            ("AAPL", "close"): aapl_close,
            ("GOOG", "close"): goog_close,
            ("AAPL", "open"): aapl_close - np.random.rand(len(dates)),
            ("GOOG", "open"): goog_close - np.random.rand(len(dates)),
            ("AAPL", "high"): aapl_close + np.random.rand(len(dates)),
            ("GOOG", "high"): goog_close + np.random.rand(len(dates)),
            ("AAPL", "low"): aapl_close - np.random.rand(len(dates)),
            ("GOOG", "low"): goog_close - np.random.rand(len(dates)),
            ("AAPL", "volume"): np.random.randint(10000, 20000, len(dates)),
            ("GOOG", "volume"): np.random.randint(5000, 10000, len(dates)),
        }

        columns = pd.MultiIndex.from_tuples(price_data.keys(), names=["symbol", "field"])

        self.market_data_df = pd.DataFrame(price_data, index=dates, columns=columns)

        self.market_data = MarketData(self.market_data_df)

        self.portfolio = Portfolio(
            market_data=self.market_data,
            event_queue=self.event_queue,
            initial_capital=self.initial_capital,
            commission=0.0,
            slippage=0.0,
            strategy_tag="test_strategy",
        )

    def test_fixed_position_sizer(self):
        fixed_sizer = FixedPositionSizer(fixed_quantity=10)

        self.portfolio.position_sizer = fixed_sizer

        signal_event = SignalEvent(
            strategy_tag="test_strategy", symbol="AAPL", signal_type="LONG", strength=1.0,
        )

        sized_order = self.portfolio.position_sizer.size_order(
            self.portfolio, signal_event, self.market_data,
        )

        self.assertIsNotNone(sized_order)

        self.assertEqual(sized_order.quantity, 10)

        self.assertEqual(sized_order.symbol, "AAPL")

    def test_risk_parity_position_sizer_volatility(self):
        risk_parity_sizer = RiskParityPositionSizer(lookback_days=10)

        hist = self.market_data.get_history_for_symbol("AAPL", self.market_data.end_date, 10)

        volatility = risk_parity_sizer._calculate_volatility(hist)

        self.assertIsInstance(volatility, float)

        self.assertTrue(np.isfinite(volatility))

        self.assertGreater(volatility, 0)

    def test_risk_parity_position_sizer_weights(self):
        risk_parity_sizer = RiskParityPositionSizer(lookback_days=10)

        weights = risk_parity_sizer._risk_parity_weights(
            self.market_data, self.market_data.end_date,
        )

        self.assertIsInstance(weights, np.ndarray)

        self.assertEqual(len(weights), 2)

        self.assertAlmostEqual(np.sum(weights), 1.0, places=5)

    def test_risk_parity_position_sizer_sizing(self):
        risk_parity_sizer = RiskParityPositionSizer(lookback_days=10)

        self.portfolio.position_sizer = risk_parity_sizer

        signal_event = SignalEvent(
            strategy_tag="test_strategy", symbol="AAPL", signal_type="LONG", strength=1.0,
        )

        self.portfolio.market_data = self.market_data

        sized_order = self.portfolio.position_sizer.size_order(
            self.portfolio, signal_event, self.market_data,
        )

        self.assertIsNotNone(sized_order)

        self.assertGreaterEqual(sized_order.quantity, 0)

        self.assertEqual(sized_order.symbol, "AAPL")
