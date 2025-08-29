import unittest

from unittest.mock import patch

import pandas as pd
import pytest

from core.exceptions import (
    DataValidationError,
    TraderInitializationError,
    TraderStatusError,
)
from strategies.base_trader import BaseTrader, TraderStatus
from strategies.moving_average_trader import MovingAverageTrader


class TestBaseTrader(unittest.TestCase):
    def setUp(self):
        self.config = {"name": "TestTrader"}
        self.trader = BaseTrader(config=self.config)
        # Note: Most tests that need an initialized trader call initialize() themselves.

    def test_initialization(self):
        self.assertEqual(self.trader.name, "TestTrader")
        self.assertIsInstance(self.trader.get_decision_stats(), dict)
        self.assertEqual(self.trader.get_status(), TraderStatus.CREATED)

    def test_make_decision_requires_subclass(self):
        with self.assertRaises(NotImplementedError):
            self.trader._core_decision_logic(None)

    @patch("strategies.base_trader.BaseTrader._validate_data")
    @patch("strategies.base_trader.BaseTrader._core_decision_logic")
    @patch("strategies.base_trader.BaseTrader._update_state")
    @patch("strategies.base_trader.BaseTrader._log_metrics")
    def test_template_method_flow(self, mock_log, mock_update, mock_decision, mock_validate):
        self.trader.initialize()
        mock_decision.return_value = {"action": "buy"}
        data = {"stock": {"price": 10}}

        self.trader.make_decision(data)

        mock_validate.assert_called_once_with(data)
        mock_decision.assert_called_once_with(data, None, None)
        mock_update.assert_called_once_with({"action": "buy"})
        mock_log.assert_called_once_with({"action": "buy"})

    @patch("strategies.base_trader.BaseTrader._handle_error")
    def test_error_handling(self, mock_handle_error):
        self.trader.initialize()
        data = pd.DataFrame({"price": [10]})
        with patch.object(self.trader, "_validate_data", side_effect=Exception("Test Error")):
            self.trader.make_decision(data)
            mock_handle_error.assert_called_once()

    def test_pre_decision_hook_is_called(self):
        """Verify that the _pre_decision_hooks method is called in the decision process."""
        self.trader.initialize()
        with patch.object(self.trader, "_pre_decision_hooks") as mock_pre_hooks, patch.object(
            self.trader, "_core_decision_logic", return_value={"action": "hold"}
        ):
            test_data = pd.DataFrame({"price": [100]})
            self.trader.make_decision(test_data)
            mock_pre_hooks.assert_called_once_with(test_data)

    def test_post_decision_hook_is_called(self):
        """Verify that the _post_decision_hooks method is called after the core logic."""
        self.trader.initialize()
        with patch.object(self.trader, "_post_decision_hooks") as mock_post_hooks, patch.object(
            self.trader, "_core_decision_logic", return_value={"action": "buy"}
        ) as mock_core_logic:
            test_data = pd.DataFrame({"price": [100]})
            decision = self.trader.make_decision(test_data)
            mock_post_hooks.assert_called_once_with(test_data, decision)

    def test_hooks_are_not_called_if_validation_fails(self):
        """Ensure hooks are not called if data validation fails."""
        self.trader.initialize()
        with patch.object(
            self.trader, "_validate_data", side_effect=DataValidationError("Invalid data")
        ) as mock_validate, patch.object(self.trader, "_pre_decision_hooks") as mock_pre_hooks, patch.object(
            self.trader, "_post_decision_hooks"
        ) as mock_post_hooks, patch.object(self.trader, "_handle_error") as mock_handle_error:
            test_data = pd.DataFrame({"price": [-10]})  # Invalid data
            self.trader.make_decision(test_data)

            mock_validate.assert_called_once_with(test_data)
            mock_pre_hooks.assert_not_called()
            mock_post_hooks.assert_not_called()
            mock_handle_error.assert_called_once()
            self.assertEqual(self.trader.get_status(), TraderStatus.ERROR)

    @patch("strategies.base_trader.BaseTrader._transition_to")
    def test_initialize_calls_transition_to(self, mock_transition_to):
        """Verify that initialize calls _transition_to."""
        trader = BaseTrader(config=self.config)
        trader.initialize()
        mock_transition_to.assert_called_with(TraderStatus.INITIALIZED)


