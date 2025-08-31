import pytest

from autogen.generated_strategy import GeneratedStrategy
from autogen.search_space import IndicatorSpace, get_default_search_space


def test_search_space_loads_correctly():
    """测试默认搜索空间是否能被正确加载且结构符合预期。"""
    search_space = get_default_search_space()
    assert search_space is not None
    assert len(search_space.entry_signals) > 0
    assert len(search_space.stop_loss_rules) > 0
    assert isinstance(search_space.entry_signals[0], IndicatorSpace)


@pytest.mark.parametrize("indicator_space", get_default_search_space().entry_signals)
def test_indicator_creation_from_search_space(indicator_space: IndicatorSpace):
    """测试从搜索空间中定义的每个指标是否都能被GeneratedStrategy成功实例化。"""
    # 1. 构建一个模拟的策略配置
    strategy_config = {
        "id": "test_strategy",
        "name": "TestStrategy",
        "params": {
            "indicators": [
                {
                    "id": "test_indicator_instance",
                    "name": indicator_space.name,
                    "indicator_class": indicator_space.indicator_class,
                    # 使用参数范围的第一个值作为测试值
                    **{p.name: p.range[0] for p in indicator_space.parameters},
                }
            ],
            "buy_logic": {},
            "sell_logic": {},
        },
        "symbols": ["AAPL"],
    }

    # 2. 创建GeneratedStrategy实例
    strategy = GeneratedStrategy(parameters=strategy_config["params"], symbols=strategy_config["symbols"])
    strategy.initialize()

    # 3. 验证指标是否被创建
    assert "test_indicator_instance" in strategy.indicators
    indicator_instance = strategy.indicators["test_indicator_instance"]
    assert indicator_instance is not None

    # 4. 验证指标的参数是否与配置一致
    for param in indicator_space.parameters:
        assert hasattr(indicator_instance, param.name)
        assert getattr(indicator_instance, param.name) == param.range[0]


@pytest.mark.parametrize("stop_loss_space", get_default_search_space().stop_loss_rules)
def test_stop_loss_rule_creation(stop_loss_space: IndicatorSpace):
    """测试止损规则是否能被成功实例化。"""
    # 1. 构建一个模拟的策略配置
    strategy_config = {
        "id": "test_sl_strategy",
        "name": "TestSLStrategy",
        "params": {
            "indicators": [
                {
                    "id": "test_sl_instance",
                    "name": stop_loss_space.name,
                    "indicator_class": stop_loss_space.indicator_class,
                    **{p.name: p.range[0] for p in stop_loss_space.parameters},
                }
            ],
            "buy_logic": {},
            "sell_logic": {},
        },
        "symbols": ["AAPL"],
    }

    # 2. 创建GeneratedStrategy实例
    strategy = GeneratedStrategy(parameters=strategy_config["params"], symbols=strategy_config["symbols"])
    strategy.initialize()

    # 3. 验证指标（规则）是否被创建
    assert "test_sl_instance" in strategy.indicators
    rule_instance = strategy.indicators["test_sl_instance"]
    assert rule_instance is not None

    # 4. 验证参数
    for param in stop_loss_space.parameters:
        assert hasattr(rule_instance, param.name)
        assert getattr(rule_instance, param.name) == param.range[0]
