import unittest

import pandas as pd

from strategies.rebalance_policy import RebalancePolicy


class TestRebalancePolicy(unittest.TestCase):
    def setUp(self):
        # 创建测试用的再平衡策略 - 使用正确的参数名
        self.rebalance_policy = RebalancePolicy(
            rebalance_frequency="daily",  # 每日再平衡
            risk_tolerance=0.5,  # 风险容忍度
            target_allocation={
                "stock": 0.6,
                "bond": 0.3,
                "cash": 0.1
            },
            max_deviation=0.05,  # 5%的最大偏离
        )

        # 创建测试用的投资组合 - 使用简单的格式匹配 RebalancePolicy 实现
        self.portfolio = {
            "stock": 60000,  # 股票价值
            "bond": 30000,   # 债券价值
            "cash": 10000,   # 现金价值
        }

        # 创建测试用的日期
        self.test_date = pd.Timestamp("2023-01-01")

    def test_check_rebalance_needed(self):
        # 测试是否需要再平衡
        # 1. 首次运行应该需要再平衡
        rebalance_needed = self.rebalance_policy.should_rebalance(self.test_date, self.portfolio)
        self.assertTrue(rebalance_needed)

        # 2. 设置上次再平衡日期后，短期内不应需要再平衡
        self.rebalance_policy.last_rebalance_date = self.test_date
        next_day = self.test_date + pd.Timedelta(days=1)
        rebalance_needed = self.rebalance_policy.should_rebalance(next_day, self.portfolio)
        self.assertTrue(rebalance_needed)  # daily frequency 应该需要再平衡

    def test_adjust_for_rebalance(self):
        # 测试再平衡调整
        # 创建偏离目标配置的投资组合
        skewed_portfolio = {
            "stock": 80000,  # 偏高
            "bond": 15000,   # 偏低
            "cash": 5000,    # 偏低
        }

        adjustments = self.rebalance_policy.calculate_rebalance(skewed_portfolio, "normal")

        # 检查调整是否合理
        self.assertIsInstance(adjustments, dict)

        # 股票应该减持
        if "stock" in adjustments:
            self.assertLess(adjustments["stock"], 0)

        # 债券和现金应该增持
        if "bond" in adjustments:
            self.assertGreater(adjustments["bond"], 0)
        if "cash" in adjustments:
            self.assertGreater(adjustments["cash"], 0)

    def test_apply_market_environment_adjustment(self):
        # 测试市场环境调整
        # 牛市调整
        bull_target = self.rebalance_policy._adjust_target_for_market_env("bull")
        self.assertGreater(bull_target["stock"], self.rebalance_policy.target_allocation["stock"])

        # 熊市调整
        bear_target = self.rebalance_policy._adjust_target_for_market_env("bear")
        self.assertLess(bear_target["stock"], self.rebalance_policy.target_allocation["stock"])

        # 波动市场调整
        volatile_target = self.rebalance_policy._adjust_target_for_market_env("volatile")
        self.assertGreater(volatile_target["cash"], self.rebalance_policy.target_allocation["cash"])

    def test_validate_rebalance_signals(self):
        # 测试再平衡信号验证 - 测试风险容忍度更新
        old_risk_tolerance = self.rebalance_policy.risk_tolerance

        # 测试有效的风险容忍度更新
        self.rebalance_policy.update_risk_tolerance(0.8)
        self.assertEqual(self.rebalance_policy.risk_tolerance, 0.8)

        # 测试无效的风险容忍度更新
        self.rebalance_policy.update_risk_tolerance(1.5)  # 超出范围
        self.assertEqual(self.rebalance_policy.risk_tolerance, 0.8)  # 应该保持不变

        # 测试目标配置更新
        new_target = {"stock": 0.7, "bond": 0.2, "cash": 0.1}
        self.rebalance_policy.update_target_allocation(new_target)
        self.assertEqual(self.rebalance_policy.target_allocation, new_target)


if __name__ == "__main__":
    unittest.main()