class TestTraderStatus(unittest.TestCase):
    def setUp(self):
        self.trader = BaseTrader()

    def test_initial_status(self):
        self.assertEqual(self.trader.get_status(), TraderStatus.CREATED)

    def test_initialize_status(self):
        self.trader.initialize()
        self.assertEqual(self.trader.get_status(), TraderStatus.INITIALIZED)

    def test_running_status(self):
        self.trader.initialize()
        with patch.object(self.trader, "_core_decision_logic", return_value={}):
            self.trader.make_decision({"dummy": {"price": 1}})
        self.assertEqual(self.trader.get_status(), TraderStatus.RUNNING)

    def test_error_status(self):
        self.trader.initialize()
        with patch.object(self.trader, "_validate_data", side_effect=Exception("Test Error")):
            self.trader.make_decision({})
        self.assertEqual(self.trader.get_status(), TraderStatus.ERROR)

    def test_shutdown_status(self):
        self.trader.shutdown()
        self.assertEqual(self.trader.get_status(), TraderStatus.STOPPED)

    def test_recovery(self):
        self.trader.status = TraderStatus.ERROR
        self.assertTrue(self.trader.recover())
        self.assertEqual(self.trader.get_status(), TraderStatus.RUNNING)
        self.assertFalse(self.trader.recover())  # Should not recover if not in ERROR state

    def test_decision_in_wrong_state(self):
        self.trader.status = TraderStatus.STOPPED
        decision = self.trader.make_decision({})
        self.assertEqual(decision["action"], "hold")

    def test_transition_to_updates_status_and_logs(self):
        """Verify the _transition_to method updates status and logs the change."""
        self.trader.initialize()  # from CREATED to INITIALIZED
        with patch.object(self.trader.logger, "info") as mock_log_info:
            self.trader._transition_to(TraderStatus.RUNNING)
            self.assertEqual(self.trader.get_status(), TraderStatus.RUNNING)
            mock_log_info.assert_called_with(f"Trader '{self.trader.name}' status changed from INITIALIZED to RUNNING")


from unittest.mock import Mock

from core.data.structures import MarketData


