"""
文件路径：tests/unit/zservices/training/test_feature_coverage_gate.py
文件名：test_feature_coverage_gate.py
文件职责：验证"新增特征 non-NaN 覆盖率门禁"（fix-xuangu-2 DoD）的计算与 fail-fast 行为。
"""

from __future__ import annotations

import numpy as np


def test_evaluate_new_feature_coverage_gate_passes_when_new_features_covered() -> None:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import evaluate_new_feature_coverage_gate

    feature_cols = ("f1", "f2", "new1")
    base_cols = ("f1", "f2")
    # new1 is fully covered -> pass
    X = np.asarray(
        [
            [1.0, 2.0, 3.0],
            [1.0, 2.0, 4.0],
            [1.0, 2.0, 5.0],
            [1.0, 2.0, 6.0],
        ],
        dtype=float,
    )
    out = evaluate_new_feature_coverage_gate(X=X, feature_cols=feature_cols, base_feature_cols=base_cols, min_non_nan_ratio=0.5)
    assert bool(out.get("passed")) is True
    assert out.get("failing_new_features") == []


def test_evaluate_new_feature_coverage_gate_fails_when_new_features_too_missing() -> None:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import evaluate_new_feature_coverage_gate

    feature_cols = ("f1", "f2", "new1")
    base_cols = ("f1", "f2")
    # new1 has 1 non-NaN out of 4 -> 0.25 < 0.5 -> fail
    X = np.asarray(
        [
            [1.0, 2.0, np.nan],
            [1.0, 2.0, np.nan],
            [1.0, 2.0, np.nan],
            [1.0, 2.0, 6.0],
        ],
        dtype=float,
    )
    out = evaluate_new_feature_coverage_gate(X=X, feature_cols=feature_cols, base_feature_cols=base_cols, min_non_nan_ratio=0.5)
    assert bool(out.get("passed")) is False
    failing = out.get("failing_new_features")
    assert isinstance(failing, list) and len(failing) == 1
    assert failing[0]["feature"] == "new1"


def test_evaluate_new_feature_coverage_gate_skips_candidate_features_from_registry() -> None:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import evaluate_new_feature_coverage_gate

    feature_cols = ("f1", "f2", "active1", "candidate1")
    base_cols = ("f1", "f2")
    registry = {
        "active1": {
            "status": "active",
            "readiness_status": "ready",
            "coverage_gate_required": True,
        },
        "candidate1": {
            "status": "candidate",
            "readiness_status": "partial",
            "coverage_gate_required": False,
        },
    }
    X = np.asarray(
        [
            [1.0, 2.0, 3.0, np.nan],
            [1.0, 2.0, 4.0, np.nan],
            [1.0, 2.0, 5.0, np.nan],
            [1.0, 2.0, 6.0, np.nan],
        ],
        dtype=float,
    )
    out = evaluate_new_feature_coverage_gate(
        X=X,
        feature_cols=feature_cols,
        base_feature_cols=base_cols,
        min_non_nan_ratio=0.5,
        feature_supply_registry=registry,
    )
    assert bool(out.get("passed")) is True
    assert out.get("gated_new_feature_cols") == ["active1"]
    skipped = out.get("skipped_new_features")
    assert isinstance(skipped, list) and len(skipped) == 1
    assert skipped[0]["feature"] == "candidate1"
