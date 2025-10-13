"""
策略搜索空间定义
定义了可用于自动生成策略的指标和参数范围
"""
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ParameterSpace:
    """定义一个参数的搜索空间 包含参数名、类型和取值范�?""
    name: str
    param_type: str  # 'int', 'float', 'str', 'bool'
    range: list[Any]


@dataclass
class IndicatorSpace:
    """定义一个技术指标的搜索空间 包含指标类路径和参数范围"""
    name: str
    indicator_class: str  # 指标完整类路径，例如'core.indicators.sma.SMACrossover'
    parameters: list[ParameterSpace] = field(default_factory=list)


@dataclass
class StrategySearchSpace:
    """定义整个策略的搜索空�?""
    entry_signals: list[IndicatorSpace] = field(default_factory=list)
    exit_signals: list[IndicatorSpace] = field(default_factory=list)
    stop_loss_rules: list[IndicatorSpace] = field(default_factory=list)
    take_profit_rules: list[IndicatorSpace] = field(default_factory=list)


def get_default_search_space() -> StrategySearchSpace:
    """
    返回一个默认的策略搜索空间 用于演示和测�?    这个函数定义了可以用于生成策略的指标及其参数范围
    """
    # --- Entry/Exit Signal Indicators ---
    # 1. SMA Crossover
    sma_crossover = IndicatorSpace(
        name="SMACrossover",
        indicator_class="indicators.sma_crossover.SMACrossover",
        parameters=[
            ParameterSpace(name="fast_period", param_type="int", range=[5, 10, 20]),
            ParameterSpace(name="slow_period", param_type="int", range=[30, 50, 60]),
        ],
    )
    # 2. RSI
    rsi_indicator = IndicatorSpace(
        name="RSI",
        indicator_class="indicators.rsi.RSI",
        parameters=[
            ParameterSpace(name="period", param_type="int", range=[14, 21, 28]),
            ParameterSpace(name="oversold_threshold", param_type="int", range=[20, 30]),
            ParameterSpace(name="overbought_threshold", param_type="int", range=[70, 80]),
        ],
    )
    
    # 3. MACD
    macd_indicator = IndicatorSpace(
        name="MACD",
        indicator_class="indicators.macd.MACD",
        parameters=[
            ParameterSpace(name="fast_period", param_type="int", range=[12, 26]),
            ParameterSpace(name="slow_period", param_type="int", range=[26, 52]),
            ParameterSpace(name="signal_period", param_type="int", range=[9, 14]),
        ],
    )
    
    # 4. Bollinger Bands
    bollinger_bands = IndicatorSpace(
        name="BollingerBands",
        indicator_class="indicators.bb.BB",
        parameters=[
            ParameterSpace(name="window", param_type="int", range=[15, 30]),
            ParameterSpace(name="num_std", param_type="float", range=[1.5, 3.0]),
        ],
    )
    # 5. KDJ
    kdj_indicator = IndicatorSpace(
        name="KDJ",
        indicator_class="indicators.kdj.KDJ",
        parameters=[
            ParameterSpace(name="n", param_type="int", range=[9, 14]),
            ParameterSpace(name="m1", param_type="int", range=[2, 5]),
            ParameterSpace(name="m2", param_type="int", range=[2, 5]),
        ],
    )
    
    # 6. ROC (Rate of Change)
    roc_indicator = IndicatorSpace(
        name="ROC",
        indicator_class="indicators.roc.ROC",
        parameters=[
            ParameterSpace(name="period", param_type="int", range=[10, 20]),
        ],
    )
    
    # 7. CCI (Commodity Channel Index)
    cci_indicator = IndicatorSpace(
        name="CCI",
        indicator_class="indicators.cci.CCI",
        parameters=[
            ParameterSpace(name="period", param_type="int", range=[14, 28]),
        ],
    )
    # 8. OBV (On-Balance Volume)
    obv_indicator = IndicatorSpace(
        name="OBV",
        indicator_class="indicators.obv.OBV",
        parameters=[
            ParameterSpace(name="sma_period", param_type="int", range=[15, 20, 30]),
        ],
    )
    
    # 9. Williams %R
    williams_r_indicator = IndicatorSpace(
        name="WilliamsR",
        indicator_class="indicators.wr.WilliamsR",
        parameters=[
            ParameterSpace(name="period", param_type="int", range=[14, 21, 28]),
        ],
    )
    
    # --- Stop Loss Rule Indicators ---
    # 1. Trailing Stop Loss
    trailing_stop_loss = IndicatorSpace(
        name="TrailingStopLoss",
        indicator_class="zcore.rules.stop_loss.TrailingStopLoss",
        parameters=[
            ParameterSpace(name="percentage", param_type="float", range=[0.01, 0.05, 0.1]),
        ],
    )
    
    # 2. ATR based Stop Loss
    atr_stop_loss = IndicatorSpace(
        name="ATRStopLoss",
        indicator_class="zcore.rules.stop_loss.ATRStopLoss",
        parameters=[
            ParameterSpace(name="atr_period", param_type="int", range=[14, 21]),
            ParameterSpace(name="multiplier", param_type="float", range=[1.5, 2.0, 3.0]),
        ],
    )
    return StrategySearchSpace(
        entry_signals=[
            sma_crossover,
            rsi_indicator,
            macd_indicator,
            bollinger_bands,
            kdj_indicator,
            roc_indicator,
            cci_indicator,
            obv_indicator,
            williams_r_indicator,
        ],
        exit_signals=[
            sma_crossover,
            rsi_indicator,
            macd_indicator,
            bollinger_bands,
            kdj_indicator,
            roc_indicator,
            cci_indicator,
            obv_indicator,
            williams_r_indicator,
        ],
        stop_loss_rules=[trailing_stop_loss, atr_stop_loss],
        take_profit_rules=[],
    )
