"""测试方法"""

import ast
import queue
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd

from zcore.position_sizing.sizer_engines import (
    FixedPositionSizer,
    MarketDataLike,
    PortfolioLike,
    RiskParityPositionSizer,
    SignalEventLike,
)
from zinfra.persistence.structures import MarketData, Portfolio
from zservices.events import SignalEvent


class TestPositionSizers(unittest.TestCase):
    start_date: datetime
    initial_capital: float
    event_queue: queue.Queue[object]
    market_data_df: pd.DataFrame
    market_data: MarketData
    portfolio: Portfolio

    def setUp(self) -> None:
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

    def test_fixed_position_sizer(self) -> None:
        fixed_sizer = FixedPositionSizer(fixed_quantity=10)

        signal_event = SignalEvent(
            strategy_tag="test_strategy", symbol="AAPL", signal_type="LONG", strength=1.0,
        )

        sized_order = fixed_sizer.size_order(
            self.portfolio, cast(SignalEventLike, signal_event), self.market_data,
        )

        self.assertIsNotNone(sized_order)
        assert sized_order is not None

        self.assertEqual(sized_order.quantity, 10)

        self.assertEqual(sized_order.symbol, "AAPL")

    def test_risk_parity_position_sizer_volatility(self) -> None:
        risk_parity_sizer = RiskParityPositionSizer(lookback_days=10)

        end_date = self.market_data.end_date
        assert end_date is not None
        hist = self.market_data.get_history_for_symbol("AAPL", end_date, 10)
        assert hist is not None

        volatility = risk_parity_sizer._calculate_volatility(hist)

        self.assertIsInstance(volatility, float)

        self.assertTrue(np.isfinite(volatility))

        self.assertGreater(volatility, 0)

    def test_risk_parity_position_sizer_weights(self) -> None:
        risk_parity_sizer = RiskParityPositionSizer(lookback_days=10)

        end_date = self.market_data.end_date
        assert end_date is not None
        weights = risk_parity_sizer._risk_parity_weights(
            self.market_data, end_date,
        )

        self.assertIsInstance(weights, np.ndarray)

        self.assertEqual(len(weights), 2)

        self.assertAlmostEqual(np.sum(weights), 1.0, places=5)

    def test_risk_parity_position_sizer_rejects_non_numeric_snapshot_price(self) -> None:
        risk_parity_sizer = RiskParityPositionSizer(lookback_days=10)
        end_date = self.market_data.end_date
        assert end_date is not None

        class _InvalidPriceMarketData:
            def __init__(self, base: MarketData) -> None:
                self.data = base.data
                self.assets = base.assets
                self._base = base

            def get_history_for_symbol(
                self,
                symbol: str,
                end_date: pd.Timestamp,
                lookback_days: int,
            ) -> pd.DataFrame | pd.Series | None:
                return self._base.get_history_for_symbol(symbol, end_date, lookback_days)

            def get_snapshot(self, date: pd.Timestamp) -> dict[str, dict[str, object]]:
                del date
                return {"AAPL": {"price": object()}}

        with self.assertRaisesRegex(TypeError, "snapshot price must be float-compatible"):
            risk_parity_sizer._get_price(_InvalidPriceMarketData(self.market_data), "AAPL", end_date)

    def test_risk_parity_position_sizer_sizing(self) -> None:
        risk_parity_sizer = RiskParityPositionSizer(lookback_days=10)

        signal_event = SignalEvent(
            strategy_tag="test_strategy", symbol="AAPL", signal_type="LONG", strength=1.0,
        )

        self.portfolio.market_data = self.market_data

        sized_order = risk_parity_sizer.size_order(
            self.portfolio, cast(SignalEventLike, signal_event), self.market_data,
        )

        self.assertIsNotNone(sized_order)
        assert sized_order is not None

        quantity = sized_order.quantity
        assert isinstance(quantity, int | float)
        self.assertGreaterEqual(quantity, 0)

        self.assertEqual(sized_order.symbol, "AAPL")


def test_position_sizers_do_not_import_market_structures_from_zinfra() -> None:
    root = Path(__file__).resolve().parents[3]
    path = root / "zcore" / "position_sizing" / "sizer_engines.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "zinfra.persistence.structures":
            continue
        imported_names = {alias.name for alias in node.names}
        blocked = sorted(imported_names & {"MarketData", "Portfolio"})
        if blocked:
            violations.append(", ".join(blocked))

    assert violations == []


def test_legacy_market_structures_satisfy_position_sizer_protocols() -> None:
    dates = pd.date_range("2026-01-01", periods=2, freq="D")
    columns = pd.MultiIndex.from_tuples([("AAPL", "close")], names=["symbol", "field"])
    market_data = cast(
        MarketDataLike,
        MarketData(pd.DataFrame({("AAPL", "close"): [1.0, 2.0]}, index=dates, columns=columns)),
    )
    portfolio = cast(
        PortfolioLike,
        Portfolio(
            market_data=cast(MarketData, market_data),
            event_queue=queue.Queue(),
            initial_capital=1000.0,
            commission=0.0,
            slippage=0.0,
            strategy_tag="protocol_surface",
        ),
    )

    assert list(market_data.assets) == ["AAPL"]
    assert market_data.get_history_for_symbol("AAPL", pd.Timestamp("2026-01-02"), 2) is not None
    assert market_data.get_snapshot(pd.Timestamp("2026-01-02"))["AAPL"]["close"] == 2.0
    assert float(getattr(portfolio, "total_value", 0.0)) == 1000.0
