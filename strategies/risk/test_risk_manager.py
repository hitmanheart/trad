import json
import os
import sys
import unittest

# 将项目根目录添加到sys.path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if project_root not in sys.path:
    sys.path.append(project_root)

from datetime import datetime
from unittest.mock import patch

from strategies.risk.risk_manager import RiskManager


class TestRiskManagerNewFeatures(unittest.TestCase):
    def setUp(self):
        # 初始化测试配置
        self.config = {
            "max_daily_loss": 0.1,  # 每日最大亏损比例调整为10%
            "max_position_size": 0.1,  # 单只股票最大仓位比例
            "liquidity_threshold": 1000000,  # 流动性阈值保持为100万，与代码默认值一致
            "stop_loss_threshold": 0.05,
        }

        # Mock ConfigManager to control config values for tests
        self.mock_get_config = patch("strategies.risk.risk_manager.ConfigManager.get_config").start()
        self.mock_get_config.return_value = self.config

        # Mock AUDIT_LOG_PATH to use a test-specific log file
        self.test_audit_log = "logs/test_governance_audit.log"
        self.mock_audit_log_path = patch("strategies.risk.risk_manager.AUDIT_LOG_PATH", self.test_audit_log).start()

        # 创建风险管理器实例
        self.risk_manager = RiskManager()

        # 确保测试日志文件不存在
        if os.path.exists(self.test_audit_log):
            os.remove(self.test_audit_log)

    def tearDown(self):
        # Stop all patches
        patch.stopall()
        # 清理测试日志文件
        if os.path.exists(self.test_audit_log):
            os.remove(self.test_audit_log)

    def test_perform_post_trade_risk_check_pass(self):
        # 测试通过的交易后风险检查
        # 构建测试数据
        trade = {
            "symbol": "AAPL",
            "quantity": 10,
            "price": 150.0,
            "side": "buy",
            "timestamp": datetime.now().isoformat(),
        }
        portfolio = {
            "total_value": 1000000,
            "positions": {"AAPL": 50},
            "liquidity": {"AAPL": 2000000},
            "daily_loss": 0.02,
        }

        # 执行风险检查
        passed, message = self.risk_manager.perform_post_trade_risk_check(trade, portfolio)

        # 验证结果
        self.assertTrue(passed, message)
        self.assertIn("二次硬线检查通过", message)

    def test_perform_post_trade_risk_check_position_exceeded(self):
        # 测试仓位超过限制的情况
        trade = {
            "symbol": "AAPL",
            "quantity": 1000,
            "price": 150.0,
            "side": "buy",
            "timestamp": datetime.now().isoformat(),
        }
        portfolio = {
            "total_value": 1000000,
            "positions": {"AAPL": 1333},  # 约20% 的仓位 (1333 * 150 = 199950), 超过最大仓位限制
            "liquidity": {"AAPL": 2000000},
            "daily_loss": 0.02,
        }

        # 执行风险检查
        passed, message = self.risk_manager.perform_post_trade_risk_check(trade, portfolio)

        # 验证结果
        self.assertFalse(passed)
        self.assertIn("仓位", message) and self.assertIn("超过限制", message)

    def test_perform_post_trade_risk_check_daily_loss_exceeded(self):
        # 测试每日亏损超过限制的情况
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
            "daily_loss": -0.12,  # 12% 的亏损，超过每日最大亏损限制 (修正为负数)
        }

        # 执行风险检查
        passed, message = self.risk_manager.perform_post_trade_risk_check(trade, portfolio)

        # 验证结果
        self.assertFalse(passed)
        self.assertIn("每日亏损", message)

    def test_perform_post_trade_risk_check_liquidity_insufficient(self):
        # 测试流动性不足的情况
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
            "liquidity": {"AAPL": 500000},  # 低于流动性阈值（100万）
            "daily_loss": -0.02, # 修正为负数以通过前面的检查
        }

        # 执行风险检查
        passed, message = self.risk_manager.perform_post_trade_risk_check(trade, portfolio)

        # 验证结果
        self.assertFalse(passed)
        self.assertIn("流动性", message)

    def test_log_governance_audit(self):
        # 测试治理审计日志记录
        # 构建测试数据
        audit_type = "post_trade_risk_check"
        status = "passed"
        message = "二次硬线检查通过"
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
                "positions": {"AAPL": 10000},  # 1% 的仓位
                "liquidity": {"AAPL": 2000000},
                "daily_loss": -0.02,  # 注意亏损应该是负数
            },
        }

        # 记录审计日志
        self.risk_manager._log_governance_audit(audit_type, status, message, details)

        # 验证日志文件存在
        self.assertTrue(os.path.exists(self.test_audit_log))

        # 读取并验证日志内容
        with open(self.test_audit_log, encoding="utf-8") as f:
            log_entry = f.readline().strip()
            log_data = json.loads(log_entry)

        # 验证日志数据
        self.assertEqual(log_data["audit_type"], audit_type)
        self.assertEqual(log_data["status"], status)
        self.assertEqual(log_data["message"], message)
        self.assertEqual(log_data["details"]["trades"][0]["symbol"], "AAPL")
        self.assertEqual(log_data["details"]["portfolio"]["liquidity"]["AAPL"], 2000000)
        self.assertEqual(log_data["details"]["portfolio"]["positions"]["AAPL"], 10000)
        self.assertEqual(log_data["details"]["portfolio"]["daily_loss"], -0.02)
        self.assertIn("timestamp", log_data)

    def test_update_market_volatility_high(self):
        # 高波动率应收紧风险参数
        self.risk_manager.update_market_volatility(0.35)
        self.assertAlmostEqual(self.risk_manager.config.get("max_position_size"), 0.05, places=6)
        self.assertAlmostEqual(self.risk_manager.config.get("stop_loss_threshold"), 0.03, places=6)

    def test_update_market_volatility_low(self):
        # 低波动率时适当放松，但不超过原始上限
        # 使用单独实例，避免前置测试副作用
        rm = RiskManager(config={"max_daily_loss": 0.1, "max_position_size": 0.08, "stop_loss_threshold": 0.05})
        rm.update_market_volatility(0.1)
        # 0.08 * 1.1 = 0.088，不超过原始上限0.1
        self.assertAlmostEqual(rm.config.get("max_position_size"), 0.088, places=6)

    def test_learn_from_performance_by_reward_positive(self):
        # 正向奖励应轻微增加最大仓位上限（上限0.12）
        before = self.risk_manager.config.get("max_position_size")
        self.risk_manager.learn_from_performance(1.5)
        after = self.risk_manager.config.get("max_position_size")
        self.assertGreater(after, before)
        self.assertAlmostEqual(after, min(0.12, before * 1.01), places=6)

    def test_learn_from_performance_by_reward_negative(self):
        # 负向奖励应轻微降低最大仓位，不低于0.05
        rm = RiskManager(config={"max_daily_loss": 0.1, "max_position_size": 0.1, "stop_loss_threshold": 0.05})
        before = rm.config.get("max_position_size")
        rm.learn_from_performance(-1.5)
        after = rm.config.get("max_position_size")
        self.assertLess(after, before)
        self.assertAlmostEqual(after, max(0.05, before * 0.99), places=6)

    def test_learn_from_performance_by_trader_id_good(self):
        # 设置交易员历史表现（优秀）
        trader_id = "T_GOOD"
        self.risk_manager.trader_performance[trader_id] = {"sharpe_ratio": 1.8, "max_drawdown": 0.08, "win_rate": 0.60}
        self.risk_manager.risk_budget[trader_id] = 0.10
        self.risk_manager.learn_from_performance(trader_id)
        # 表现优秀，预算应增加到 0.105
        self.assertIn(trader_id, self.risk_manager.risk_budget)
        self.assertAlmostEqual(self.risk_manager.risk_budget[trader_id], 0.105, places=6)

    def test_learn_from_performance_by_trader_id_bad(self):
        # 设置交易员历史表现（不佳）
        trader_id = "T_BAD"
        self.risk_manager.trader_performance[trader_id] = {"sharpe_ratio": 0.3, "max_drawdown": 0.25, "win_rate": 0.40}
        self.risk_manager.risk_budget[trader_id] = 0.10
        self.risk_manager.learn_from_performance(trader_id)
        # 表现不佳，预算应降低到 0.09
        self.assertIn(trader_id, self.risk_manager.risk_budget)
        self.assertAlmostEqual(self.risk_manager.risk_budget[trader_id], 0.09, places=6)

    def test_adjust_risk_parameters_based_on_market_regime_trend_up(self):
        # 测试牛市状态下的风险参数调整
        rm = RiskManager(config={"max_daily_loss": 0.1, "max_position_size": 0.1, "stop_loss_threshold": 0.05})
        rm.original_risk_params = rm.config.copy()
        rm.adjust_risk_parameters_based_on_market_regime("trend_up")
        
        # 牛市应适当放松风险参数
        self.assertGreater(rm.config["max_position_size"], rm.original_risk_params["max_position_size"])
        self.assertGreater(rm.config["stop_loss_threshold"], rm.original_risk_params["stop_loss_threshold"])
        self.assertGreater(rm.config["max_daily_loss"], rm.original_risk_params["max_daily_loss"])

    def test_adjust_risk_parameters_based_on_market_regime_trend_down(self):
        # 测试熊市状态下的风险参数调整
        rm = RiskManager(config={"max_daily_loss": 0.1, "max_position_size": 0.1, "stop_loss_threshold": 0.05})
        rm.original_risk_params = rm.config.copy()
        rm.adjust_risk_parameters_based_on_market_regime("trend_down")
        
        # 熊市应收紧风险参数
        self.assertLess(rm.config["max_position_size"], rm.original_risk_params["max_position_size"])
        self.assertLess(rm.config["stop_loss_threshold"], rm.original_risk_params["stop_loss_threshold"])
        self.assertLess(rm.config["max_daily_loss"], rm.original_risk_params["max_daily_loss"])

    def test_adjust_risk_parameters_based_on_market_regime_volatile(self):
        # 测试震荡市状态下的风险参数调整
        rm = RiskManager(config={"max_daily_loss": 0.1, "max_position_size": 0.1, "stop_loss_threshold": 0.05})
        rm.original_risk_params = rm.config.copy()
        rm.adjust_risk_parameters_based_on_market_regime("volatile")
        
        # 震荡市应显著收紧风险参数
        self.assertAlmostEqual(rm.config["max_position_size"], rm.original_risk_params["max_position_size"] * 0.7)
        self.assertAlmostEqual(rm.config["stop_loss_threshold"], rm.original_risk_params["stop_loss_threshold"] * 0.8)
        self.assertAlmostEqual(rm.config["max_daily_loss"], rm.original_risk_params["max_daily_loss"] * 0.8)

    def test_adjust_risk_parameters_based_on_market_regime_range_bound(self):
        # 测试盘整市状态下的风险参数调整
        rm = RiskManager(config={"max_daily_loss": 0.1, "max_position_size": 0.1, "stop_loss_threshold": 0.05})
        rm.original_risk_params = rm.config.copy()
        rm.adjust_risk_parameters_based_on_market_regime("range_bound")
        
        # 盘整市应适度收紧风险参数
        self.assertLess(rm.config["max_position_size"], rm.original_risk_params["max_position_size"])
        self.assertLess(rm.config["stop_loss_threshold"], rm.original_risk_params["stop_loss_threshold"])
        self.assertLess(rm.config["max_daily_loss"], rm.original_risk_params["max_daily_loss"])

    def test_adjust_risk_parameters_based_on_market_regime_unknown(self):
        # 测试未知市场状态下的风险参数调整
        rm = RiskManager(config={"max_daily_loss": 0.1, "max_position_size": 0.1, "stop_loss_threshold": 0.05})
        rm.original_risk_params = rm.config.copy()
        rm.adjust_risk_parameters_based_on_market_regime("unknown")
        
        # 未知状态应保持原始风险参数不变
        self.assertEqual(rm.config["max_position_size"], rm.original_risk_params["max_position_size"])
        self.assertEqual(rm.config["stop_loss_threshold"], rm.original_risk_params["stop_loss_threshold"])
        self.assertEqual(rm.config["max_daily_loss"], rm.original_risk_params["max_daily_loss"])


if __name__ == "__main__":
    unittest.main()
