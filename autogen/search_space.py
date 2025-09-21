import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class IndicatorSpace:
    """
    Define the search space for a technical indicator, including its class path
    and parameters.
    """

    name: str
    class_path: str
    parameters: dict[str, list]


@dataclass
class StrategySearchSpace:
    """
    Define the search space for a trading strategy, including entry/exit signals
    and risk management rules.
    """

    entry_signals: list[IndicatorSpace]
    exit_signals: list[IndicatorSpace]
    risk_management_rules: list[IndicatorSpace]
    take_profit_rules: list[IndicatorSpace]
    stop_loss_rules: list[IndicatorSpace]


def get_default_search_space() -> StrategySearchSpace:
    """
    Return a default strategy search space for demonstration and testing.
    This function defines various technical indicators and their parameter ranges
    that can be used to generate strategies.
    """
    # --- Entry/Exit Signal Indicators ---
    entry_signals = [
        IndicatorSpace(
            name="SMA Crossover",
            class_path="autogen.analysis.sma_crossover.SMACrossover",
            parameters={"fast_period": [5, 10, 20], "slow_period": [10, 20, 50]},
        ),
        IndicatorSpace(
            name="RSI",
            class_path="autogen.analysis.rsi.RSI",
            parameters={"period": [14, 21], "overbought": [70, 80], "oversold": [20, 30]},
        ),
        IndicatorSpace(
            name="MACD",
            class_path="autogen.analysis.macd.MACD",
            parameters={"fast_period": [12, 26], "slow_period": [26, 52], "signal_period": [9, 18]},
        ),
    ]

    exit_signals = [
        IndicatorSpace(
            name="Take Profit",
            class_path="autogen.analysis.take_profit.TakeProfit",
            parameters={"target_profit": [0.05, 0.1, 0.15]},
        ),
        IndicatorSpace(
            name="Stop Loss",
            class_path="autogen.analysis.stop_loss.StopLoss",
            parameters={"stop_loss": [0.02, 0.05, 0.1]},
        ),
    ]

    # --- Risk Management Rules ---
    risk_management_rules = [
        IndicatorSpace(
            name="Position Sizing",
            class_path="autogen.analysis.position_sizing.PositionSizing",
            parameters={"risk_per_trade": [0.01, 0.02, 0.03]},
        ),
        IndicatorSpace(
            name="Trailing Stop Loss",
            class_path="autogen.analysis.trailing_stop_loss.TrailingStopLoss",
            parameters={"trail_percent": [0.02, 0.05, 0.1]},
        ),
    ]

    # --- Take Profit Rules ---
    take_profit_rules = [
        IndicatorSpace(
            name="Fixed Take Profit",
            class_path="autogen.analysis.fixed_take_profit.FixedTakeProfit",
            parameters={"profit_target": [0.05, 0.1, 0.15]},
        )
    ]

    # --- Stop Loss Rules ---
    stop_loss_rules = [
        IndicatorSpace(
            name="ATR Stop Loss",
            class_path="autogen.analysis.atr_stop_loss.ATRStopLoss",
            parameters={"multiplier": [1.5, 2.0, 3.0]},
        )
    ]

    return StrategySearchSpace(
        entry_signals=entry_signals,
        exit_signals=exit_signals,
        risk_management_rules=risk_management_rules,
        take_profit_rules=take_profit_rules,
        stop_loss_rules=stop_loss_rules,
    )
