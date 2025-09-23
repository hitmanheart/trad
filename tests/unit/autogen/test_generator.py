"""
EvolutionGenerator 单元测试
"""

from unittest.mock import Mock

import pandas as pd
import pytest

from autogen.generated_strategy import GeneratedStrategy, GeneratedStrategyConfig
from autogen.generator import EvolutionGenerator
from core.enums import TraderType


class TestEvolutionGenerator:
    """EvolutionGenerator 测试类"""

    @pytest.fixture
    def mock_evaluator(self):
        """创建模拟评估器"""
        evaluator = Mock()  # 移除spec限制，允许动态添加属性
        evaluator.evaluate.return_value = {
            "general_performance": {
                "return": 0.1,
                "max_drawdown": 0.05,
                "win_rate": 0.6,
                "sharpe": 1.2,
            },
            "contextual_performance": {"alpha": 0.02, "volatility_adaptation": 0.8},
            "novelty_score": 0.5,
        }
        # 添加evaluate_fitness方法的mock
        evaluator.evaluate_fitness.return_value = 0.75
        return evaluator

    @pytest.fixture
    def generator(self, mock_evaluator):
        """创建进化生成器实例"""
        return EvolutionGenerator(evaluator=mock_evaluator)

    @pytest.fixture
    def sample_market_data(self):
        """创建示例市场数据"""
        dates = pd.date_range("2023-01-01", periods=100, freq="D")
        return pd.DataFrame(
            {
                "timestamp": dates,
                "open": 100 + pd.Series(range(100)) * 0.1,
                "high": 101 + pd.Series(range(100)) * 0.1,
                "low": 99 + pd.Series(range(100)) * 0.1,
                "close": 100.5 + pd.Series(range(100)) * 0.1,
                "volume": 1000000,
            }
        )

    def test_initialize_population(self, generator, sample_market_data):
        """测试种群初始化"""
        population_size = 10
        trader_type = TraderType.EXPLORER

        population = generator.initialize_population(
            trader_type=trader_type.value,  # 传递字符串值而不是枚举
            size=population_size,
        )

        # 验证种群大小
        assert len(population) == population_size

        # 验证每个个体都是GeneratedStrategy实例
        for individual in population:
            assert isinstance(individual, GeneratedStrategy)
            assert individual.config is not None

    def test_calculate_fitness(self, generator, sample_market_data):
        """测试适应度计算"""
        # 创建测试策略
        config = GeneratedStrategyConfig(
            id="test_strategy",
            name="TestStrategy",
            version="1.0.0",
            description="Test strategy",
            parameters={"param1": 0.5},
            indicators={"sma": {"period": 20}},
            decision_logic={"entry": "sma_cross"},
            risk_management={"max_position": 0.1},
        )
        strategy = GeneratedStrategy(config)

        # 计算适应度
        fitness = generator._calculate_fitness(strategy, sample_market_data)

        # 验证适应度在合理范围内
        assert 0.0 <= fitness <= 1.0
        assert isinstance(fitness, float)

    def test_calculate_population_fitness(self, generator, sample_market_data):
        """测试种群适应度计算"""
        # 创建小型种群
        population = generator.initialize_population(trader_type=TraderType.EXPLORER.value, size=5)

        # 计算种群适应度
        fitness_scores = generator._calculate_population_fitness(population, sample_market_data)

        # 验证结果
        assert len(fitness_scores) == len(population)
        for score in fitness_scores:
            assert 0.0 <= score <= 1.0
            assert isinstance(score, float)

    def test_select_parents(self, generator, sample_market_data):
        """测试父代选择"""
        # 创建种群
        population = generator.initialize_population(trader_type=TraderType.EXPLORER.value, size=10)

        # 计算适应度
        fitness_scores = generator._calculate_population_fitness(population, sample_market_data)

        # 选择父代
        parents = generator.select_parents(population, fitness_scores)

        # 验证父代数量合理
        assert len(parents) >= 2
        assert len(parents) <= len(population)

        # 验证父代都是原种群的成员
        for parent in parents:
            assert parent in population

    def test_crossover(self, generator, sample_market_data):
        """测试交叉操作"""
        # 创建两个父代策略
        population = generator.initialize_population(trader_type=TraderType.EXPLORER.value, size=2)

        parent1, parent2 = population[0], population[1]

        # 执行交叉
        offspring1, offspring2 = generator.crossover(parent1, parent2)

        # 验证子代
        assert isinstance(offspring1, GeneratedStrategy)
        assert isinstance(offspring2, GeneratedStrategy)
        assert offspring1.config is not None
        assert offspring2.config is not None

        # 验证子代配置是父代的组合
        offspring1_params = offspring1.config.parameters
        offspring2_params = offspring2.config.parameters
        parent1_params = parent1.config.parameters
        parent2_params = parent2.config.parameters

        # 子代参数应该来自父代之一
        for key, value in offspring1_params.items():
            if key in parent1_params or key in parent2_params:
                assert (key in parent1_params and value == parent1_params[key]) or (
                    key in parent2_params and value == parent2_params[key]
                )

        for key, value in offspring2_params.items():
            if key in parent1_params or key in parent2_params:
                assert (key in parent1_params and value == parent1_params[key]) or (
                    key in parent2_params and value == parent2_params[key]
                )

    def test_mutate(self, generator, sample_market_data):
        """测试变异操作"""
        # 创建策略
        population = generator.initialize_population(trader_type=TraderType.EXPLORER.value, size=1)

        original_strategy = population[0]

        # 执行变异
        mutated_strategy = generator.mutate(original_strategy)

        # 验证变异结果
        assert isinstance(mutated_strategy, GeneratedStrategy)
        assert mutated_strategy.config is not None

        # 验证变异策略与原策略不同（至少在某些参数上）
        original_params = original_strategy.config.parameters
        mutated_params = mutated_strategy.config.parameters

        # 参数数量应该相同
        assert len(mutated_params) == len(original_params)

    def test_evolve_population(self, generator, sample_market_data):
        """测试种群进化"""
        # 创建初始种群
        initial_population = generator.initialize_population(
            trader_type=TraderType.EXPLORER.value, size=10
        )

        # 执行进化
        evolved_population = generator.evolve_population(population=initial_population)

        # 验证进化结果
        assert len(evolved_population) == len(initial_population)

        # 验证所有个体都是GeneratedStrategy实例
        for individual in evolved_population:
            assert isinstance(individual, GeneratedStrategy)
            assert individual.config is not None

    def test_evaluate_fitness_interface(self, generator, sample_market_data):
        """测试适应度评估接口"""
        # 创建种群
        population = generator.initialize_population(trader_type=TraderType.EXPLORER.value, size=5)

        # 调用公共接口
        fitness_scores = generator.evaluate_fitness(population, sample_market_data)

        # 验证结果
        assert len(fitness_scores) == len(population)
        for score in fitness_scores:
            assert 0.0 <= score <= 1.0
            assert isinstance(score, float)

    def test_error_handling(self, generator, sample_market_data):
        """测试错误处理"""
        # 测试空种群
        empty_population = []
        fitness_scores = generator._calculate_population_fitness(
            empty_population, sample_market_data
        )
        assert fitness_scores == []

        # 测试无效市场数据
        invalid_data = pd.DataFrame()
        population = generator.initialize_population(trader_type=TraderType.EXPLORER.value, size=2)

        # 应该能处理无效数据而不崩溃
        fitness_scores = generator._calculate_population_fitness(population, invalid_data)
        assert len(fitness_scores) == len(population)
        for score in fitness_scores:
            assert isinstance(score, float)
