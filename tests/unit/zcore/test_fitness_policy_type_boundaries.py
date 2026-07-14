"""
文件路径：tests/unit/zcore/test_fitness_policy_type_boundaries.py
文件名：test_fitness_policy_type_boundaries.py
文件职责：保护 FitnessPolicy 的输入/输出类型边界，同时锁住 monitoring-only scoring 基本行为。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import get_type_hints

import pytest

from share.contracts.unified_evaluator_schema import PerformanceMetrics
from zcore.evaluation.fitness_policy import (
    FitnessPolicyConfig,
    FitnessScoreResult,
    JsonDict,
    compute_trading_fitness,
)


def test_fitness_policy_annotations_use_mapping_and_json_dict() -> None:
    hints = get_type_hints(compute_trading_fitness)

    assert hints["metrics"] == PerformanceMetrics | Mapping[str, object] | None
    assert hints["data_quality"] == Mapping[str, object] | None
    assert get_type_hints(FitnessScoreResult)["breakdown"] == JsonDict


def test_fitness_policy_mapping_input_keeps_score_components() -> None:
    result = compute_trading_fitness(
        {
            "total_return": 0.10,
            "sharpe_ratio": 1.0,
            "max_drawdown": -0.05,
            "win_rate": 0.60,
            "profit_factor": 1.5,
            "volatility": 0.20,
        },
        data_quality={"data_quality_score": 0.8, "universe_drop_ratio": 0.25},
    )

    assert result.status == "ok"
    assert result.policy_version_id == "fitness_v1"
    assert result.raw_score > 0.0
    assert result.score == pytest.approx(result.raw_score * 0.6)
    assert result.breakdown["missing_fields"] == []


def test_fitness_policy_mapping_missing_weighted_metric_is_no_data() -> None:
    result = compute_trading_fitness(
        {
            "total_return": 0.10,
            "sharpe_ratio": 1.0,
            "max_drawdown": -0.05,
        }
    )

    assert result.status == "no_data"
    assert result.reason == "missing_required_metrics"
    assert result.breakdown["missing_fields"] == ["win_rate", "profit_factor"]


def test_fitness_policy_mapping_explicit_zero_metrics_remain_valid() -> None:
    result = compute_trading_fitness(
        {
            "total_return": 0.0,
            "sharpe_ratio": 0.0,
            "max_drawdown": 0.0,
            "win_rate": 0.0,
            "profit_factor": 0.0,
        }
    )

    assert result.status == "ok"
    assert result.score == 0.0


def test_fitness_policy_mapping_does_not_require_zero_weight_metric() -> None:
    result = compute_trading_fitness(
        {
            "total_return": 0.10,
            "sharpe_ratio": 1.0,
            "max_drawdown": -0.05,
            "win_rate": 0.60,
            "profit_factor": 1.5,
        },
        policy=FitnessPolicyConfig(w_volatility=0.0),
    )

    assert result.status == "ok"
