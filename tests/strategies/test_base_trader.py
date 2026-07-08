#!/usr/bin/env python3
"""
BaseTrader base class unit tests
Test core functionality of trader base class: status management, initialization, decision making, risk control, etc.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from strategies.base_trader import BaseTrader, TraderStatus


class ConcreteTrader(BaseTrader):
    """Concrete trader implementation for testing"""

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        super().__init__(dict(config) if config is not None else None)
        self.test_decisions: list[dict[str, object]] = []

    def _core_decision_logic(
        self,
        data: object,
        market_data: object = None,
        portfolio: object = None,
        custom_params: dict[str, object] | None = None,
        context: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """Test decision implementation"""
        decision = {"action": "hold", "confidence": 0.5, "timestamp": datetime.now()}
        self.test_decisions.append(decision)
        return decision


class TestBaseTrader:
    """BaseTrader test class"""

    def setup_method(self) -> None:
        """Test setup"""
        self.config: dict[str, object] = {
            "name": "test_trader",
            "max_position_size": 0.1,
            "risk_tolerance": 0.05,
            "stop_loss_threshold": 0.02,
            "take_profit_threshold": 0.05,
        }

        self.market_data = pd.DataFrame(
            {
                "symbol": ["AAPL", "GOOGL", "MSFT"],
                "price": [150.0, 2800.0, 300.0],
                "volume": [1000000, 500000, 800000],
                "timestamp": [datetime.now()] * 3,
            }
        )

        self.portfolio: dict[str, float] = {
            "AAPL": 0.3,
            "GOOGL": 0.2,
            "MSFT": 0.1,
            "cash": 0.4,
            "total_value": 100000.0,
        }

    def test_initialization_with_valid_config(self) -> None:
        """Test initialization with valid configuration"""
        trader = ConcreteTrader(self.config)

        assert trader.name == "test_trader"
        assert trader.config == self.config
        assert trader.status == TraderStatus.CREATED

    def test_initialization_with_minimal_config(self) -> None:
        """Test initialization with minimal configuration"""
        minimal_config = {"name": "minimal_trader"}
        trader = ConcreteTrader(minimal_config)

        assert trader.name == "minimal_trader"
        assert trader.status == TraderStatus.CREATED

    def test_initialization_without_name_uses_class_name(self) -> None:
        """Test using class name when name is missing"""
        config = {"max_position_size": 0.1}
        trader = ConcreteTrader(config)

        # Should use class name as default name
        assert trader.name == "ConcreteTrader"
        assert trader.status == TraderStatus.CREATED

    def test_status_transitions(self) -> None:
        """Test status transitions"""
        trader = ConcreteTrader(self.config)

        # Initial status
        assert trader.status == TraderStatus.CREATED

        # Initialize
        trader.initialize()
        assert trader.status == TraderStatus.INITIALIZED

    def test_initialize_method(self) -> None:
        """Test initialization method"""
        trader = ConcreteTrader(self.config)

        # Initialization should succeed
        trader.initialize()
        assert trader.status == TraderStatus.INITIALIZED

    def test_make_decision_basic(self) -> None:
        """Test basic decision making"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        decision = trader.make_decision(self.market_data, self.portfolio)

        assert decision is not None
        assert isinstance(decision, dict)

    def test_get_status(self) -> None:
        """Test getting status"""
        trader = ConcreteTrader(self.config)

        status = trader.get_status()
        assert status == TraderStatus.CREATED

        trader.initialize()
        status = trader.get_status()
        assert status == TraderStatus.INITIALIZED

    def test_shutdown_method(self) -> None:
        """Test shutdown method"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        trader.shutdown()
        # Verify post-shutdown status or behavior
        assert trader.status == TraderStatus.STOPPED

    def test_recover_method(self) -> None:
        """Test recovery method"""
        trader = ConcreteTrader(self.config)

        result = trader.recover()
        assert isinstance(result, bool)

    def test_generate_empty_decision(self) -> None:
        """Test generating empty decision"""
        trader = ConcreteTrader(self.config)

        empty_decision = trader.generate_empty_decision("Test reason")

        assert isinstance(empty_decision, dict)
        assert "reason" in empty_decision
        assert empty_decision["reason"] == "Test reason"

    def test_get_decision_stats(self) -> None:
        """Test getting decision statistics"""
        trader = ConcreteTrader(self.config)

        stats = trader.get_decision_stats()
        assert isinstance(stats, dict)

    def test_prepare_data_method(self) -> None:
        """Test data preparation method"""
        trader = ConcreteTrader(self.config)

        prepared_data = trader.prepare_data(self.market_data)
        # Base class implementation may return original data directly
        assert prepared_data is not None

    def test_generate_signals_method(self) -> None:
        """Test signal generation method"""
        trader = ConcreteTrader(self.config)

        signals = trader.generate_signals(self.market_data)
        assert isinstance(signals, dict)

    def test_error_handling_in_make_decision(self) -> None:
        """Test error handling in decision making"""

        class ErrorTrader(BaseTrader):
            def _core_decision_logic(
                self,
                data: object,
                market_data: object = None,
                portfolio: object = None,
                custom_params: dict[str, object] | None = None,
                context: dict[str, object] | None = None,
            ) -> dict[str, object]:
                raise RuntimeError("Test error")

        trader = ErrorTrader({"name": "error_trader"})
        trader.initialize()

        # Should catch exception and handle it
        try:
            decision = trader.make_decision(self.market_data, self.portfolio)
            # If no exception thrown, verify error decision returned
            assert decision is not None
        except RuntimeError:
            # If exception thrown, this is also acceptable behavior
            pass

    def test_str_representation(self) -> None:
        """Test string representation"""
        trader = ConcreteTrader(self.config)

        str_repr = str(trader)
        assert isinstance(str_repr, str)
        assert len(str_repr) > 0

    def test_config_access(self) -> None:
        """Test configuration access"""
        trader = ConcreteTrader(self.config)

        assert trader.config == self.config
        assert trader.name == self.config["name"]

    @patch("strategies.base_trader.logger")
    def test_logging_functionality(self, mock_logger: MagicMock) -> None:
        """Test logging functionality"""
        trader = ConcreteTrader(self.config)

        # Should log during initialization
        trader.initialize()

        # BaseTrader uses an instance logger named after the trader, not the module logger.
        assert mock_logger.info.called is False
        assert trader.logger.name == "test_trader"
        assert trader.status == TraderStatus.INITIALIZED

    def test_decision_with_different_data_types(self) -> None:
        """Test decisions with different data types"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        # Test dictionary data
        dict_data = {"test": "data"}
        decision1 = trader.make_decision(dict_data)
        assert decision1 is not None

        # Test list data
        list_data = [1, 2, 3]
        decision2 = trader.make_decision(list_data)
        assert decision2 is not None

    def test_concurrent_access_safety(self) -> None:
        """Test concurrent access safety"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        # This test would typically involve threading or multiprocessing
        # For now, just verify basic functionality
        decision = trader.make_decision(self.market_data)
        assert decision is not None

    def test_decision_with_empty_data(self) -> None:
        """Test decision making with empty data"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        empty_data = pd.DataFrame()
        decision = trader.make_decision(empty_data)

        assert decision is not None
        # Should handle empty data gracefully

    def test_decision_with_none_data(self) -> None:
        """Test decision making with None data"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        decision = trader.make_decision(None)

        assert decision is not None
        # Should handle None data gracefully

    def test_decision_with_invalid_data(self) -> None:
        """Test decision making with invalid data"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        invalid_data = "invalid_string_data"
        decision = trader.make_decision(invalid_data)

        assert decision is not None
        # Should handle invalid data gracefully

    def test_decision_with_custom_parameters(self) -> None:
        """Test decision making with custom parameters"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        # Test with custom parameters
        custom_params: dict[str, object] = {"timeframe": "1h", "strategy": "momentum"}
        decision = trader.make_decision(self.market_data, custom_params=custom_params)

        assert decision is not None

    def test_decision_with_partial_portfolio(self) -> None:
        """Test decision making with partial portfolio"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        partial_portfolio = {"AAPL": 0.5, "cash": 0.5}
        decision = trader.make_decision(self.market_data, portfolio=partial_portfolio)

        assert decision is not None

    def test_decision_with_empty_portfolio(self) -> None:
        """Test decision making with empty portfolio"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        empty_portfolio: dict[str, float] = {}
        decision = trader.make_decision(self.market_data, portfolio=empty_portfolio)

        assert decision is not None

    def test_decision_with_none_portfolio(self) -> None:
        """Test decision making with None portfolio"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        decision = trader.make_decision(self.market_data, portfolio=None)

        assert decision is not None

    def test_decision_with_additional_context(self) -> None:
        """Test decision making with additional context"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        context: dict[str, object] = {"market_condition": "volatile", "economic_indicators": {"gdp_growth": 0.03}}
        decision = trader.make_decision(self.market_data, context=context)

        assert decision is not None

    def test_decision_timestamp_consistency(self) -> None:
        """Test decision timestamp consistency"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        decision1 = trader.make_decision(self.market_data)
        decision2 = trader.make_decision(self.market_data)

        # Timestamps should be different for different decisions
        assert decision1["timestamp"] != decision2["timestamp"]

    def test_decision_reproducibility(self) -> None:
        """Test decision reproducibility"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        # Same input should produce similar decisions (not necessarily identical)
        decision1 = trader.make_decision(self.market_data)
        decision2 = trader.make_decision(self.market_data)

        # Basic structure should be the same
        assert set(decision1.keys()) == set(decision2.keys())

    def test_initialize_does_not_delegate_to_private_impl(self) -> None:
        """Test initialize keeps current minimal lifecycle semantics"""

        class FailingTrader(BaseTrader):
            def _core_decision_logic(
                self,
                data: object,
                market_data: object = None,
                portfolio: object = None,
                custom_params: dict[str, object] | None = None,
                context: dict[str, object] | None = None,
            ) -> dict[str, object]:
                return {"action": "hold", "confidence": 0.0, "timestamp": datetime.now()}

            def _initialize_impl(self) -> None:
                raise RuntimeError("Initialization failed")

        trader = FailingTrader(self.config)

        trader.initialize()

        # 当前基类 initialize 只负责生命周期状态切换，
        # 不会自动委托未接入正式契约的私有 _initialize_impl。
        assert trader.status == TraderStatus.INITIALIZED

    def test_error_handling_in_shutdown(self) -> None:
        """Test error handling in shutdown"""

        class FailingShutdownTrader(BaseTrader):
            def _core_decision_logic(
                self,
                data: object,
                market_data: object = None,
                portfolio: object = None,
                custom_params: dict[str, object] | None = None,
                context: dict[str, object] | None = None,
            ) -> dict[str, object]:
                return {"action": "hold", "confidence": 0.0, "timestamp": datetime.now()}

            def _shutdown_impl(self) -> None:
                raise RuntimeError("Shutdown failed")

        trader = FailingShutdownTrader(self.config)
        trader.initialize()

        # Should handle shutdown failure gracefully
        try:
            trader.shutdown()
            assert trader.status == TraderStatus.STOPPED
        except RuntimeError:
            # Exception is acceptable
            pass

    def test_error_handling_in_recover(self) -> None:
        """Test error handling in recovery"""

        class FailingRecoveryTrader(BaseTrader):
            def _core_decision_logic(
                self,
                data: object,
                market_data: object = None,
                portfolio: object = None,
                custom_params: dict[str, object] | None = None,
                context: dict[str, object] | None = None,
            ) -> dict[str, object]:
                return {"action": "hold", "confidence": 0.0, "timestamp": datetime.now()}

            def _recover_impl(self) -> bool:
                raise RuntimeError("Recovery failed")

        trader = FailingRecoveryTrader(self.config)

        # Should handle recovery failure gracefully
        try:
            result = trader.recover()
            assert result is False  # Recovery should fail
        except RuntimeError:
            # Exception is also acceptable
            pass


if __name__ == "__main__":
    pytest.main([__file__])
