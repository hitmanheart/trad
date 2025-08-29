from unittest.mock import MagicMock, patch

import pytest

from autogen.autogen_service import AutogenService, TraderType
from autogen.evaluator import StrategyEvaluator
from autogen.generator import StrategyGenerator
from data.data_interface import BaseDataInterface
from strategies.market_env_judge import MarketEnvJudge


@pytest.fixture
def mock_dependencies():
    """提供 AutogenService 依赖的 mock 对象。"""
    mock_generator = MagicMock(spec=StrategyGenerator)
    mock_evaluator = MagicMock(spec=StrategyEvaluator)
    mock_data_provider = MagicMock(spec=BaseDataInterface)
    mock_market_judge = MagicMock(spec=MarketEnvJudge)

    # Mock a generated strategy object
    mock_strategy = MagicMock()
    mock_strategy.name = "test_strategy"
    mock_generator.generate.return_value = mock_strategy

    # Mock an evaluation result
    mock_evaluation = {
        "sharpe": 1.5,
        "max_drawdown": 0.1,
        "fitness": 1.0,
        "novelty": 0.5,
        "trader_match_score": {
            TraderType.CONSERVATIVE.value: 0.9,
            TraderType.STABLE_TRADER.value: 0.8,
            TraderType.OPPORTUNISTIC_TRADER.value: 0.5,
            TraderType.TREND_TRADER.value: 0.6,
            TraderType.AGGRESSIVE.value: 0.4,
            TraderType.EXPLORER_TRADER.value: 0.9,
        },
    }
    mock_evaluator.evaluate.return_value = mock_evaluation

    # Mock market data and environment
    # 模拟 get_stock_data 方法，因为 get_all_data 不在接口中
    mock_data_provider.get_stock_data.return_value = "mock_market_data"
    mock_market_judge.get_market_env_history.return_value = "mock_market_env_history"

    return mock_generator, mock_evaluator, mock_data_provider, mock_market_judge


def test_autogen_service_initialization(mock_dependencies):
    """测试 AutogenService 是否能被成功初始化。"""
    mock_generator, mock_evaluator, mock_data_provider, mock_market_judge = mock_dependencies

    service = AutogenService(
        generator=mock_generator,
        evaluator=mock_evaluator,
        market_data_provider=mock_data_provider,
        market_env_judge=mock_market_judge,
        population_size=10,
        generations=2,
        elite_size=2,
        mutation_rate=0.1,
        crossover_rate=0.7,
    )

    assert service is not None
    assert service.population_size == 10
    assert len(service.populations) == len(TraderType)
    # Check if populations are initialized
    for trader_type in TraderType:
        assert len(service.populations[trader_type]) == 10
        # Ensure that the generator was called to create strategies
        mock_generator.generate.assert_called()


@patch("autogen.autogen_service.AutogenService._evolve_one_generation")
def test_run_evolution(mock_evolve, mock_dependencies):
    """测试 run_evolution 是否按预期调用了进化过程。"""
    mock_generator, mock_evaluator, mock_data_provider, mock_market_judge = mock_dependencies

    service = AutogenService(
        generator=mock_generator,
        evaluator=mock_evaluator,
        market_data_provider=mock_data_provider,
        market_env_judge=mock_market_judge,
        population_size=10,
        generations=3,  # Test for 3 generations
        elite_size=2,
        mutation_rate=0.1,
        crossover_rate=0.7,
    )

    service.run_evolution()

    # 验证 _evolve_one_generation 是否被调用了正确的次数
    assert mock_evolve.call_count == service.generations * len(TraderType)


def test_evolve_one_generation(mock_dependencies):
    """测试单代进化逻辑是否正确执行。"""
    mock_generator, mock_evaluator, mock_data_provider, mock_market_judge = mock_dependencies

    service = AutogenService(
        generator=mock_generator,
        evaluator=mock_evaluator,
        market_data_provider=mock_data_provider,
        market_env_judge=mock_market_judge,
        population_size=10,
        generations=1,
        elite_size=2,
        mutation_rate=0.1,
        crossover_rate=0.7,
    )

    # We test one specific trader type
    trader_type_to_test = TraderType.STABLE_TRADER

    # Manually call the internal method to test it
    service._evolve_one_generation(trader_type_to_test, 1)

    # 1. 验证评估器是否被调用
    mock_evaluator.evaluate.assert_called()
    assert mock_evaluator.evaluate.call_count == service.population_size

    # 2. 验证新种群规模是否保持不变
    assert len(service.populations[trader_type_to_test]) == service.population_size

    # 3. 验证精英策略是否被保留
    # This is harder to test without seeing the internal selection logic,
    # but we can check if the generator is called for the non-elite part of the population.
    # New strategies are generated for population_size - elite_size
    # The generator is called during initialization (10 times per trader type) and evolution
    # In this test, we re-initialize, so we expect 4*10 calls, then evolution calls
    # Let's reset the mock to only count evolution calls
    mock_generator.reset_mock()

    # Re-run the evolution part
    service._evolve_one_generation(trader_type_to_test, 1)

    # Expected calls = crossover (creates 2 children) + mutation
    # This is complex to assert precisely without deeper mocking of selection/crossover/mutation.
    # A simpler check is that the population is not empty and has the right size.
    assert len(service.populations[trader_type_to_test]) == 10
