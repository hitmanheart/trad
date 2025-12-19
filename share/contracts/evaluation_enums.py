from __future__ import annotations

from enum import Enum


class EvaluatorType(Enum):
    """Evaluator type identifiers."""

    SSOT = "ssot_evaluator"
    BACKTEST = "backtest_engine"
    AUTOGEN = "autogen_evaluator"
    UNIFIED = "unified_evaluator"
    RL_UNIFIED = "rl_unified_evaluator"
    SUPERVISED_UNIFIED = "supervised_unified_evaluator"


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
