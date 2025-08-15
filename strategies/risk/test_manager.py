import json
import os
import unittest

from datetime import datetime

from strategies.risk.manager import RiskManager


class TestRiskManagerNewFeatures(unittest.TestCase):
    def setUp(self):
        # 初始化测试配置
        self.config = {
            "max_daily_loss": 0.1,  # 每日最大亏损比例调整为10%
            "max_position_size": 0.1,  # 单只股票最大仓位比例
            "liquidity_threshold": 1000000,  # 流动性阈值保持为100万，与代码默认值一致
            "stop_loss_threshold": 0.05,
        }
        # 创建风险管理器实例
        self.risk_manager = RiskManager(config=self.config)
        # 测试日志文件路径
        self.test_audit_log = "logs/test_governance_audit.log"
        # 确保测试日志文件不存在
        if os.path.exists(self.test_audit_log):
            os.remove(self.test_audit_log)
        # 临时修改审计日志路径
        from strategies.risk.manager import AUDIT_LOG_PATH as MANAGER_AUDIT_LOG_PATH

        self.original_audit_log_path = MANAGER_AUDIT_LOG_PATH
        # 修改模块级别的审计日志路径
        import strategies.risk.manager

        strategies.risk.manager.AUDIT_LOG_PATH = self.test_audit_log

    def tearDown(self):
        # 恢复原始审计日志路径
        import strategies.risk.manager

        strategies.risk.manager.AUDIT_LOG_PATH = getattr(self, "original_audit_log_path", "logs/governance_audit.log")
        # 清理测试日志文件
        if os.path.exists(self.test_audit_log):
            os.remove(self.test_audit_log)

    def test_perform_post_trade_risk_check_pass(self):
        # 测试通过的交易后风险检查
        # 构建测试数据
        trade = {
            "symbol": "AAPL",
            "quantity": 100,
            "price": 150.0,
            "side": "buy",
            "timestamp": datetime.now().isoformat(),
        }
        portfolio = {
            "total_value": 1000000,
            "positions": {"AAPL": 500},  # 约7.5% 的仓位 (500 * 150 = 75000), 远低于最大仓位限制
            "liquidity": {"AAPL": 2000000},  # 高于流动性阈值
            "daily_loss": 0.02,  # 2% 的亏损，低于每日最大亏损限制
        }

        # 执行风险检查
        passed, message = self.risk_manager.perform_post_trade_risk_check(trade, portfolio)

        # 验证结果
        self.assertTrue(passed)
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
            "positions": {"AAPL": 500},  # 约7.5% 的仓位 (500 * 150 = 75000), 远低于最大仓位限制
            "liquidity": {"AAPL": 2000000},
            "daily_loss": -0.12,  # 12% 的亏损，超过每日最大亏损限制（注意这里是负数）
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
            "positions": {"AAPL": 500},  # 约7.5% 的仓位, 远低于最大仓位限制
            "liquidity": {"AAPL": 500000},  # 低于流动性阈值（100万）
            "daily_loss": 0.02,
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


if __name__ == "__main__":
    unittest.main()
