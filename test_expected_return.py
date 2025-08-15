import logging
import os
import sys
import unittest

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# 添加当前目录到Python路径
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# 导入RiskManager
from strategies.risk_manager_strategy import RiskManager


class TestRiskManagerExpectedReturn(unittest.TestCase):
    def setUp(self):
        # 创建测试配置
        self.config = {
            "base_max_drawdown": 0.1,
            "base_max_position_size": 0.3,
            "base_daily_loss_limit": 0.05,
            "base_stop_loss_ratio": 0.05,
            "base_take_profit_ratio": 0.1,
            "risk_per_trade": 0.02,
            "volatility_adjustment_factor": 0.5,
            "risk_budget": 0.02,
            "var_confidence_level": 0.95,
            "expected_return_adjustment": 0.1,
            "rl_learning_rate": 0.001,
            "rl_update_frequency": 100,
        }

        # 初始化风险管理器
        self.risk_manager = RiskManager(self.config)

        # 设置市场波动性
        self.risk_manager.market_volatility = 0.1

        # 测试资产和基础预期收益
        self.asset = "stock1"
        self.base_return = 0.1

    def test_set_expected_return_basic(self):
        """测试基本的预期收益设置功能"""
        # 调用方法设置预期收益
        adjusted_return = self.risk_manager.set_expected_return(self.asset, self.base_return)

        # 验证返回值
        expected_adjusted_return = self.base_return * (
            1 + self.risk_manager.market_volatility * self.config["expected_return_adjustment"]
        )
        self.assertAlmostEqual(adjusted_return, expected_adjusted_return, places=6)

        # 验证字典中的值
        self.assertIn(self.asset, self.risk_manager.expected_returns)
        self.assertAlmostEqual(self.risk_manager.expected_returns[self.asset], expected_adjusted_return, places=6)

        logger.info(f"测试基本功能通过: 调整后收益={adjusted_return:.6f}")

    def test_set_expected_return_missing_config(self):
        """测试缺少配置参数的情况"""
        # 创建缺少配置的风险管理器
        incomplete_config = self.config.copy()
        del incomplete_config["expected_return_adjustment"]
        incomplete_risk_manager = RiskManager(incomplete_config)
        incomplete_risk_manager.market_volatility = 0.1

        # 调用方法，预期返回None
        adjusted_return = incomplete_risk_manager.set_expected_return(self.asset, self.base_return)

        # 验证返回值
        self.assertIsNone(adjusted_return)

        # 验证字典中没有该资产
        self.assertNotIn(self.asset, incomplete_risk_manager.expected_returns)

        logger.info("测试缺少配置参数通过: 正确返回None")

    def test_set_expected_return_market_volatility(self):
        """测试市场波动性对预期收益的影响"""
        # 设置不同的市场波动性
        test_volatilities = [0.05, 0.1, 0.2]

        for volatility in test_volatilities:
            self.risk_manager.market_volatility = volatility

            # 调用方法设置预期收益
            adjusted_return = self.risk_manager.set_expected_return(self.asset, self.base_return)

            # 验证返回值
            expected_adjusted_return = self.base_return * (1 + volatility * self.config["expected_return_adjustment"])
            self.assertAlmostEqual(adjusted_return, expected_adjusted_return, places=6)

            logger.info(f"测试市场波动性 {volatility} 通过: 调整后收益={adjusted_return:.6f}")

    def test_set_expected_return_adjustment_factor(self):
        """测试预期收益调整因子对结果的影响"""
        # 创建不同调整因子的配置
        test_factors = [0.05, 0.1, 0.2]

        for factor in test_factors:
            config = self.config.copy()
            config["expected_return_adjustment"] = factor
            risk_manager = RiskManager(config)
            risk_manager.market_volatility = 0.1

            # 调用方法设置预期收益
            adjusted_return = risk_manager.set_expected_return(self.asset, self.base_return)

            # 验证返回值
            expected_adjusted_return = self.base_return * (1 + 0.1 * factor)
            self.assertAlmostEqual(adjusted_return, expected_adjusted_return, places=6)

            logger.info(f"测试调整因子 {factor} 通过: 调整后收益={adjusted_return:.6f}")

    def test_set_expected_return_exception_handling(self):
        """测试异常处理"""
        # 测试无效的资产名称
        invalid_asset = ""
        adjusted_return = self.risk_manager.set_expected_return(invalid_asset, self.base_return)
        self.assertIsNone(adjusted_return)
        self.assertNotIn(invalid_asset, self.risk_manager.expected_returns)

        # 测试无效的预期收益率
        invalid_return = -1.0  # 负数
        adjusted_return = self.risk_manager.set_expected_return(self.asset, invalid_return)
        # 这里假设RiskManager会处理负数预期收益，根据实际实现可能需要调整断言

        logger.info("测试异常处理通过")


# 运行测试
if __name__ == "__main__":
    unittest.main()
