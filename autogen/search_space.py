from typing import List, Dict, Any, Type
from dataclasses import dataclass, field

@dataclass
class ParameterSpace:
    """定义一个参数的搜索空间。"""
    name: str
    param_type: str  # e.g., 'int', 'float', 'categorical'
    range: List[Any]

@dataclass
class IndicatorSpace:
    """定义一个技术指标的搜索空间。"""
    name: str
    indicator_class: str  # 指标的类名
    parameters: List[ParameterSpace] = field(default_factory=list)

@dataclass
class StrategySearchSpace:
    """定义整个策略的搜索空间。"""
    entry_signals: List[IndicatorSpace] = field(default_factory=list)
    exit_signals: List[IndicatorSpace] = field(default_factory=list)
    # 可以扩展以包含其他类型的规则，如止损、止盈等
    stop_loss_rules: List[ParameterSpace] = field(default_factory=list)
    take_profit_rules: List[ParameterSpace] = field(default_factory=list)

def get_default_search_space() -> StrategySearchSpace:
    """
    返回一个默认的策略搜索空间，用于演示和测试。
    """
    # 定义常用指标的参数空间
    sma_fast = ParameterSpace(name='fast_period', param_type='int', range=[5, 10, 20])
    sma_slow = ParameterSpace(name='slow_period', param_type='int', range=[30, 50, 60])
    rsi_period = ParameterSpace(name='period', param_type='int', range=[14, 21, 28])
    rsi_oversold = ParameterSpace(name='oversold_threshold', param_type='int', range=[20, 30])
    rsi_overbought = ParameterSpace(name='overbought_threshold', param_type='int', range=[70, 80])

    # 定义指标空间
    sma_crossover = IndicatorSpace(
        name='SMACrossover',
        indicator_class='core.indicators.sma.SMACrossover',
        parameters=[sma_fast, sma_slow]
    )
    
    rsi_indicator = IndicatorSpace(
        name='RSI',
        indicator_class='core.indicators.rsi.RSI',
        parameters=[rsi_period, rsi_oversold, rsi_overbought]
    )

    # 定义止损规则的参数空间
    trailing_stop_loss = ParameterSpace(
        name='trailing_percent',
        param_type='float',
        range=[0.05, 0.1, 0.15]
    )

    macd_indicator = IndicatorSpace(
        name='MACD',
        indicator_class='core.indicators.macd.MACD',
        parameters=[
            ParameterSpace(name='fast_period', param_type='int', range=[12, 26]),
            ParameterSpace(name='slow_period', param_type='int', range=[26, 52]),
            ParameterSpace(name='signal_period', param_type='int', range=[9, 14])
        ]
    )

    return StrategySearchSpace(
        entry_signals=[sma_crossover, rsi_indicator, macd_indicator],
        exit_signals=[sma_crossover, rsi_indicator, macd_indicator],
        stop_loss_rules=[trailing_stop_loss]
    )