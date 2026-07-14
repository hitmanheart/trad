"""
文件路径：tests/unit/share/contracts/test_stock_selection_quality_contracts.py
文件名：test_stock_selection_quality_contracts.py
文件职责：
- 验证 IC/IR 选股质量契约字段与序列化口径稳定；
- 防止后续 manifest、UI、索引消费到漂移字段。
"""

from __future__ import annotations

from typing import Any, cast

from share.contracts.model_version_contracts import STOCK_SELECTION_QUALITY_SCHEMA_VERSION
from share.contracts.stock_selection_quality_contracts import (
    CandidatePoolStats,
    DecileSpreadSummary,
    FeatureGroupICSummary,
    HorizonICSummary,
    StockSelectionQualitySnapshot,
    TopKQualitySummary,
    TraderQualitySnapshot,
)


def test_stock_selection_quality_schema_version_is_stable() -> None:
    assert STOCK_SELECTION_QUALITY_SCHEMA_VERSION == "stock_selection_quality_v1"


def test_stock_selection_quality_snapshot_round_trip_preserves_nested_fields() -> None:
    snapshot = StockSelectionQualitySnapshot(
        quality_run_id="quality_20260405_001",
        generated_at="2026-04-05T12:00:00+00:00",
        as_of_date="2026-04-04",
        window_start="2026-01-01",
        window_end="2026-04-04",
        design_version="stock_selection_lgbm_fix_lgbm_2_v1",
        feature_set_version="stock_selection_features_v5",
        label_family_version="label_v7",
        training_profile_id="stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        canonical_horizons_days=[5, 10, 20, 60],
        execution_mode="weekly_auto",
        source="ssot_cross_section_ranker_groups",
        by_trader={
            "stable": TraderQualitySnapshot(
                trader_type="stable",
                candidate_pool_stats=CandidatePoolStats(
                    avg_candidate_count=38.5,
                    min_candidate_count=25,
                    max_candidate_count=52,
                    coverage_days=13,
                    total_window_days=13,
                ),
                rank_ic_by_horizon={
                    "5d": HorizonICSummary(
                        horizon_days=5,
                        rank_ic_mean=0.031,
                        rank_ic_std=0.08,
                        ic_ir=0.3875,
                        positive_rate=0.62,
                        coverage=1.0,
                        sample_days=13,
                    )
                },
                decile_spread_by_horizon={
                    "5d": DecileSpreadSummary(
                        horizon_days=5,
                        top_decile_avg_return=0.021,
                        bottom_decile_avg_return=-0.012,
                        spread=0.033,
                        monotonicity=0.77,
                    )
                },
                topk_quality_by_horizon={
                    "5d": TopKQualitySummary(
                        horizon_days=5,
                        k=10,
                        avg_return=0.018,
                        positive_rate=0.70,
                        q10_return=-0.025,
                        max_loss=-0.042,
                        avg_max_drawdown=0.051,
                        worst_max_drawdown=0.113,
                    )
                },
                feature_group_ic_by_horizon={
                    "5d": {
                        "technical": FeatureGroupICSummary(
                            group_name="technical",
                            horizon_days=5,
                            feature_count=12,
                            rank_ic_mean=0.028,
                            ic_ir=0.35,
                            positive_rate=0.61,
                        )
                    }
                },
                ic_decay_summary="short_term_dominant",
                diagnostics={"quality_window_sample_days": 13},
            )
        },
        metadata={
            "feature_group_mapping_source": "stock_selection_feature_supply_registry",
            "ui_ready": False,
        },
    )

    payload = snapshot.to_dict()
    restored = StockSelectionQualitySnapshot.from_dict(cast(dict[str, Any], payload))

    assert payload["schema_version"] == STOCK_SELECTION_QUALITY_SCHEMA_VERSION
    assert restored.schema_version == STOCK_SELECTION_QUALITY_SCHEMA_VERSION
    assert restored.execution_mode == "weekly_auto"
    assert restored.canonical_horizons_days == [5, 10, 20, 60]
    assert "stable" in restored.by_trader
    assert restored.by_trader["stable"].rank_ic_by_horizon["5d"].ic_ir == 0.3875
    assert restored.by_trader["stable"].topk_quality_by_horizon["5d"].k == 10
    assert restored.by_trader["stable"].topk_quality_by_horizon["5d"].avg_max_drawdown == 0.051
    assert restored.by_trader["stable"].topk_quality_by_horizon["5d"].worst_max_drawdown == 0.113
    assert restored.by_trader["stable"].feature_group_ic_by_horizon["5d"]["technical"].feature_count == 12


def test_stock_selection_quality_snapshot_from_minimal_payload_uses_safe_defaults() -> None:
    restored = StockSelectionQualitySnapshot.from_dict(
        {
            "quality_run_id": "quality_minimal",
            "generated_at": "2026-04-05T00:00:00+00:00",
            "as_of_date": "2026-04-04",
            "window_start": "2026-04-01",
            "window_end": "2026-04-04",
            "design_version": "dv",
            "feature_set_version": "fv",
            "label_family_version": "lv",
            "training_profile_id": "tp",
        }
    )

    assert restored.schema_version == STOCK_SELECTION_QUALITY_SCHEMA_VERSION
    assert restored.canonical_horizons_days == []
    assert restored.execution_mode == "manual"
    assert restored.source == "ssot_cross_section_ranker_groups"
    assert restored.by_trader == {}
    assert restored.metadata == {}
