"""
奖励系统端到端集成测试

测试奖励函数抽象层与现有系统的完整集成，
验证从数据输入到奖励计算输出的完整流程。
"""

import tempfile
from unittest.mock import Mock

import numpy as np
import pytest

from contracts.reward_function_contracts import (
    RewardCalculationContext,
    RewardFunctionType,
    RewardResult,
)
from core.enums import TraderType
from core.evaluation import (
    EnhancedRewardMechanism,
    RewardFunctionFactory,
    RewardFunctionRegistry,
    SharpeRatioReward,
)
from strategies.training_evaluator_selector import TrainingEvaluatorSelector
from strategies.training_manager import TrainingManager


class TestRewardSystemE2EIntegration:
    """奖励系统端到端集成测试"""

    @pytest.fixture
    def setup_test_environment(self):
        """设置测试环境"""
        # 创建临时目录
        self.temp_dir = tempfile.mkdtemp()

        # 模拟训练管理器
        self.mock_training_manager = Mock(spec=TrainingManager)
        self.mock_training_manager.models_path = self.temp_dir
        self.mock_training_manager.data_loader = Mock()
        self.mock_training_manager.stock_pool_manager = Mock()
        self.mock_training_manager.market_judge = Mock()
        self.mock_training_manager.traders = {
            "stable_trader": Mock(),
            "trend_trader": Mock(),
            "opportunistic_trader": Mock(),
        }

        # 设置股票池
        self.mock_training_manager.stock_pool_manager.get_stock_pool.return_value = [
            "AAPL",
            "GOOGL",
            "MSFT",
            "TSLA",
            "AMZN",
        ]

        yield

        # 清理临时目录
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_complete_reward_system_workflow(self, setup_test_environment):
        """测试完整的奖励系统工作流程"""
        # 1. 创建奖励函数工厂
        factory = RewardFunctionFactory()

        # 2. 创建奖励函数注册表
        registry = RewardFunctionRegistry()

        # 3. 为不同交易者类型创建奖励函数
        trader_types = [TraderType.STABLE, TraderType.TREND, TraderType.OPPORTUNISTIC]

        for trader_type in trader_types:
            reward_functions = factory.create_trader_type_rewards(trader_type)

            for reward_func in reward_functions:
                registry.register(f"{trader_type.name}_{reward_func.config.name}", reward_func)

        # 4. 创建增强版奖励机制
        enhanced_mechanism = EnhancedRewardMechanism()

        # 5. 注册奖励函数到机制中
        for func_name in registry.list_functions():
            reward_func = registry.get_function(func_name)
            enhanced_mechanism.register_reward_function(reward_func)

        # 6. 创建测试数据
        test_context = RewardCalculationContext(
            returns=[0.05, 0.03, -0.02, 0.08, 0.01, 0.06, -0.01, 0.04],
            prices=[100, 105, 108, 106, 114, 115, 122, 121, 126],
            volumes=[1000, 1100, 900, 1200, 1050, 980, 1020, 1080, 950],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={"symbol": "AAPL", "period": "2024-01"},
        )

        # 7. 计算奖励
        total_reward = enhanced_mechanism.calculate_total_reward(
            {
                "returns": test_context.returns,
                "prices": test_context.prices,
                "volumes": test_context.volumes,
                "trader_type": test_context.trader_type,
                "risk_free_rate": test_context.risk_free_rate,
            }
        )

        # 8. 验证结果
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

        # 9. 验证奖励分解
        reward_breakdown = enhanced_mechanism.get_reward_breakdown(
            {
                "returns": test_context.returns,
                "prices": test_context.prices,
                "volumes": test_context.volumes,
                "trader_type": test_context.trader_type,
                "risk_free_rate": test_context.risk_free_rate,
            }
        )

        assert isinstance(reward_breakdown, dict)
        assert len(reward_breakdown) > 0

        # 验证每个组件都是有效的数值
        for component_name, component_value in reward_breakdown.items():
            assert isinstance(component_name, str)
            assert isinstance(component_value, int | float)
            assert not np.isnan(component_value)
            assert not np.isinf(component_value)

    def test_training_evaluator_selector_integration(self, setup_test_environment):
        """测试与TrainingEvaluatorSelector的集成"""
        # 创建TrainingEvaluatorSelector实例
        selector = TrainingEvaluatorSelector(self.mock_training_manager)

        # 验证使用了增强版奖励机制
        assert hasattr(selector, "reward_mechanism")
        assert selector.reward_mechanism is not None

        # 模拟评估数据
        mock_evaluation_data = {
            "stable_trader": {
                "returns": [0.05, 0.03, -0.02, 0.08, 0.01],
                "total_return": 0.15,
                "sharpe_ratio": 1.2,
                "max_drawdown": -0.05,
                "win_rate": 0.8,
                "profit_factor": 2.5,
            },
            "trend_trader": {
                "returns": [0.08, -0.01, 0.12, -0.03, 0.06],
                "total_return": 0.22,
                "sharpe_ratio": 1.5,
                "max_drawdown": -0.08,
                "win_rate": 0.6,
                "profit_factor": 3.2,
            },
            "opportunistic_trader": {
                "returns": [0.15, -0.05, 0.20, -0.08, 0.12],
                "total_return": 0.34,
                "sharpe_ratio": 1.8,
                "max_drawdown": -0.12,
                "win_rate": 0.6,
                "profit_factor": 2.8,
            },
        }

        # 测试模型选择
        best_models = selector.select_best_models(mock_evaluation_data)

        # 验证选择结果
        assert isinstance(best_models, dict)
        if best_models:  # 如果有结果
            assert "overall" in best_models
            assert "performance" in best_models
            assert "ranking" in best_models

            # 验证排名是按得分降序排列的
            ranking = best_models["ranking"]
            scores = list(ranking.values())
            assert scores == sorted(scores, reverse=True)

    def test_multi_trader_type_reward_calculation(self, setup_test_environment):
        """测试多交易者类型的奖励计算"""
        factory = RewardFunctionFactory()
        EnhancedRewardMechanism()

        # 为每种交易者类型创建专门的奖励函数

        # 测试数据集
        test_scenarios = {
            TraderType.STABLE: {
                "returns": [0.02, 0.03, 0.01, 0.02, 0.03, 0.02, 0.01],  # 低波动
                "expected_preference": "stable_performance",
            },
            TraderType.TREND: {
                "returns": [0.05, 0.08, 0.06, 0.07, 0.09, 0.05, 0.06],  # 趋势性
                "expected_preference": "trend_following",
            },
            TraderType.OPPORTUNISTIC: {
                "returns": [0.15, -0.05, 0.20, -0.08, 0.25, -0.03, 0.18],  # 高波动
                "expected_preference": "high_volatility",
            },
        }

        results = {}

        for trader_type, scenario in test_scenarios.items():
            # 创建该交易者类型的奖励函数
            reward_functions = factory.create_trader_type_rewards(trader_type)

            # 创建专用的奖励机制
            type_specific_mechanism = EnhancedRewardMechanism()
            for reward_func in reward_functions:
                type_specific_mechanism.register_reward_function(reward_func)

            # 创建测试上下文
            context_data = {
                "returns": scenario["returns"],
                "prices": [
                    100 * (1 + sum(scenario["returns"][: i + 1]))
                    for i in range(len(scenario["returns"]) + 1)
                ],
                "volumes": [1000] * (len(scenario["returns"]) + 1),
                "trader_type": trader_type,
                "risk_free_rate": 0.02,
            }

            # 计算奖励
            total_reward = type_specific_mechanism.calculate_total_reward(context_data)
            reward_breakdown = type_specific_mechanism.get_reward_breakdown(context_data)

            results[trader_type] = {
                "total_reward": total_reward,
                "breakdown": reward_breakdown,
                "scenario": scenario["expected_preference"],
            }

            # 验证结果有效性
            assert isinstance(total_reward, float)
            assert not np.isnan(total_reward)
            assert not np.isinf(total_reward)
            assert isinstance(reward_breakdown, dict)

        # 验证不同交易者类型确实产生了不同的奖励模式
        stable_reward = results[TraderType.STABLE]["total_reward"]
        trend_reward = results[TraderType.TREND]["total_reward"]
        opportunistic_reward = results[TraderType.OPPORTUNISTIC]["total_reward"]

        # 至少应该有一些差异（不要求特定的大小关系，因为这取决于具体实现）
        assert not (stable_reward == trend_reward == opportunistic_reward)

    def test_reward_system_persistence_and_recovery(self, setup_test_environment):
        """测试奖励系统的持久化和恢复"""
        # 1. 创建并配置奖励系统
        factory = RewardFunctionFactory()
        registry = RewardFunctionRegistry()

        # 注册一些奖励函数
        sharpe_config = factory.create_config(
            name="persistent_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.025},
        )
        sharpe_reward = factory.create_reward_function(sharpe_config)
        registry.register("persistent_sharpe", sharpe_reward)

        drawdown_config = factory.create_config(
            name="persistent_drawdown",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.3,
            parameters={},
        )
        drawdown_reward = factory.create_reward_function(drawdown_config)
        registry.register("persistent_drawdown", drawdown_reward)

        # 2. 创建测试数据并计算奖励
        test_data = {
            "returns": [0.05, 0.03, -0.02, 0.08, 0.01],
            "prices": [100, 105, 108, 106, 114, 115],
            "volumes": [1000, 1100, 900, 1200, 1050, 980],
            "trader_type": TraderType.STABLE,
            "risk_free_rate": 0.025,
        }

        original_rewards = registry.calculate_rewards(test_data)

        # 3. 模拟系统重启 - 创建新的注册表实例
        new_registry = RewardFunctionRegistry()
        new_factory = RewardFunctionFactory()

        # 4. 重新配置相同的奖励函数
        new_sharpe_config = new_factory.create_config(
            name="persistent_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.025},
        )
        new_sharpe_reward = new_factory.create_reward_function(new_sharpe_config)
        new_registry.register("persistent_sharpe", new_sharpe_reward)

        new_drawdown_config = new_factory.create_config(
            name="persistent_drawdown",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.3,
            parameters={},
        )
        new_drawdown_reward = new_factory.create_reward_function(new_drawdown_config)
        new_registry.register("persistent_drawdown", new_drawdown_reward)

        # 5. 使用相同数据重新计算奖励
        recovered_rewards = new_registry.calculate_rewards(test_data)

        # 6. 验证结果一致性
        assert len(original_rewards) == len(recovered_rewards)

        for func_name in original_rewards:
            assert func_name in recovered_rewards
            original_result = original_rewards[func_name]
            recovered_result = recovered_rewards[func_name]

            # 验证奖励值在容差范围内相等
            assert abs(original_result.value - recovered_result.value) < 1e-6
            assert abs(original_result.confidence - recovered_result.confidence) < 1e-6

    def test_reward_system_performance_under_load(self, setup_test_environment):
        """测试奖励系统在负载下的性能"""
        import time

        # 创建大规模奖励系统
        factory = RewardFunctionFactory()
        registry = RewardFunctionRegistry()

        # 注册多个奖励函数
        reward_configs = []
        for i in range(10):  # 创建10个不同的奖励函数
            for trader_type in TraderType:
                config = factory.create_config(
                    name=f"perf_test_{trader_type.name}_{i}",
                    function_type=RewardFunctionType.SHARPE_RATIO,
                    weight=0.1,
                    parameters={"risk_free_rate": 0.02 + i * 0.001},
                )
                reward_func = factory.create_reward_function(config)
                registry.register(config.name, reward_func)
                reward_configs.append(config)

        # 创建大量测试数据
        large_test_data = {
            "returns": np.random.normal(0.01, 0.02, 1000).tolist(),  # 1000个收益点
            "prices": [100 * (1 + sum(np.random.normal(0.01, 0.02, i))) for i in range(1001)],
            "volumes": np.random.randint(500, 2000, 1001).tolist(),
            "trader_type": TraderType.STABLE,
            "risk_free_rate": 0.02,
        }

        # 测试计算性能
        start_time = time.time()

        results = registry.calculate_rewards(large_test_data)

        end_time = time.time()
        calculation_time = end_time - start_time

        # 验证结果
        assert len(results) == len(reward_configs)
        assert calculation_time < 10.0  # 应该在10秒内完成

        # 验证所有结果都是有效的
        for _func_name, result in results.items():
            assert isinstance(result, RewardResult)
            assert isinstance(result.value, float)
            assert not np.isnan(result.value)
            assert not np.isinf(result.value)
            assert result.confidence >= 0.0

        print(f"Performance test completed in {calculation_time:.2f} seconds")
        print(
            f"Processed {len(results)} reward functions with "
            f"{len(large_test_data['returns'])} data points"
        )

    def test_reward_system_error_resilience(self, setup_test_environment):
        """测试奖励系统的错误恢复能力"""
        factory = RewardFunctionFactory()
        registry = RewardFunctionRegistry()

        # 注册正常的奖励函数
        normal_config = factory.create_config(
            name="normal_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={},
        )
        normal_reward = factory.create_reward_function(normal_config)
        registry.register("normal_sharpe", normal_reward)

        # 创建一个会抛出异常的奖励函数
        class FaultyRewardFunction(SharpeRatioReward):
            def calculate(self, context):
                if len(context.returns) > 3:
                    raise ValueError("Simulated calculation error")
                return super().calculate(context)

        faulty_config = factory.create_config(
            name="faulty_reward",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.3,
            parameters={},
        )
        faulty_reward = FaultyRewardFunction(faulty_config)
        registry.register("faulty_reward", faulty_reward)

        # 测试数据（会触发异常）
        error_prone_data = {
            "returns": [0.05, 0.03, -0.02, 0.08, 0.01],  # 5个元素，会触发异常
            "prices": [100, 105, 108, 106, 114, 115],
            "volumes": [1000, 1100, 900, 1200, 1050, 980],
            "trader_type": TraderType.STABLE,
            "risk_free_rate": 0.02,
        }

        # 计算奖励（应该能处理异常）
        results = registry.calculate_rewards(error_prone_data)

        # 验证正常函数仍然工作
        assert "normal_sharpe" in results
        assert isinstance(results["normal_sharpe"], RewardResult)

        # 验证异常函数被优雅处理（可能返回默认值或被跳过）
        # 具体行为取决于实现，但不应该导致整个系统崩溃
        assert len(results) >= 1  # 至少正常函数应该有结果

        # 测试较小的数据集（不会触发异常）
        safe_data = {
            "returns": [0.05, 0.03],  # 只有2个元素，不会触发异常
            "prices": [100, 105, 108],
            "volumes": [1000, 1100, 900],
            "trader_type": TraderType.STABLE,
            "risk_free_rate": 0.02,
        }

        safe_results = registry.calculate_rewards(safe_data)

        # 验证在安全数据下，所有函数都应该工作
        assert "normal_sharpe" in safe_results
        # faulty_reward可能也会工作，取决于实现的错误处理策略
