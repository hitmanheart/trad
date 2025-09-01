import json
import unittest

from unittest.mock import MagicMock, patch

from autogen.autogen_service import AutogenService, TraderType
from autogen.generator import StrategyGenerator
from autogen.search_space import (
    IndicatorSpace,
    ParameterSpace,
    StrategySearchSpace,
)
from core.data.structures import GeneratedStrategy


class SerialExecutor:
    """A mock executor that runs tasks serially in the same process."""

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        pass

    def submit(self, fn, *args, **kwargs):
        from concurrent.futures import Future

        future = Future()
        try:
            result = fn(*args, **kwargs)
            future.set_result(result)
        except Exception as e:
            future.set_exception(e)
        return future


class TestAutogenServiceIntegration(unittest.TestCase):
    def setUp(self):
        """测试前置准备，创建所有依赖的模拟对象。"""
        self.evaluator_patcher = patch("autogen.autogen_service.StrategyEvaluator")
        self.mock_evaluator_class = self.evaluator_patcher.start()
        self.mock_strategy_evaluator = self.mock_evaluator_class.return_value

        self.mock_market_data_provider = MagicMock()
        self.mock_strategy_manager = MagicMock()
        self.mock_monitor = MagicMock()
        self.mock_backtesting_engine = MagicMock()

        # 设置 StrategyGenerator 的模拟
        self.mock_search_space = StrategySearchSpace(
            entry_signals=[
                IndicatorSpace(
                    name="SMA",
                    indicator_class="indicators.sma.SMA",
                    parameters=[ParameterSpace(name="period", param_type="int", range=[10, 20, 30])],
                ),
                IndicatorSpace(
                    name="RSI",
                    indicator_class="indicators.rsi.RSI",
                    parameters=[ParameterSpace(name="period", param_type="int", range=[14, 28])],
                ),
            ],
            exit_signals=[],
            stop_loss_rules=[],
            take_profit_rules=[],
        )
        self.mock_generator = StrategyGenerator(self.mock_search_space)

        # 实例化 AutogenService
        self.autogen_service = AutogenService(
            backtesting_engine=self.mock_backtesting_engine,
            strategy_manager=self.mock_strategy_manager,
            market_data_provider=self.mock_market_data_provider,
        )
        # 手动替换内部创建的实例为模拟对象
        self.autogen_service.monitor = self.mock_monitor
        self.autogen_service.evaluator = self.mock_strategy_evaluator
        self.autogen_service.generator = self.mock_generator
        self.autogen_service.search_space = self.mock_search_space

    def tearDown(self):
        self.evaluator_patcher.stop()

    def _create_mock_strategy(self, name, params):
        """辅助函数：创建一个真实的 GeneratedStrategy 对象，而不是模拟对象。"""
        strategy_content = {
            "class": "autogen.generated_strategy.GeneratedStrategy",
            "symbols": ["AAPL"],  # Symbols are now hardcoded in generator
            "params": params,
        }

        # 创建一个真实的 GeneratedStrategy 实例
        strategy = GeneratedStrategy(
            strategy_id=name,
            content=json.dumps(strategy_content),
            parameters=params,
            env_affinity={},
        )

        # 仅在需要时模拟 to_dict 方法，用于最后的断言
        strategy.to_dict = MagicMock(return_value=strategy_content)
        return strategy

    def _setup_mock_evaluations(self):
        """辅助函数：设置模拟评估器的返回值。"""

        def mock_evaluate(strategy_config, *args, **kwargs):
            """side_effect for strategy evaluation."""
            # 模拟评估结果，让适应度与某个参数值相关
            params = strategy_config.parameters
            param_value = 10  # default
            if params and params.get("indicators"):
                param_value = params["indicators"][0].get("period", 10)

            fitness = float(param_value) / 30.0  # Max period is 30
            return {
                "trader_fitness": {
                    TraderType.TREND.value: fitness,
                    TraderType.OPPORTUNISTIC.value: 1.0 - fitness,
                    TraderType.CONSERVATIVE.value: 0.5,
                    TraderType.EXPLORER.value: 0.42,  # Use a fixed value instead of np.random.rand()
                },
                "general_performance": {
                    "sharpe_ratio": fitness * 1.5,
                    "total_return": fitness * 0.1,
                },
            }

        self.mock_strategy_evaluator.evaluate.side_effect = mock_evaluate

    def _setup_mock_market_data(self):
        """辅助函数：设置模拟市场数据提供者的返回值。"""
        self.mock_market_data_provider.get_market_env_history.return_value = {"env": "stable"}
        self.mock_market_data_provider.get_all_data.return_value = {"prices": [100, 101, 102]}

    def test_run_evolution_end_to_end(self):
        """测试 run_evolution 的端到端流程。"""
        with patch("autogen.generator.StrategyGenerator.generate") as mock_generate, patch(
            "autogen.autogen_service.ProcessPoolExecutor", new=SerialExecutor
        ):
            # 1. 准备模拟数据和行为
            self._setup_mock_market_data()
            self._setup_mock_evaluations()

            # 模拟策略生成
            def mock_generate_side_effect(strategy_id):
                """side_effect for strategy generation."""
                import secrets

                indicators_config = [
                    {"name": "SMA", "id": "sma_0", "period": secrets.choice([10, 20, 30])},
                    {"name": "RSI", "id": "rsi_0", "period": secrets.choice([14, 28])},
                ]
                params = {
                    "indicators": indicators_config,
                    "buy_logic": {"operator": "AND", "conditions": [("sma_0", ">", "rsi_0"), ("rsi_0", "<", 30)]},
                    "sell_logic": {"operator": "AND", "conditions": [("sma_0", "<", "rsi_0"), ("rsi_0", ">", 70)]},
                }
                return self._create_mock_strategy(strategy_id, params)

            mock_generate.side_effect = mock_generate_side_effect

            # 模拟监察官的行为
            self.mock_monitor.diagnose.return_value = []  # 初始无诊断
            self.mock_monitor.recommend_interventions.return_value = []

            # 2. 执行进化
            best_strategies = self.autogen_service.run_evolution(
                generations=2,
                population_size=10,
                top_k=3,
            )

            # 3. 验证结果
            # 验证进化运行的基本调用
            self.assertTrue(self.mock_market_data_provider.get_market_env_history.called)
            self.assertEqual(self.mock_strategy_evaluator.evaluate.call_count, 2 * 10 * 4)  # 2代 * 10种群 * 4部落

            # 验证监察官被调用
            self.assertEqual(self.mock_monitor.observe.call_count, 2)
            self.assertEqual(self.mock_monitor.diagnose.call_count, 2)

            # 验证是否为每个部落都产生了最佳策略
            self.assertIn(TraderType.TREND, best_strategies)
            self.assertIn(TraderType.OPPORTUNISTIC, best_strategies)
            self.assertEqual(len(best_strategies[TraderType.TREND]), 3)

            # 验证最佳策略的结构是否正确 (策略对象, 评估结果)
            best_one = best_strategies[TraderType.TREND][0]
            self.assertIsInstance(best_one, tuple)
            self.assertIsInstance(best_one[0], GeneratedStrategy)
            self.assertIsInstance(best_one[1], dict)
            self.assertIn("trader_fitness", best_one[1])

            # 验证注册最佳策略的功能
            self.autogen_service.register_best_strategy_as_challenger(TraderType.TREND)
            self.mock_strategy_manager.add_challenger_strategy.assert_called_once()
            # 验证调用时的参数
            call_args = self.mock_strategy_manager.add_challenger_strategy.call_args
            self.assertIsInstance(call_args[1]["parameters"], dict)

    @patch("autogen.persistence.result_persistence.ResultPersistence.save_generation_results")
    def test_persistence_is_called(self, mock_save_results):
        """测试在进化过程中是否调用了持久化逻辑。"""
        # 1. 准备模拟数据和行为
        self._setup_mock_market_data()
        self._setup_mock_evaluations()

        # 模拟策略生成
        def mock_generate_side_effect(strategy_id):
            params = {
                "indicators": [{"name": "SMA", "id": "sma_0", "period": 20}],
                "buy_logic": {"operator": "AND", "conditions": [("sma_0", ">", 100)]},
                "sell_logic": {"operator": "AND", "conditions": [("sma_0", "<", 100)]},
            }
            return self._create_mock_strategy(strategy_id, params)

        with patch("autogen.generator.StrategyGenerator.generate", side_effect=mock_generate_side_effect), patch(
            "autogen.autogen_service.ProcessPoolExecutor", new=SerialExecutor
        ):
            # 2. 执行进化
            self.autogen_service.run_evolution(
                generations=3,
                population_size=5,
                top_k=2,
            )

        # 3. 验证持久化方法是否被调用
        self.assertEqual(mock_save_results.call_count, 3)  # 应该等于代数


if __name__ == "__main__":
    unittest.main()
