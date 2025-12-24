from __future__ import annotations

from enum import Enum


class EvaluatorType(Enum):
    """Evaluator type identifiers."""

    SSOT = "ssot_evaluator"
    BACKTEST = "backtest_engine"
    BACKTEST_ENGINE = "backtest_engine"  # 向后兼容别名
    AUTOGEN = "autogen_evaluator"
    AUTOGEN_EVALUATOR = "autogen_evaluator"  # 向后兼容别名
    UNIFIED = "unified_evaluator"
    UNIFIED_EVALUATOR = "unified_evaluator"  # 向后兼容别名
    RL_UNIFIED = "rl_unified_evaluator"
    RL_UNIFIED_EVALUATOR = "rl_unified_evaluator"  # 向后兼容别名
    # 向后兼容别名：监督评估入口复用统一评估器类型，避免扩散新的枚举值
    SUPERVISED_UNIFIED = "unified_evaluator"


class EvaluationMode(Enum):
    """Evaluation mode identifiers."""

    TRAINING = "training"
    VALIDATION = "validation"
    TESTING = "testing"
    PRODUCTION = "production"

    BACKTEST = "backtest"
    FORWARD_TEST = "forward_test"
    CROSS_VALIDATION = "cross_validation"
    MONTE_CARLO = "monte_carlo"

    LIVE_TRADING = "live_trading"
    PAPER_TRADING = "paper_trading"
    WALK_FORWARD = "walk_forward"
    BOOTSTRAP = "bootstrap"


class MetricType(Enum):
    """Metric category identifiers."""

    RETURN = "return"
    RISK = "risk"
    EFFICIENCY = "efficiency"
    STABILITY = "stability"
    BEHAVIORAL = "behavioral"

    DRAWDOWN = "drawdown"
    CORRELATION = "correlation"
    TIMING = "timing"
    DIVERSIFICATION = "diversification"
    LIQUIDITY = "liquidity"

    OVERALL = "overall"
