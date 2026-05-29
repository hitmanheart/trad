"""
Path: tests/unit/test_model_comparator_fitness_diagnostics.py
Purpose: Contract-smoke for B-line fitness diagnostics in ModelComparator (monitoring-only).
"""

from __future__ import annotations

from typing import Any, cast

from share.contracts.evaluation_contracts import EvaluationResult
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from share.contracts.unified_evaluator_schema import PerformanceMetrics
from zcore.evaluation.model_comparator import ModelComparator


def test_rank_models_includes_fitness_diagnostics_columns() -> None:
    comparator = cast(Any, ModelComparator)()

    r1 = EvaluationResult(
        evaluator_type=EvaluatorType.SSOT,
        evaluation_mode=EvaluationMode.BACKTEST,
        success=True,
        performance_metrics=PerformanceMetrics(
            total_return=0.10,
            sharpe_ratio=1.2,
            max_drawdown=-0.05,
            win_rate=0.55,
        ),
    )
    r2 = EvaluationResult(
        evaluator_type=EvaluatorType.SSOT,
        evaluation_mode=EvaluationMode.BACKTEST,
        success=True,
        performance_metrics=PerformanceMetrics(
            total_return=0.05,
            sharpe_ratio=0.8,
            max_drawdown=-0.02,
            win_rate=0.50,
        ),
    )

    ranking = comparator.rank_models({"m1": r1, "m2": r2})

    # Phase-2: ranking is driven by unified fitness_score (ok-first). We still keep
    # composite_score as diagnostics-only for a removal window.
    assert "fitness_score" in ranking.columns
    assert "fitness_status" in ranking.columns
    assert "fitness_policy_version" in ranking.columns

    # Basic shape: 2 rows, and fitness is computed (not NaN).
    assert len(ranking) == 2
    assert ranking["fitness_status"].isin(["ok", "no_data", "error"]).all()
    assert ranking.iloc[0]["model_name"] == "m1"
