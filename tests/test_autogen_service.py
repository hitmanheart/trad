from unittest.mock import MagicMock, patch

import pytest

from autogen.autogen_service import AutogenService, TraderType
from autogen.evaluator import StrategyEvaluator
from autogen.generator import StrategyGenerator
from backtest.engine.backtest_engine import BacktestEngine
from core.data.market_data_provider import MarketDataProvider
from strategies.strategy_manager import StrategyManager


@pytest.fixture
def mock_dependencies():
    """提供 AutogenService 依赖的 mock 对象。"""
    mock_backtest_engine = MagicMock(spec=BacktestEngine)
    mock_strategy_manager = MagicMock(spec=StrategyManager)
    mock_data_provider = MagicMock(spec=MarketDataProvider)

    # Mock a generated strategy object
    mock_strategy = MagicMock()
    mock_strategy.name = "test_strategy"
    # Mock the to_dict method, which is used in register_best_strategy_as_challenger
    mock_strategy.to_dict.return_value = {"id": "test_strategy", "params": {}}

    # Mock an evaluation result
    mock_evaluation = {
        "general_performance": {"sharpe_ratio": 1.5, "total_return": 0.2},
        "trader_fitness": {
            TraderType.CONSERVATIVE.value: 0.9,
            TraderType.OPPORTUNISTIC.value: 0.5,
            TraderType.TREND.value: 0.6,
            TraderType.EXPLORER.value: 0.9,
        },
    }

    # Mock market data and environment
    mock_data_provider.get_market_env_history.return_value = "mock_market_env_history"
    mock_data_provider.get_all_data = MagicMock(return_value={})  # Return empty data for simplicity

    mock_config_data = {
        "autogen_fitness_weights": {
            "sharpe_ratio": 0.4,
            "total_return": 0.3,
            "max_drawdown": -0.1,
            "win_rate": 0.2,
        }
    }

    with patch("autogen.autogen_service.ConfigManager.get_instance") as mock_get_instance:
        mock_config_manager = MagicMock()
        mock_config_manager.get_config.return_value = mock_config_data
        mock_get_instance.return_value = mock_config_manager

        yield (
            mock_backtest_engine,
            mock_strategy_manager,
            mock_data_provider,
            mock_strategy,
            mock_evaluation,
        )


def test_autogen_service_initialization(mock_dependencies):
    """测试 AutogenService 是否能被成功初始化。"""
    mock_backtest_engine, mock_strategy_manager, mock_data_provider, _, _ = mock_dependencies

    service = AutogenService(
        backtesting_engine=mock_backtest_engine,
        strategy_manager=mock_strategy_manager,
        market_data_provider=mock_data_provider,
    )

    assert service is not None
    assert isinstance(service.generator, StrategyGenerator)
    assert isinstance(service.evaluator, StrategyEvaluator)
    assert len(service.populations) == len(TraderType)


@patch("autogen.generator.StrategyGenerator.generate")
def test_initialize_populations(mock_generate, mock_dependencies):
    """测试种群初始化逻辑。"""
    mock_backtest_engine, mock_strategy_manager, mock_data_provider, mock_strategy, _ = mock_dependencies
    mock_generate.return_value = mock_strategy

    service = AutogenService(
        backtesting_engine=mock_backtest_engine,
        strategy_manager=mock_strategy_manager,
        market_data_provider=mock_data_provider,
    )

    population_size = 15
    service._initialize_populations(population_size)

    # 验证每个部落的种群大小是否正确
    for trader_type in TraderType:
        assert len(service.populations[trader_type]) == population_size

    # 验证 generate 方法是否被正确调用
    assert mock_generate.call_count == population_size * len(TraderType)


@patch("autogen.autogen_service.AutogenService._evolve_one_generation")
def test_run_evolution(mock_evolve, mock_dependencies):
    """测试 run_evolution 是否按预期调用了进化过程。"""
    mock_backtest_engine, mock_strategy_manager, mock_data_provider, _, mock_evaluation = mock_dependencies

    # _evolve_one_generation should return a list of (strategy, evaluation) tuples
    mock_evolve.return_value = [(MagicMock(), mock_evaluation) for _ in range(10)]

    service = AutogenService(
        backtesting_engine=mock_backtest_engine,
        strategy_manager=mock_strategy_manager,
        market_data_provider=mock_data_provider,
    )

    generations = 3
    service.run_evolution(generations=generations, population_size=10)

    # 验证 _evolve_one_generation 是否被调用了正确的次数
    assert mock_evolve.call_count == generations * len(TraderType)
    mock_data_provider.get_market_env_history.assert_called_once()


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


@patch("autogen.autogen_service.ProcessPoolExecutor", new=SerialExecutor)
@patch("autogen.evaluator.StrategyEvaluator.evaluate")
def test_evolve_one_generation(mock_evaluate, mock_dependencies):
    """测试单代进化逻辑是否正确执行。"""
    mock_backtest_engine, mock_strategy_manager, mock_data_provider, mock_strategy, mock_evaluation = mock_dependencies
    mock_evaluate.return_value = mock_evaluation

    service = AutogenService(
        backtesting_engine=mock_backtest_engine,
        strategy_manager=mock_strategy_manager,
        market_data_provider=mock_data_provider,
    )

    population_size = 10
    service._initialize_populations(population_size)

    # We test one specific trader type
    trader_type_to_test = TraderType.TREND

    # Manually call the internal method to test it
    with patch("autogen.autogen_service.AutogenService._selection") as mock_selection, patch(
        "autogen.autogen_service.AutogenService._crossover"
    ) as mock_crossover, patch("autogen.autogen_service.AutogenService._mutation") as mock_mutation:
        # Make mocks return populations to keep the flow
        mock_selection.return_value = service.populations[trader_type_to_test]
        mock_crossover.return_value = service.populations[trader_type_to_test]
        mock_mutation.return_value = service.populations[trader_type_to_test]

        service._evolve_one_generation(trader_type_to_test, {}, 0.7, 0.1)

        # 1. 验证评估器是否被调用
        mock_evaluate.assert_called()
        assert mock_evaluate.call_count == population_size

        # 2. 验证选择、交叉、变异是否被调用
        mock_selection.assert_called_once()
        mock_crossover.assert_called_once()
        mock_mutation.assert_called_once()

        # 3. 验证新种群规模是否保持不变
        assert len(service.populations[trader_type_to_test]) == population_size
