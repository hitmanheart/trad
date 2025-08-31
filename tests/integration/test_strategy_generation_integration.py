import json
import os
import unittest

from unittest.mock import MagicMock, patch

from config.config_manager import ConfigManager
from services.strategy_generation_service import StrategyGenerationService
from strategies.base_trader import BaseTrader
from strategies.strategy_manager import StrategyManager
from trad_data.data_cache import DataCache


class TestStrategyGenerationIntegration(unittest.TestCase):
    def setUp(self):
        """Set up for integration test."""
        self.config_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "config", "integration_test_config.json")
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
        ConfigManager.reset_for_testing()
        DataCache.reset_instance()

        # Load test config directly into the singleton
        test_config = self._load_test_config()
        ConfigManager.update_from_dict(test_config)
        ConfigManager._initialized = True  # Prevent re-initialization

        # Mock AI Framework to return a predictable result
        self.ai_framework_patch = patch("strategies.ai_traders.ai_evolutionary_framework.AIEvolutionaryFramework")
        self.mock_ai_framework_class = self.ai_framework_patch.start()
        self.mock_ai_framework_instance = MagicMock()
        # Corrected the method name to run_evolutionary_cycle
        self.mock_ai_framework_instance.run_evolutionary_cycle.return_value = self._get_mock_ai_report()
        self.mock_ai_framework_class.return_value = self.mock_ai_framework_instance

        # Mock HyperparameterOptimizer to avoid dependency on actual config files
        self.hpo_patch = patch("strategies.hyperparameter_optimizer.HyperparameterOptimizer")
        self.mock_hpo_class = self.hpo_patch.start()
        self.mock_hpo_instance = MagicMock()
        # Mock the run_optimization method to return predictable results
        self.mock_hpo_instance.run_optimization.return_value = ({"window": 20, "ma_type": "SMA"}, 1.8)
        self.mock_hpo_class.return_value = self.mock_hpo_instance

    def tearDown(self):
        """Tear down after tests."""
        self.ai_framework_patch.stop()
        self.hpo_patch.stop()
        ConfigManager.reset_for_testing()  # Reset after test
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
                "params": {"window": 20, "ma_type": "SMA"},
                "performance": {"sharpe": 1.8, "return": 0.12},
            }
        }

    def test_run_generation_cycle_and_promote_challenger(self):
        """Full integration test for the strategy generation and promotion process."""
        # 1. Initialize services
        config_manager = ConfigManager()

        # We use a real StrategyManager but mock the loading to avoid filesystem dependencies
        strategy_manager = StrategyManager(
            strategy_dir="strategies",
            config=config_manager.get_config(),
            data_cache=MagicMock(),
            load_strategies=False,  # Start with an empty manager
        )

        # This mock ensures that when a challenger is added, we don't need the actual strategy file
        # We mock _load_single_strategy which is called by add_challenger
        def mock_load_strategy(strategy_id, config):
            mock_strategy = MagicMock(spec=BaseTrader)
            mock_strategy.strategy_id = strategy_id
            mock_strategy.config = config
            return mock_strategy

        strategy_manager._load_single_strategy = MagicMock(side_effect=mock_load_strategy)

        generation_service = StrategyGenerationService(config_manager)
        generation_service.strategy_manager = strategy_manager  # Inject the real manager
        # Replace the AI framework with our mock after initialization
        generation_service.ai_framework = self.mock_ai_framework_instance

        # 2. Run the generation cycle with required arguments
        generation_service.run_generation_cycle(
            strategy_config_name="base_strategy",
            hpo_config_name="hpo_integration_test",
            evo_generations=2,
            hpo_trials_per_individual=5,
        )

        # 3. Verify the results
        challenger_id = "base_strategy_challenger_1"

        self.assertTrue(os.path.exists(self.registry_path))
        with open(self.registry_path) as f:
            registry = json.load(f)

        self.assertIn("strategies", registry)
        self.assertIn(challenger_id, registry["strategies"])
        challenger_config = registry["strategies"][challenger_id]
        self.assertEqual(challenger_config["role"], "challenger")
        self.assertEqual(challenger_config["class"], "BaseStrategy")
        self.assertEqual(challenger_config["parameters"]["window"], 20)

        # Verify that the StrategyManager now has the challenger loaded
        all_strategies = strategy_manager.get_all_strategies()
        challenger_strategies = [s for s in all_strategies.values() if s.config.get("role") == "challenger"]
        self.assertEqual(len(challenger_strategies), 1)
        loaded_challenger = challenger_strategies[0]
        self.assertEqual(loaded_challenger.strategy_id, challenger_id)


if __name__ == "__main__":
    unittest.main()
