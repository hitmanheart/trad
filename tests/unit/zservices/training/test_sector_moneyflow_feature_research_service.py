"""
文件路径：tests/unit/zservices/training/test_sector_moneyflow_feature_research_service.py
文件名：test_sector_moneyflow_feature_research_service.py
文件职责：验证板块资金流候选字段 research-only 初筛逻辑，确保 ICIR 只做第一层科学筛选而不替代最终回测。
"""

from __future__ import annotations

import numpy as np

from zservices.training.sector_moneyflow_feature_research_service import (
    build_sector_moneyflow_feature_research_snapshot_from_parts,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_number(value: object) -> int | float:
    assert isinstance(value, (int, float))
    return value


def _build_research_parts() -> tuple[list[str], dict[str, list[np.ndarray]], dict[str, dict[str, list[np.ndarray]]], dict[str, list[str]]]:
    feature_cols = [
        "industry_flow_balance_ratio",
        "industry_net_amount_per_company",
        "industry_net_amount_rate",
        "industry_moneyflow_strength",
        "sector_heat_strength",
    ]
    groups: list[np.ndarray] = []
    future_5d: list[np.ndarray] = []
    dates: list[str] = []
    for idx in range(24):
        base = np.arange(12, dtype=float)
        candidate = base + idx * 0.5
        candidate_2 = np.cos(base + idx) * 0.2
        deprecated_rate = np.full(12, np.nan, dtype=float)
        deprecated_strength = np.zeros(12, dtype=float)
        baseline = np.sin(base + idx) * 0.3
        groups.append(
            np.column_stack(
                [
                    candidate,
                    candidate_2,
                    deprecated_rate,
                    deprecated_strength,
                    baseline,
                ]
            )
        )
        perturb = np.asarray([0.0, 0.015, -0.015, 0.01, -0.01, 0.02, -0.02, 0.012, -0.012, 0.0, 0.006, -0.006])
        future = candidate * 0.01 + perturb * (1.0 if idx % 2 == 0 else 0.7) + 0.001
        future_5d.append(future)
        dates.append(f"2026-03-{idx + 1:02d}")

    future_parts = {
        "val": {
            "5d": future_5d,
            "10d": [arr * 1.1 for arr in future_5d],
            "20d": [arr * 1.2 for arr in future_5d],
            "60d": [arr * 1.5 for arr in future_5d],
        }
    }
    return feature_cols, {"val": groups}, future_parts, {"val": dates}


def test_build_sector_moneyflow_feature_research_snapshot_from_parts_marks_candidate_and_deprecated() -> None:
    feature_cols, parts_X, future_return_parts, group_as_of_dates = _build_research_parts()

    snapshot = build_sector_moneyflow_feature_research_snapshot_from_parts(
        as_of_date="2026-04-06",
        feature_cols=feature_cols,
        parts_X=parts_X,
        future_return_parts=future_return_parts,
        group_as_of_dates=group_as_of_dates,
        include_splits=("val",),
        topk=3,
    )

    features = _require_object(snapshot["features"])
    candidate = _require_object(features["industry_flow_balance_ratio"])
    candidate_screening = _require_object(candidate["screening"])
    assert candidate_screening["status"] == "promising"
    assert candidate_screening["data_ready"] is True
    assert candidate_screening["signal_ready"] is True
    assert _require_number(candidate_screening["best_abs_rank_ic_mean"]) > 0.9
    assert _require_number(candidate_screening["best_abs_ic_ir"]) > 0.1
    assert candidate_screening["tail_risk_warning"] is False

    deprecated = _require_object(features["industry_net_amount_rate"])
    deprecated_screening = _require_object(deprecated["screening"])
    assert deprecated_screening["status"] == "invalid_data"
    assert deprecated_screening["data_ready"] is False

    strength = _require_object(features["industry_moneyflow_strength"])
    strength_screening = _require_object(strength["screening"])
    assert strength_screening["status"] == "invalid_data"

    window_summary = _require_object(snapshot["window_summary"])
    assert window_summary["group_days_total"] == 24
    redundancy_spearman = _require_object(snapshot["redundancy_spearman"])
    assert "industry_flow_balance_ratio" in redundancy_spearman