class TestMovingAverageTrader(unittest.TestCase):
    def setUp(self):
        # Configure the trader to look for the 'price' field in the 'STOCK_A' data
        self.config = {
            "name": "MySimpleTrader",
            "parameters": {"price_field": "close", "short_window": 5, "long_window": 10},
            "symbols": ["STOCK_A"],
        }
        self.trader = MovingAverageTrader(config=self.config)
        self.trader.initialize()
        self.mock_market_data = Mock(spec=MarketData)
        self.mock_portfolio = Mock()
        self.timestamp = pd.Timestamp("2023-01-25")

    def test_validate_data_success(self):
        """Test that valid, nested dictionary data passes validation."""
        data = {"STOCK_A": {"price": 15}}
        try:
            self.trader._validate_data(data)
        except DataValidationError:
            self.fail("DataValidationError raised unexpectedly")

    def test_validate_data_not_dict(self):
        """Test that non-dictionary data fails validation."""
        with self.assertRaises(DataValidationError):
            self.trader._validate_data([1, 2, 3])

    def test_decision_logic_buy_golden_cross(self):
        """Test the buy logic for a golden cross signal."""
        # Arrange: Create historical data that results in a golden cross
        # 使用最终验证的金叉数据，在第24和第25个点之间发生交叉
        prices = [
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            10.0,
            12.0,
        ]

        history_df = pd.DataFrame({"close": prices})
        self.mock_market_data.get_history_for_symbol.return_value = history_df
        data = {"STOCK_A": {"price": 12.0, "timestamp": self.timestamp, "close": 12.0}}

        # Act
        decision = self.trader._core_decision_logic(data, self.mock_market_data, self.mock_portfolio)

        # Assert
        expected_signal = {"action": "rebalance", "target_position": 0.8}
        self.assertEqual(decision["action"], "rebalance")
        self.assertIn("STOCK_A", decision["signals"])
        self.assertEqual(decision["signals"]["STOCK_A"], expected_signal)
        self.mock_market_data.get_history_for_symbol.assert_called_once()

    def test_decision_logic_sell_death_cross(self):
        """Test the sell logic for a death cross signal."""
        # Arrange: Create historical data that results in a death cross
        # 使用最终验证的死叉数据，在第24和第25个点之间发生交叉
        prices = [
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.0,
            15.1,
            15.2,
            12.0,
        ]

        history_df = pd.DataFrame({"close": prices})
        self.mock_market_data.get_history_for_symbol.return_value = history_df
        data = {"STOCK_A": {"price": 12.0, "timestamp": self.timestamp, "close": 12.0}}

        # Act
        decision = self.trader._core_decision_logic(data, self.mock_market_data, self.mock_portfolio)

        # Assert
        expected_signal = {"action": "rebalance", "target_position": 0.0}
        self.assertEqual(decision["action"], "rebalance")
        self.assertIn("STOCK_A", decision["signals"])
        self.assertEqual(decision["signals"]["STOCK_A"], expected_signal)

    def test_decision_logic_hold_no_cross(self):
        """Test the hold logic when there is no crossover event."""
        # Arrange: Create stable historical data
        prices = list(range(10, 30))
        history_df = pd.DataFrame({"close": prices})
        self.mock_market_data.get_history_for_symbol.return_value = history_df
        data = {"STOCK_A": {"price": 30, "timestamp": self.timestamp}}

        # Act
        decision = self.trader._core_decision_logic(data, self.mock_market_data, self.mock_portfolio)

        # Assert
        self.assertEqual(decision["action"], "rebalance")
        self.assertEqual(decision["signals"], {})  # No signals generated

    def test_decision_logic_missing_price_field_in_history(self):
        """Test that it handles missing price field in historical data gracefully."""
        # Arrange: History is missing the 'close' column
        history_df = pd.DataFrame({"other_field": list(range(20))})
        self.mock_market_data.get_history_for_symbol.return_value = history_df
        data = {"STOCK_A": {"price": 20, "timestamp": self.timestamp}}

        # Act
        decision = self.trader._core_decision_logic(data, self.mock_market_data, self.mock_portfolio)

        # Assert
        self.assertEqual(decision["action"], "rebalance")
        self.assertEqual(decision["signals"], {})  # No signal should be generated


class TestTraderExceptions:
    """测试 BaseTrader 的异常处理"""

    def test_initialization_with_invalid_config(self):
        """测试使用无效配置初始化时是否引发 TraderInitializationError，其中包含 TraderConfigError"""
        with pytest.raises(TraderInitializationError) as exc_info:
            BaseTrader(config="not a dict")
        assert "Config must be a dictionary or None" in str(exc_info.value)

    def test_transition_to_invalid_status_type(self):
        """测试向无效状态类型转换时是否引发 TraderStatusError"""
        trader = BaseTrader()
        with pytest.raises(TraderStatusError, match="Invalid status type"):
            trader._transition_to("invalid_status")

    def test_validate_data_with_none(self):
        """测试使用 None 数据调用 _validate_data 时是否引发 DataValidationError"""
        trader = BaseTrader()
        with pytest.raises(DataValidationError, match="Input data cannot be None"):
            trader._validate_data(None)

    def test_make_decision_handles_data_validation_error(self, caplog):
        """测试 make_decision 是否能正确处理 DataValidationError"""
        trader = BaseTrader()
        trader.initialize()

        # make_decision will call _validate_data internally
        decision = trader.make_decision(None)

        assert trader.get_status() == TraderStatus.ERROR
        assert "An error occurred during decision making" in caplog.text
        assert decision == trader.generate_empty_decision()


if __name__ == "__main__":
    unittest.main()
