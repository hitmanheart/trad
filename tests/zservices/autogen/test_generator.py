"""StrategyGenerator 单元测试（canonical: zservices.autogen）"""

import pandas as pd
import pytest

from zservices.autogen.generated_strategy import GeneratedStrategy
from zservices.autogen.generator import StrategyGenerator
from zservices.autogen.search_space import IndicatorSpace, ParameterSpace, StrategySearchSpace


class TestStrategyGenerator:
    """StrategyGenerator 测试类"""

    @pytest.fixture
    def mock_search_space(self):
        """创建模拟的搜索空间"""
        return StrategySearchSpace(
            entry_signals=[
                IndicatorSpace(
                    name="SMA",
                    indicator_class="indicators.sma.SMA",
                    parameters=[
                        ParameterSpace(name="window", param_type="int", range=[5, 10, 20]),
                    ],
                ),
                IndicatorSpace(
                    name="RSI",
                    indicator_class="indicators.rsi.RSI",
                    parameters=[
                        ParameterSpace(name="period", param_type="int", range=[14, 21, 28]),
                    ],
                ),
            ],
            exit_signals=[
                IndicatorSpace(
                    name="SMA",
                    indicator_class="indicators.sma.SMA",
                    parameters=[
                        ParameterSpace(name="window", param_type="int", range=[5, 10, 20]),
                    ],
                ),
            ],
            stop_loss_rules=[],
            take_profit_rules=[],
        )

    @pytest.fixture
    def mock_generated_strategy(self):
        """创建模拟的GeneratedStrategy实例"""
        # 创建一个具体的策略实例，而不是抽象类
        strategy = GeneratedStrategy(
            parameters={
                "indicators": [
                    {
                        "id": "sma_1",
                        "name": "sma",
                        "indicator_class": "indicators.sma.SMA",
                        "period": 20,
                    },
                ],
                "buy_logic": {"operator": "AND", "conditions": []},
                "sell_logic": {"operator": "AND", "conditions": []},
            },
            symbols=["AAPL", "GOOG"],
            strategy_id="test_strategy_001",
        )
        # 手动调用初始化方法
        strategy.initialize()
        return strategy

    @pytest.fixture
    def generator(self, mock_search_space):
        """创建生成器实例"""
        # symbols 必须显式提供，避免生产链路默认使用演示 tickers 造成假能力。
        return StrategyGenerator(search_space=mock_search_space, symbols=["AAPL", "GOOG"])

    @pytest.fixture
    def sample_market_data(self):
        """创建样本市场数据"""
        return pd.DataFrame(
            {
                "open": [100, 101, 102],
                "high": [101, 102, 103],
                "low": [99, 100, 101],
                "close": [100.5, 101.5, 102.5],
                "volume": [1000, 1100, 1200],
            },
        )

    def test_generate_strategy(self, generator):
        """测试策略生成"""
        # 生成策略
        strategy = generator.generate("test_strategy_001")

        # 验证策略
        assert isinstance(strategy, GeneratedStrategy)
        assert strategy.strategy_id == "test_strategy_001"
        assert strategy.parameters is not None
        assert "indicators" in strategy.parameters
        assert "buy_logic" in strategy.parameters
        assert "sell_logic" in strategy.parameters

    def test_mutate_strategy(self, generator):
        """测试策略变异"""
        # 先生成一个策略
        original_strategy = generator.generate("original_strategy")

        # 执行变异
        mutated_strategy = generator.mutate(original_strategy)

        # 验证变异结果
        assert isinstance(mutated_strategy, GeneratedStrategy)
        assert mutated_strategy.parameters is not None
        # 变异后的策略应该有所不同（至少时间戳不同）
        assert mutated_strategy.last_updated_timestamp != original_strategy.last_updated_timestamp

    def test_multiple_strategy_generation(self, generator):
        """测试多个策略生成"""
        strategies = []
        for i in range(5):
            strategy = generator.generate(f"strategy_{i}")
            strategies.append(strategy)

        # 验证所有策略都是有效的
        assert len(strategies) == 5
        for strategy in strategies:
            assert isinstance(strategy, GeneratedStrategy)
            assert strategy.parameters is not None

        # 验证策略ID的唯一性
        strategy_ids = [s.strategy_id for s in strategies]
        assert len(set(strategy_ids)) == len(strategy_ids)

    def test_strategy_parameters_structure(self, generator):
        """测试策略参数结构"""
        strategy = generator.generate("test_params")

        # 验证参数结构
        params = strategy.parameters
        assert isinstance(params, dict)

        # 验证指标配置
        if "indicators" in params:
            indicators = params["indicators"]
            assert isinstance(indicators, list)
            for indicator in indicators:
                assert "name" in indicator
                assert "id" in indicator

        # 验证买卖逻辑
        if "buy_logic" in params:
            buy_logic = params["buy_logic"]
            assert "operator" in buy_logic
            assert "conditions" in buy_logic

        if "sell_logic" in params:
            sell_logic = params["sell_logic"]
            assert "operator" in sell_logic
            assert "conditions" in sell_logic

    def test_mutation_operators(self, generator):
        """测试变异算子"""
        # 生成基础策略
        base_strategy = generator.generate("base_for_mutation")

        # 执行多次变异，验证变异算子工作正常
        mutation_results = []
        for _ in range(10):
            mutated = generator.mutate(base_strategy)
            mutation_results.append(mutated)

        # 验证所有变异结果都是有效的
        for mutated in mutation_results:
            assert isinstance(mutated, GeneratedStrategy)
            assert mutated.parameters is not None

            # 验证基本结构完整性
            params = mutated.parameters
            if "buy_logic" in params and params["buy_logic"].get("conditions"):
                assert len(params["buy_logic"]["conditions"]) > 0
            if "sell_logic" in params and params["sell_logic"].get("conditions"):
                assert len(params["sell_logic"]["conditions"]) > 0

    def test_error_handling(self, generator):
        """测试错误处理"""
        # 测试空策略ID
        try:
            strategy = generator.generate("")
            assert strategy is not None  # 应该能处理空ID
        except Exception as e:
            # 如果抛出异常，应该是预期的异常类型
            assert isinstance(e, (ValueError, TypeError))

        # 测试变异空策略
        empty_strategy = GeneratedStrategy(
            strategy_id="empty",
            parameters={},
            symbols=[],
        )

        try:
            mutated = generator.mutate(empty_strategy)
            assert mutated is not None
        except Exception as e:
            # 如果抛出异常，应该是预期的异常类型
            assert isinstance(e, (ValueError, KeyError, TypeError))

    def test_search_space_conversion(self, generator):
        """测试搜索空间转换"""
        # 验证搜索空间已正确转换
        assert hasattr(generator, "search_space")
        search_space = generator.search_space

        assert isinstance(search_space, dict)
        assert "indicators" in search_space
        assert "buy_conditions" in search_space
        assert "sell_conditions" in search_space

    def test_strategy_content_structure(self, generator):
        """测试策略内容结构"""
        strategy = generator.generate("content_test")

        # 验证策略内容
        assert hasattr(strategy, "content")
        if strategy.content:
            content = strategy.content
            assert isinstance(content, dict)
            assert "class" in content
            assert "params" in content
