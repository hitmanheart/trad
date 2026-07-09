"""
文件路径：tests/unit/zcore/test_constraint_handler_type_boundaries.py
文件名：test_constraint_handler_type_boundaries.py
主要功能/职责：约束 ConstraintHandler 的指标、详情和历史记录类型边界，同时锁住约束判断/修复/惩罚行为。
"""

from __future__ import annotations

import inspect
from collections.abc import Mapping

import pytest

from zcore.algorithms.constraint_handler import ConstraintHandler, JsonDict, ViolationRecord


def test_constraint_handler_public_annotations_use_object_payload_boundaries() -> None:
    is_valid_signature = inspect.signature(ConstraintHandler.is_valid)
    repair_signature = inspect.signature(ConstraintHandler.repair_strategy)
    summary_signature = inspect.signature(ConstraintHandler.get_violation_summary)
    history_signature = inspect.signature(ConstraintHandler.get_violation_history)

    assert is_valid_signature.parameters["strategy_metrics"].annotation == Mapping[str, float]
    assert repair_signature.parameters["strategy_params"].annotation == JsonDict
    assert summary_signature.return_annotation == JsonDict
    assert history_signature.return_annotation == list[ViolationRecord]


def test_constraint_handler_detects_repairs_and_summarizes_violations() -> None:
    handler = ConstraintHandler()
    metrics = {
        "max_drawdown": 0.30,
        "sharpe_ratio": 0.8,
        "annualized_return": 0.1,
        "turnover_rate": 1.0,
        "avg_holding_period": 3.0,
        "var_95": -0.05,
    }
    params = {"position_size": 0.5, "concentration": 0.4}
    repair_params: JsonDict = dict(params)

    is_valid, violations, details = handler.is_valid(metrics, params)

    assert is_valid is False
    assert violations == ["max_drawdown_exceeded", "position_size_exceeded"]
    assert details["max_drawdown"] == {
        "actual": 0.30,
        "limit": 0.25,
        "excess": pytest.approx(0.05),
    }

    repaired, repaired_all = handler.repair_strategy(repair_params, violations, details)
    assert repaired["position_size"] == pytest.approx(0.27)
    assert repaired_all is False

    penalized = handler.calculate_penalty_fitness(
        1.0,
        ["position_size_exceeded"],
        {"position_size_exceeded": {"excess": 0.2, "limit": 0.3}},
    )
    assert 0.0 < penalized < 1.0

    summary = handler.get_violation_summary()
    assert summary["total_violations"] == 2
    assert summary["total_strategies_checked"] == 1
    assert summary["most_common_violation"] in violations
    assert handler.get_violation_history()[0]["params"] == params
