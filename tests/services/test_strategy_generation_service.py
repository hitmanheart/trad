import os
import sys
import unittest

from unittest.mock import MagicMock, patch

# 添加项目根目录到Python路径
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from config.config_manager import ConfigManager
from services.strategy_generation_service import StrategyGenerationService


class TestStrategyGenerationService(unittest.TestCase):

    def setUp(self):
        """测试前的准备工作"""
        self.mock_config_manager = MagicMock(spec=ConfigManager)

        # 配置mock配置管理器返回值
        mock_config = {
            "strategies": {
                "test_strategy.json": {
                    "class": "test_strategy"
                }
            }
        }
        self.mock_config_manager.get_config.return_value = mock_config

        # Start patches to isolate the service under test
        self.patcher_backtest = patch('backtest.engine.backtest_engine.BacktestEngine')
        self.patcher_evaluator = patch('core.evaluation.ssot_evaluator.SSOTEvaluator')
        self.patcher_hpo = patch('strategies.hyperparameter_optimizer.HyperparameterOptimizer')
        self.patcher_evo = patch('strategies.evolutionary_optimizer.ParameterOptimizer')
        self.patcher_sm = patch('strategies.strategy_manager.StrategyManager')
        self.patcher_ai_framework = patch('strategies.ai_evolutionary_framework.AIEvolutionaryFramework')
        self.patcher_data_cache = patch('data.data_cache.DataCache')
        # 添加FeedbackAnalyzer和PerformanceAnalyzer的mock
        self.patcher_feedback = patch('core.evaluation.feedback_analyzer.FeedbackAnalyzer')
        self.patcher_performance = patch('core.performance_analyzer.PerformanceAnalyzer')
        self.patcher_reward = patch('strategies.evolutionary_optimizer.RewardMechanism')

        self.MockBacktestEngine = self.patcher_backtest.start()
        self.MockSSOTEvaluator = self.patcher_evaluator.start()
        self.MockHyperparameterOptimizer = self.patcher_hpo.start()
        self.MockEvolutionaryOptimizer = self.patcher_evo.start()
        self.mock_strategy_manager_class = self.patcher_sm.start()
        self.mock_ai_framework_class = self.patcher_ai_framework.start()
        self.mock_data_cache_class = self.patcher_data_cache.start()
        self.mock_feedback_class = self.patcher_feedback.start()
        self.mock_performance_class = self.patcher_performance.start()
        self.mock_reward_class = self.patcher_reward.start()

        # 配置DataCache mock返回值
        self.mock_data_cache_instance = self.mock_data_cache_class.return_value
        self.mock_data_cache_instance.get.return_value = None
        self.mock_data_cache_instance.set.return_value = None

        # 预先配置mock实例，确保在服务实例化时就能正确使用
        self.mock_strategy_manager_instance = self.mock_strategy_manager_class.return_value
        self.mock_ai_framework_instance = self.mock_ai_framework_class.return_value

        # 配置strategy_manager的get_all_strategies方法返回值
        self.mock_strategy_manager_instance.get_all_strategies.return_value = []

        # Now instantiate the service
        self.service = StrategyGenerationService(
            config_manager=self.mock_config_manager,
            strategy_manager=self.mock_strategy_manager_instance
        )

        # 替换service实例中的ai_framework和strategy_manager为我们的mock实例
        self.service.ai_framework = self.mock_ai_framework_instance
        self.service.strategy_manager = self.mock_strategy_manager_instance


    def tearDown(self):
        """清理所有的patches"""
        self.patcher_backtest.stop()
        self.patcher_evaluator.stop()
        self.patcher_hpo.stop()
        self.patcher_evo.stop()
        self.patcher_sm.stop()
        self.patcher_ai_framework.stop()
        self.patcher_data_cache.stop()
        self.patcher_feedback.stop()
        self.patcher_performance.stop()
        self.patcher_reward.stop()

    def test_run_generation_cycle_success(self):
        """测试策略生成周期成功执行"""
        # 模拟进化框架返回的报告
        mock_report = {
            "best_individual": {
                "id": "test_strategy_variant_1",
                "params": {"param1": 10, "param2": 20},
                "performance": {"sharpe": 1.5, "return": 0.1}
            }
        }
        self.mock_ai_framework_instance.run_evolutionary_cycle.return_value = mock_report

        # 配置strategy_manager的get_all_strategies返回值（模拟没有现有挑战者）
        self.mock_strategy_manager_instance.get_all_strategies.return_value = []

        # 运行生成周期
        self.service.run_generation_cycle(
            strategy_config_name="test_strategy.json",
            hpo_config_name="test_hpo.json",
            evo_generations=2,
            hpo_trials_per_individual=5
        )

        # 验证进化框架是否被正确调用
        self.mock_ai_framework_instance.run_evolutionary_cycle.assert_called_once_with(
            strategy_config_name="test_strategy.json",
            hpo_config_name="test_hpo.json",
            evo_generations=2,
            hpo_trials_per_individual=5
        )

        # 验证最佳策略是否被处理
        self.mock_strategy_manager_instance.add_challenger.assert_called_once()
        call_args = self.mock_strategy_manager_instance.add_challenger.call_args[1]
        self.assertEqual(call_args['strategy_id'], 'test_strategy_challenger_1')
        self.assertEqual(call_args['strategy_class'], 'test_strategy')
        self.assertEqual(call_args['parameters'], {"param1": 10, "param2": 20})
        self.assertEqual(call_args['performance_metrics'], {"sharpe": 1.5, "return": 0.1})

    def test_process_best_strategy_incomplete_report(self):
        """测试当报告不完整时，不应添加挑战者"""
        mock_report = {"best_individual": {"id": "test_strategy"}} # 缺少 params 和 performance

        # Directly call the method to test its logic
        self.service._process_best_strategy(mock_report, "test_strategy.json")

        # 由于报告不完整，add_challenger 不应该被调用
        self.mock_strategy_manager_instance.add_challenger.assert_not_called()

if __name__ == '__main__':
    unittest.main()
