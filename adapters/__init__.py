"""适配器包

提供各种评估器的IEvaluator接口适配，确保向后兼容性。
包含StrategyEvaluator、SSOTEvaluator、BacktestEngine的统一接口适配器。
"""

from .backtest_engine_adapter import BacktestEngineAdapter
from .ssot_evaluator_adapter import SSOTEvaluatorAdapter
from .strategy_evaluator_adapter import StrategyEvaluatorAdapter

__all__ = [
    "StrategyEvaluatorAdapter",
    "SSOTEvaluatorAdapter",
    "BacktestEngineAdapter",
]
