import json
import os
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

from config import get_config
from core.strategies.base_strategy import BaseStrategy
from trad_data.data_cache import DataCache


class MockStrategy(BaseStrategy):
    """用于测试的具体策略实现"""

    def __init__(self, strategy_id: str, config: dict):
        super().__init__(config)
        self.strategy_id = strategy_id

    def generate_signals(
        self, timestamp: datetime, market_snapshot: dict, market_data: any
    ) -> dict:
        return {"AAPL": 0.5}  # 返回一个简单的固定信号


class TestStrategyGenerationIntegration(unittest.TestCase):
    def setUp(self):
        """Set up for integration test."""
        self.config_path = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__), "..", "..", "config", "integration_test_config.json"
            )
        )
        self.registry_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "config", "strategy_registry.json")
        )

        # Clean up previous test runs
        if os.path.exists(self.registry_path):
            os.remove(self.registry_path)
        if os.path.exists("hpo_integration_test.db"):
            os.remove("hpo_integration_test.db")

        # Reset singletons for true test isolation
        # ConfigManager.reset_for_testing()  # 注释掉ConfigManager相关代码
        DataCache.reset_instance()

        # Load test config directly into the singleton
        # ConfigManager._initialized = True  # Prevent re-initialization

        # Mock AI Framework to return a predictable result
        self.ai_framework_patch = patch("strategies.AIEvolutionaryFramework")
        self.mock_ai_framework_class = self.ai_framework_patch.start()
        self.mock_ai_framework_instance = MagicMock()
        self.mock_ai_framework_instance.run_evolutionary_cycle.return_value = (
            self._get_mock_ai_report()
        )
        self.mock_ai_framework_class.return_value = self.mock_ai_framework_instance

        # Mock HyperparameterOptimizer to avoid dependency on actual config files
        self.hpo_patch = patch("services.strategy_generation_service.HyperparameterOptimizer")
        self.mock_hpo_class = self.hpo_patch.start()
        self.mock_hpo_instance = MagicMock()
        self.mock_hpo_instance.run_optimization.return_value = (
            {"window": 20, "ma_type": "SMA"},
            1.8,
        )
        self.mock_hpo_class.return_value = self.mock_hpo_instance

    def tearDown(self):
        """Tear down after tests."""
        self.ai_framework_patch.stop()
        self.hpo_patch.stop()
        # ConfigManager已废弃，不再重置
        # ConfigManager.reset_for_testing()  # Reset after test
        DataCache.reset_instance()  # Ensure clean state for next tests

        # Clean up registry file
        if os.path.exists(self.registry_path):
            os.remove(self.registry_path)
        if os.path.exists("hpo_integration_test.db"):
            os.remove("hpo_integration_test.db")

    def _load_test_config(self):
        """Loads the test configuration file."""
        with open(self.config_path) as f:
            return json.load(f)

    def _get_mock_ai_report(self):
        """Returns a mock AI report with the correct structure."""
        return {
            "best_individual": {
                "id": "base_strategy_variant_1",
                "class": "MovingAverageTrader",
                "params": {"window": 20, "ma_type": "SMA"},
                "performance": {"sharpe": 1.8, "return": 0.12},
            },
        }

    def test_run_generation_cycle_and_promote_challenger(self):
        """Full integration test for the strategy generation and promotion process."""
        # 1. Initialize services
        from services.strategy_generation_service import StrategyGenerationService
        from strategies.strategy_manager import StrategyManager

        config_data = self._load_test_config()
        config = get_config()
        # 注意：新配置系统不支持动态更新，需要重新设计测试
        strategy_manager = StrategyManager(config, DataCache())

        # 创建一个模拟的config_manager对象，具有get_config方法
        class MockConfigManager:
            def get_config(self):
                return config

        mock_config_manager = MockConfigManager()
        generation_service = StrategyGenerationService(mock_config_manager, strategy_manager)

        # We use a real StrategyManager but mock the loading to avoid filesystem dependencies
        # This mock ensures that when a challenger is added, we don't need the actual strategy file
        mock_strategy = MockStrategy(
            strategy_id="mock_id", config=config_data["strategies"]["base_strategy"]
        )

        # We mock _load_single_strategy which is called by add_challenger
        def mock_load_strategy(strategy_id, config):
            mock_strategy.config = config
            return mock_strategy

        strategy_manager._load_single_strategy = MagicMock(side_effect=mock_load_strategy)

        # Replace the AI framework with our mock after initialization
        generation_service.ai_framework = self.mock_ai_framework_instance

        # 2. Run the generation cycle with required arguments
        report = generation_service.run_generation_cycle(
            strategy_config_name="base_strategy", evo_generations=5, hpo_trials_per_individual=10
        )

        # 2.1. Verify that run_generation_cycle returns a non-None report
        self.assertIsNotNone(report, "run_generation_cycle should return a non-None report")
        self.assertIsInstance(report, dict, "Report should be a dictionary")

        # 验证报告包含预期字段（根据实际返回的字段调整）
        self.assertIn("best_individual", report, "Report should contain best_individual")

        # 验证最佳个体信息
        best_individual = report["best_individual"]
        self.assertIn("id", best_individual, "Best individual should have an id")
        self.assertIn(
            "performance", best_individual, "Best individual should have performance metrics"
        )

        # 3. Verify the results
        self.assertTrue(os.path.exists(self.registry_path))
        with open(self.registry_path) as f:
            registry = json.load(f)
            self.assertIn("challengers", registry)
            self.assertEqual(len(registry["challengers"]), 1)
            challenger_config = registry["challengers"][0]
            self.assertEqual(challenger_config["id"], "base_strategy_variant_1")
            self.assertEqual(challenger_config["class"], "MovingAverageTrader")
            self.assertEqual(challenger_config["parameters"]["window"], 20)

        # Verify that the StrategyManager now has the challenger loaded
        self.assertIn("base_strategy_variant_1", strategy_manager.get_challenger_configs())
