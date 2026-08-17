"""
文件路径：tests/unit/zservices/training/test_stock_selection_factor_governance_service.py
文件名：test_stock_selection_factor_governance_service.py
文件职责：验证 ICIR 特征组治理只读层的最小契约，避免后续变成自动删因子的裁决器。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.training.stock_selection_factor_governance_service import (
    generate_stock_selection_factor_governance,
)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_mapping_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_mapping(item) for item in value]


def test_generate_stock_selection_factor_governance_reads_feature_group_history(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selection_quality_history"
    _write_json(
        history_dir / "2026-03-14_quality_old.json",
        {
            "generated_at": "2026-03-14T10:00:00Z",
            "as_of_date": "2026-03-14",
            "window_start": "2026-02-01",
            "window_end": "2026-03-14",
            "source": "training_manifest_full_features",
            "execution_mode": "training_manifest_replay",
            "feature_set_version": "stock_selection_features_v5",
            "label_family_version": "label_demo",
            "training_profile_id": "profile_demo",
            "by_trader": {
                "stable": {
                    "feature_group_ic_by_horizon": {
                        "5d": {
                            "stock_daily_state": {"feature_count": 17, "rank_ic_mean": 0.03, "ic_ir": 0.8, "positive_rate": 0.6},
                            "fundamental_snapshot": {"feature_count": 7, "rank_ic_mean": -0.01, "ic_ir": -0.3, "positive_rate": 0.4},
                        }
                    }
                }
            },
        },
    )
    _write_json(
        history_dir / "2026-03-14_quality_new.json",
        {
            "generated_at": "2026-03-14T12:00:00Z",
            "as_of_date": "2026-03-14",
            "window_start": "2026-02-01",
            "window_end": "2026-03-14",
            "source": "training_manifest_full_features",
            "execution_mode": "training_manifest_replay",
            "design_version": "stock_selection_quality_service_v2_same_day_adjusted_ohlc",
            "metadata": {
                "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
                "derived_readout_eligible": True,
            },
            "feature_set_version": "stock_selection_features_v5",
            "label_family_version": "label_demo",
            "training_profile_id": "profile_demo",
            "by_trader": {
                "stable": {
                    "feature_group_ic_by_horizon": {
                        "5d": {
                            "stock_daily_state": {"feature_count": 17, "rank_ic_mean": 0.05, "ic_ir": 1.2, "positive_rate": 0.7},
                            "fundamental_snapshot": {"feature_count": 7, "rank_ic_mean": -0.02, "ic_ir": -0.4, "positive_rate": 0.3},
                        }
                    }
                }
            },
        },
    )
    _write_json(
        history_dir / "2026-03-14_quality_diagnostic.json",
        {
            "generated_at": "2026-03-14T13:00:00Z",
            "as_of_date": "2026-03-14",
            "window_start": "2026-02-01",
            "window_end": "2026-03-14",
            "source": "training_manifest_full_features",
            "execution_mode": "training_manifest_replay",
            "feature_set_version": "stock_selection_features_v5",
            "label_family_version": "label_demo",
            "training_profile_id": "profile_demo",
            "metadata": {"derived_readout_eligible": False},
            "by_trader": {},
        },
    )
    _write_json(
        runtime_dir / "market_env_regime_similarity_last.json",
        {
            "as_of_date": "2026-03-14",
            "target_regime": {
                "probability_market_top1": "trend_up",
                "probability_market_top1_probability": 0.72,
                "probability_market_top2_margin": 0.42,
                "probability_market_top2_margin_scope": "legacy_cross_axis_five_label_compatibility",
                "probability_direction_top1": "trend_up",
                "probability_direction_top2_margin": 0.68,
                "probability_volatility_top1": "low_volatility",
                "probability_volatility_top2_margin": 0.30,
                "probability_combined_state": "trend_up+low_volatility",
            },
        },
    )

    payload = generate_stock_selection_factor_governance(runtime_dir=runtime_dir, write=True)
    summary = _require_mapping(payload["summary"])
    current_market_context = _require_mapping(payload["current_market_context"])
    group_rollups = _require_mapping_rows(payload["group_rollups"])
    detail_rows = _require_mapping_rows(payload["detail_rows"])

    assert payload["status"] == "ok"
    assert summary["deduped_snapshot_count"] == 1
    assert summary["feature_group_snapshot_count"] == 1
    assert current_market_context["probability_market_top1"] == "trend_up"
    assert current_market_context["probability_market_top1_probability"] == 0.72
    assert current_market_context["probability_direction_top1"] == "trend_up"
    assert current_market_context["probability_volatility_top1"] == "low_volatility"
    assert current_market_context["probability_combined_state"] == "trend_up+low_volatility"
    groups = {row["group_name"]: row for row in group_rollups}
    assert "stock_daily_state" in groups
    assert groups["stock_daily_state"]["readonly_governance_code"] in {
        "keep_observe",
        "mixed_observe",
        "non_default_group",
    }
    detail_rows_by_key = {(row["group_name"], row["trader_type"], row["horizon"]): row for row in detail_rows}
    assert detail_rows_by_key[("stock_daily_state", "stable", "5d")]["avg_rank_ic_mean"] == 0.05
    assert detail_rows_by_key[("fundamental_snapshot", "stable", "5d")]["readonly_governance_code"] in {
        "degrade_watch",
        "mixed_observe",
        "non_default_group",
    }
    assert (runtime_dir / "stock_selection_factor_governance_last.json").exists()
    assert list((runtime_dir / "stock_selection_factor_governance_history").glob("*.json"))


def test_generate_stock_selection_factor_governance_handles_missing_history(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    payload = generate_stock_selection_factor_governance(runtime_dir=runtime_dir, write=True)

    assert payload["status"] == "missing_stock_selection_quality_history"
    assert payload["group_rollups"] == []
