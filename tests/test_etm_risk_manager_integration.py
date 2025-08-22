import unittest

from unittest.mock import Mock, patch

from strategies.env_threshold_mapper import EnvironmentThresholdMapper
from strategies.risk.risk_manager import RiskManager


class TestETMRiskManagerIntegration(unittest.TestCase):
    """环境-阈值映射(ETM)层与风险管理器集成测试"""

    def setUp(self):
        """初始化测试环境"""
        # 创建模拟对象
        self.mock_risk_manager = Mock(spec=RiskManager)
        self.mock_market_env_judge = Mock()
        self.mock_evaluator = Mock()

        # 配置模拟对象的返回值
        self.mock_risk_manager.config = {
            "var_max": 0.05,
            "cvar_max": 0.07,
            "single_name_max": 0.10,
            "volatility_target": 0.15,
        }

        self.mock_risk_manager.get_risk_report.return_value = {
            "risk_parameters": {
                "volatility_target": 0.12,
                "var_max": 0.04,
                "cvar_max": 0.06,
            },
            "trader_performance": {
                "trader1": {"max_drawdown": 0.15}
            },
        }

        self.mock_market_env_judge.get_current_regime.return_value = "bull"

        self.mock_evaluator.get_market_metrics.return_value = {
            "market_vol": 0.10,
            "market_trend": 0.8,
            "liquidity": 0.75,
            "volatility_skew": 0.6,
        }

        self.mock_evaluator.get_sector_metrics.return_value = {
            "tech": {"relative_strength": 0.85, "trend_persistence": 0.6, "breadth": 0.7},
            "finance": {"relative_strength": 0.6, "trend_persistence": 0.4, "breadth": 0.5},
        }

        # 创建ETM实例
        self.etm = EnvironmentThresholdMapper(
            risk_manager=self.mock_risk_manager,
            market_env_judge=self.mock_market_env_judge,
            evaluator=self.mock_evaluator,
            var_scaler_bounds=(0.70, 1.15),
            single_name_scaler_bounds=(0.80, 1.20),
            strong_sector_boost=0.20,
            smoothing_window=5,
        )

    def test_initialization(self):
        """测试ETM层初始化"""
        self.assertIsInstance(self.etm, EnvironmentThresholdMapper)
        self.assertTrue(self.etm.enabled)
        self.assertEqual(self.etm.var_scaler_bounds, (0.70, 1.15))
        self.assertEqual(self.etm.single_name_scaler_bounds, (0.80, 1.20))
        self.assertEqual(self.etm.strong_sector_boost, 0.20)
        self.assertEqual(self.etm.smoothing_window, 5)

    def test_get_adjusted_thresholds(self):
        """测试获取调整后的风险阈值"""
        # 禁用模型拟合，使用简单的模拟来测试流程
        with patch.object(self.etm, "_generate_scaling_factors") as mock_generate:
            mock_generate.return_value = (1.1, 1.2)
            adjusted_thresholds = self.etm.get_adjusted_thresholds()

        # 验证结果
        expected_thresholds = {
            "var_max": 0.05 * 1.1,
            "cvar_max": 0.07 * 1.1,
            "single_name_max": 0.10 * 1.2,
            "volatility_target": 0.15 * 1.1,
        }

        self.assertEqual(adjusted_thresholds, expected_thresholds)


    def test_get_sector_boosts(self):
        """测试获取板块加成系数"""
        sector_boosts = self.etm.get_sector_boosts()

        # 验证结果 - tech板块应该获得加成，finance板块不应获得加成
        self.assertEqual(sector_boosts["tech"], 1.2)
        self.assertEqual(sector_boosts["finance"], 1.0)
        self.mock_evaluator.get_sector_metrics.assert_called_once()

    def test_toggle_enabled(self):
        """测试开关功能"""
        # 初始状态应该是启用的
        self.assertTrue(self.etm.enabled)

        # 测试禁用
        self.etm.toggle_enabled(False)
        self.assertFalse(self.etm.enabled)

        # 测试启用
        self.etm.toggle_enabled(True)
        self.assertTrue(self.etm.enabled)

    def test_integration_with_risk_manager(self):
        """测试ETM层与风险管理器的集成"""
        # 测试ETM层是否能正确获取风险管理器的阈值
        base_thresholds = self.mock_risk_manager.config
        self.assertEqual(base_thresholds["var_max"], 0.05)
        self.assertEqual(base_thresholds["single_name_max"], 0.10)

        # 测试调整后的阈值
        # 这里我们使用实际的_generate_scaling_factors方法，但它会使用模拟对象的返回值
        adjusted_thresholds = self.etm.get_adjusted_thresholds()

        # 验证调整后的阈值在合理范围内
        self.assertTrue(0.70 * 0.05 <= adjusted_thresholds["var_max"] <= 1.15 * 0.05)
        self.assertTrue(0.80 * 0.10 <= adjusted_thresholds["single_name_max"] <= 1.20 * 0.10)


if __name__ == "__main__":
    unittest.main()
