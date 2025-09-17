import json
import os
import sys
import unittest
from datetime import datetime
from unittest.mock import patch

from strategies.risk.risk_manager import RiskManager

# Add project root to sys.path to allow imports from other directories
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, project_root)


class TestRiskManagerNewFeatures(unittest.TestCase):
    def setUp(self):
        """Set up test environment for each test case."""
        self.config = {
            "max_daily_loss": 0.1,
            "max_position_size": 0.1,
            "liquidity_threshold": 1000000,
            "stop_loss_threshold": 0.05,
            "risk_budget": {"default": 0.1},
        }

        # Mock get_risk_config函数
        self.mock_get_risk_config = patch("strategies.risk.risk_manager.get_risk_config").start()
        self.mock_get_risk_config.return_value = self.config

        # Mock audit log path
        self.test_audit_log = "logs/test_governance_audit.log"
        self.mock_audit_log_path = patch(
            "strategies.risk.risk_manager.AUDIT_LOG_PATH", self.test_audit_log
        ).start()

        self.risk_manager = RiskManager()

        if os.path.exists(self.test_audit_log):
            os.remove(self.test_audit_log)

    def tearDown(self):
        """Clean up test environment after each test case."""
        patch.stopall()
        if os.path.exists(self.test_audit_log):
            os.remove(self.test_audit_log)

    def test_perform_post_trade_risk_check_pass(self):
        """Test case for a successful post-trade risk check."""
        trade = {
            "symbol": "000001",
            "quantity": 10,
            "price": 15.0,
            "side": "buy",
            "timestamp": datetime.now().isoformat(),
        }
        portfolio = {
            "total_value": 1000000,
            "positions": {"000001": 50},
            "liquidity": {"000001": 2000000},
            "daily_loss": -0.02,
        }
        passed, message = self.risk_manager.perform_post_trade_risk_check(trade, portfolio)
        self.assertTrue(passed)
        self.assertIn("二次硬线检查通过", message)

    def test_perform_post_trade_risk_check_position_exceeded(self):
        """Test case for when position size exceeds the limit."""
        trade = {
            "symbol": "AAPL",
            "quantity": 1000,
            "price": 150.0,
            "side": "buy",
            "timestamp": datetime.now().isoformat(),
        }
        portfolio = {
            "total_value": 1000000,
            "positions": {"AAPL": 1333},
            "liquidity": {"AAPL": 2000000},
            "daily_loss": -0.02,
        }
        passed, message = self.risk_manager.perform_post_trade_risk_check(trade, portfolio)
        self.assertFalse(passed)
        self.assertIn("仓位", message)
        self.assertIn("超过限制", message)

    def test_perform_post_trade_risk_check_daily_loss_exceeded(self):
        """Test case for when daily loss exceeds the limit."""
        trade = {
            "symbol": "AAPL",
            "quantity": 100,
            "price": 150.0,
            "side": "buy",
            "timestamp": datetime.now().isoformat(),
        }
        portfolio = {
            "total_value": 1000000,
            "positions": {"AAPL": 500},
            "liquidity": {"AAPL": 2000000},
            "daily_loss": -0.12,
        }
        passed, message = self.risk_manager.perform_post_trade_risk_check(trade, portfolio)
        self.assertFalse(passed)
        self.assertIn("每日亏损", message)

    def test_perform_post_trade_risk_check_liquidity_insufficient(self):
        """Test case for when liquidity is insufficient."""
        trade = {
            "symbol": "AAPL",
            "quantity": 100,
            "price": 150.0,
            "side": "buy",
            "timestamp": datetime.now().isoformat(),
        }
        portfolio = {
            "total_value": 1000000,
            "positions": {"AAPL": 500},
            "liquidity": {"AAPL": 500000},
            "daily_loss": -0.02,
        }
        passed, message = self.risk_manager.perform_post_trade_risk_check(trade, portfolio)
        self.assertFalse(passed)
        self.assertIn("流动性", message)

    def test_log_governance_audit(self):
        """Test the governance audit logging functionality."""
        message = "Test audit log"
        details = {
            "trades": [
                {
                    "symbol": "AAPL",
                    "quantity": 100,
                    "price": 150.0,
                    "side": "buy",
                    "timestamp": datetime.now().isoformat(),
                }
            ],
            "portfolio": {
                "total_value": 1000000,
                "positions": {"AAPL": 10000},
                "liquidity": {"AAPL": 2000000},
                "daily_loss": -0.02,
            },
        }
        self.risk_manager.log_governance_audit(message, details)
        self.assertTrue(os.path.exists(self.test_audit_log))
        with open(self.test_audit_log, encoding="utf-8") as f:
            log_data = json.load(f)
            self.assertEqual(log_data["message"], message)
            self.assertEqual(log_data["details"]["trades"][0]["symbol"], "AAPL")
            self.assertEqual(log_data["details"]["portfolio"]["liquidity"]["AAPL"], 2000000)

    def test_update_market_volatility_high(self):
        """Test risk parameter adjustment for high market volatility."""
        rm = RiskManager()
        rm.update_market_volatility(0.35)
        self.assertAlmostEqual(
            rm.config.get("max_position_size"), self.config["max_position_size"] * 0.5, places=6
        )
        self.assertAlmostEqual(
            rm.config.get("stop_loss_threshold"), self.config["stop_loss_threshold"] * 0.6, places=6
        )

    def test_update_market_volatility_low(self):
        """Test risk parameter adjustment for low market volatility."""
        rm = RiskManager()
        rm.original_risk_params = rm.config.copy()
        rm.update_market_volatility(0.08)
        expected_size = min(
            self.config["max_position_size"] * 1.1, self.config["max_position_size"]
        )
        self.assertAlmostEqual(rm.config.get("max_position_size"), expected_size, places=6)

    def test_learn_from_performance_by_reward_positive(self):
        """Test learning from positive reward performance."""
        before = self.risk_manager.config["max_position_size"]
        self.risk_manager.learn_from_performance_by_reward(0.05)
        after = self.risk_manager.config["max_position_size"]
        self.assertAlmostEqual(after, min(0.12, before * 1.01), places=6)

    def test_learn_from_performance_by_reward_negative(self):
        """Test learning from negative reward performance."""
        before = self.risk_manager.config["max_position_size"]
        self.risk_manager.learn_from_performance_by_reward(-0.05)
        after = self.risk_manager.config["max_position_size"]
        self.assertAlmostEqual(after, max(0.05, before * 0.99), places=6)

    def test_learn_from_performance_by_trader_id_good(self):
        """Test learning from a trader with good performance."""
        trader_id = "good_trader"
        self.risk_manager.trader_performance[trader_id] = {
            "sharpe_ratio": 1.5,
            "max_drawdown": 0.05,
            "win_rate": 0.60,
        }
        self.risk_manager.risk_budget[trader_id] = 0.10
        self.risk_manager.learn_from_performance(trader_id)
        self.assertAlmostEqual(self.risk_manager.risk_budget[trader_id], 0.105, places=6)

    def test_learn_from_performance_by_trader_id_bad(self):
        """Test learning from a trader with bad performance."""
        trader_id = "bad_trader"
        self.risk_manager.trader_performance[trader_id] = {
            "sharpe_ratio": 0.3,
            "max_drawdown": 0.25,
            "win_rate": 0.40,
        }
        self.risk_manager.risk_budget[trader_id] = 0.10
        self.risk_manager.learn_from_performance(trader_id)
        self.assertAlmostEqual(self.risk_manager.risk_budget[trader_id], 0.09, places=6)

    def test_adjust_risk_parameters_based_on_market_regime_trend_up(self):
        """Test risk parameter adjustment for an upward trend market regime."""
        rm = RiskManager()
        rm.original_risk_params = rm.config.copy()
        rm.adjust_risk_parameters_based_on_market_regime("trend_up")
        self.assertGreater(
            rm.config["max_position_size"], rm.original_risk_params["max_position_size"]
        )

    def test_adjust_risk_parameters_based_on_market_regime_trend_down(self):
        """Test risk parameter adjustment for a downward trend market regime."""
        rm = RiskManager()
        rm.original_risk_params = rm.config.copy()
        rm.adjust_risk_parameters_based_on_market_regime("trend_down")
        self.assertLess(
            rm.config["max_position_size"], rm.original_risk_params["max_position_size"]
        )

    def test_adjust_risk_parameters_based_on_market_regime_volatile(self):
        """Test risk parameter adjustment for a volatile market regime."""
        rm = RiskManager()
        rm.original_risk_params = rm.config.copy()
        rm.adjust_risk_parameters_based_on_market_regime("volatile")
        self.assertAlmostEqual(
            rm.config["max_position_size"], rm.original_risk_params["max_position_size"] * 0.7
        )

    def test_adjust_risk_parameters_based_on_market_regime_range_bound(self):
        """Test risk parameter adjustment for a range-bound market regime."""
        rm = RiskManager()
        rm.original_risk_params = rm.config.copy()
        rm.adjust_risk_parameters_based_on_market_regime("range_bound")
        self.assertLess(
            rm.config["max_position_size"], rm.original_risk_params["max_position_size"]
        )

    def test_adjust_risk_parameters_based_on_market_regime_unknown(self):
        """Test risk parameter adjustment for an unknown market regime."""
        rm = RiskManager()
        rm.original_risk_params = rm.config.copy()
        rm.adjust_risk_parameters_based_on_market_regime("unknown")
        self.assertEqual(
            rm.config["max_position_size"], rm.original_risk_params["max_position_size"]
        )
