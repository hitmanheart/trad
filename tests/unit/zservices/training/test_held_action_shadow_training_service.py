"""
文件路径：tests/unit/zservices/training/test_held_action_shadow_training_service.py
文件名：test_held_action_shadow_training_service.py
文件职责：
- 验证监督式 `held_action_score shadow` 能基于归档/official 样本训练最小模型；
- 验证训练失败时会保留上一版成功 shadow 元数据，避免读板消费者失明。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_type_hints

import pandas as pd
import pytest

from zservices.training.held_action_shadow_shared import (
    apply_formal_action_hint_target_shaping,
    build_held_action_feature_row,
    build_held_action_shadow_label,
    default_feature_cols_for_trader,
    runtime_relative,
)
from zservices.training.held_action_shadow_training_service import (
    HeldActionTrainingSampleRow,
    _build_success_shadow_metadata,
    _collect_training_rows,
    _resolve_previous_shadow_metadata,
    _summarise_learning_intent_independent_producer_shadow_readiness,
    _summarise_learning_intent_successor_candidate_readiness,
    _summarise_strength_explanation_contract_readiness,
    discover_default_reports_roots,
    load_previous_training_summary,
    train_held_action_shadow_supervised,
)


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    result: dict[str, object] = {}
    for key, item in value.items():
        assert isinstance(key, str)
        result[key] = item
    return result


def _require_mapping_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_mapping(item) for item in value]


def _require_string(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_float(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _fake_report(as_of_date: str, trader_type: str, symbol: str, action_hint: str) -> dict[str, object]:
    return {
        "status": "ok",
        "per_trader": {
            trader_type: {
                "actions": [
                    {
                        "symbol": symbol,
                        "action_hint": action_hint,
                        "confidence_0_1": 0.7,
                        "urgency_0_1": 0.4,
                        "strength_explanation_owner": "effective_scores_rank_based_strength_supplier",
                        "strength_explanation_owner_status": "replacement_strength_supplier_fields_retained",
                        "strength_explanation_source": "effective_scores_rank_based",
                        "effective_scores_strength_consumer_source": "effective_scores_rank_based_strength_fields_only",
                        "effective_scores_strength_consumer_status": "rank_based_strength_fields_applied",
                        "strength_explanation_contract": {
                            "strength_explanation_owner": "effective_scores_rank_based_strength_supplier",
                            "strength_explanation_owner_status": "replacement_strength_supplier_fields_retained",
                            "strength_explanation_source": "effective_scores_rank_based",
                            "effective_scores_strength_consumer_source": "effective_scores_rank_based_strength_fields_only",
                            "effective_scores_strength_consumer_status": "rank_based_strength_fields_applied",
                            "legacy_strength_values_retained": True,
                        },
                        "learning_intent_successor_candidate_readonly_trace": {
                            "status": "readable_not_released",
                            "consumer": "held_action_shadow_training_samples",
                            "contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
                            "candidate_sample_complete": True,
                            "candidate_local_intended_target_position_before_position_sizing": 0.18,
                            "candidate_local_urgency_before_rebalance_scheduler": 0.72,
                            "candidate_local_action_intent_before_h3_team_gate_orders": action_hint,
                            "release_allowed_now": False,
                            "used_for_behavior": False,
                            "feature_cols_or_labels_changed": False,
                        },
                        "learning_intent_independent_producer_shadow_trace": {
                            "status": "independent_producer_shadow_readable_not_released",
                            "consumer": "held_action_shadow_training_samples",
                            "contract_id": "learning_intent_independent_producer_shadow_v1",
                            "candidate_sample_complete": True,
                            "candidate_local_intended_target_position_before_position_sizing": 0.16,
                            "candidate_local_urgency_before_rebalance_scheduler": 0.64,
                            "candidate_local_action_intent_before_h3_team_gate_orders": action_hint,
                            "release_allowed_now": False,
                            "used_for_behavior": False,
                            "feature_cols_or_labels_changed": False,
                            "reward_observation_action_space_training_label_changed": False,
                        },
                        "signal_metrics": {"raw_strength": 0.7},
                        "snapshot_metrics": {
                            "current_position_ratio": 0.15,
                            "avg_cost": 10.0,
                            "sellable_shares": 1000.0,
                            "style_metrics": {"trend_strength": 0.2, "repair_bias": 0.1},
                        },
                    }
                ]
            }
        },
    }


def _fake_report_trader_payload(as_of_date: str, trader_type: str, symbol: str, action_hint: str) -> dict[str, object]:
    report = _fake_report(as_of_date, trader_type, symbol, action_hint)
    per_trader = _require_mapping(report["per_trader"])
    return _require_mapping(per_trader[trader_type])


def test_held_action_shadow_metadata_contract_is_typed() -> None:
    build_hints = get_type_hints(_build_success_shadow_metadata)
    load_hints = get_type_hints(load_previous_training_summary)
    resolve_hints = get_type_hints(_resolve_previous_shadow_metadata)

    success_meta = _build_success_shadow_metadata(
        job_id="job_demo",
        artifact_path="runtime_data/held_action_shadow_supervised/job_demo.json",
        trained_at="2026-04-19T10:00:00+08:00",
    )
    previous_meta = _resolve_previous_shadow_metadata(success_meta)

    assert build_hints["return"].__name__ == "HeldActionShadowMetadata"
    assert load_hints["return"].__args__ == (str, object)
    assert resolve_hints["return"].__args__[0].__name__ == "HeldActionShadowMetadata"
    assert success_meta["held_action_shadow_version_id"] == "supervised_shadow::job_demo"
    assert previous_meta is not None
    assert previous_meta["held_action_shadow_status"] == "stale_previous_version_kept"


def test_held_action_shadow_readiness_contracts_are_typed() -> None:
    collect_hints = get_type_hints(_collect_training_rows)
    strength_hints = get_type_hints(_summarise_strength_explanation_contract_readiness)
    successor_hints = get_type_hints(_summarise_learning_intent_successor_candidate_readiness)
    independent_hints = get_type_hints(_summarise_learning_intent_independent_producer_shadow_readiness)

    report = _require_mapping(_fake_report("2026-03-01", "trend", "600001.SH", "keep"))
    per_trader = _require_mapping(report["per_trader"])
    trend_payload = _require_mapping(per_trader["trend"])
    trend_actions = _require_mapping_rows(trend_payload["actions"])
    rows: list[HeldActionTrainingSampleRow] = [
        {
            "reports_root": "runtime_data/reports",
            "as_of_date": "2026-03-01",
            "trader_type": "trend",
            "action_row": trend_actions[0],
        }
    ]

    strength = _summarise_strength_explanation_contract_readiness(rows)
    successor = _summarise_learning_intent_successor_candidate_readiness(rows)
    independent = _summarise_learning_intent_independent_producer_shadow_readiness(rows)

    assert collect_hints["return"].__args__[1].__name__ == "HeldActionTrainingSampleStats"
    assert strength_hints["return"].__name__ == "StrengthExplanationContractReadiness"
    assert successor_hints["return"].__name__ == "LearningIntentSuccessorCandidateReadiness"
    assert independent_hints["return"].__name__ == "LearningIntentIndependentProducerShadowReadiness"
    assert strength["status"] == "owner_source_contract_read_ready"
    assert successor["consumer"] == "held_action_shadow_training_samples"
    assert independent["release_allowed_now"] is False


def test_train_held_action_shadow_supervised_trains_models_and_writes_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reports_root = tmp_path / "reports" / "trader_plans"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    for day in range(1, 31):
        (reports_root / f"2026-03-{day:02d}").mkdir(parents=True, exist_ok=True)

    def _fake_generate(**kwargs: object) -> dict[str, object]:
        assert kwargs["evidence_mode"] == "diagnostic"
        as_of_date = _require_string(kwargs["as_of_date"])
        if int(as_of_date[-2:]) % 2 == 0:
            return {
                "per_trader": {
                    "trend": _fake_report_trader_payload(as_of_date, "trend", f"600{as_of_date[-2:]}.SH", "keep"),
                    "explorer": _fake_report_trader_payload(as_of_date, "explorer", f"300{as_of_date[-2:]}.SZ", "exit"),
                }
            }
        return {
            "per_trader": {
                "trend": _fake_report_trader_payload(as_of_date, "trend", f"600{as_of_date[-2:]}.SH", "reduce"),
                "explorer": _fake_report_trader_payload(as_of_date, "explorer", f"300{as_of_date[-2:]}.SZ", "keep"),
            }
        }

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.generate_held_action_score_report",
        _fake_generate,
    )
    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.load_ohlcv_df_for_shadow",
        lambda **kwargs: pd.DataFrame(
            {
                "close": [10 + i * 0.05 for i in range(80)],
                "high": [10.2 + i * 0.05 for i in range(80)],
                "low": [9.8 + i * 0.05 for i in range(80)],
                "volume": [1000 + i * 10 for i in range(80)],
                "amount": [5000 + i * 30 for i in range(80)],
            },
            index=pd.date_range("2026-01-01", periods=80, freq="B"),
        ),
    )

    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=[reports_root],
        job_id="held_shadow_job_demo",
        selected_traders=["trend", "explorer"],
        sample_window_months=18,
        min_train_rows_per_trader=8,
    )

    assert result["success"] is True
    assert result["status"] == "supervised_shadow_trained"
    meta = _require_mapping(result["resolved_shadow_metadata"])
    assert meta["held_action_source_mode"] == "supervised_shadow"
    assert meta["held_action_shadow_version_id"] == "supervised_shadow::held_shadow_job_demo"
    artifact_path = runtime_dir / _require_string(meta["held_action_shadow_artifact_path"]).replace("runtime_data/", "", 1)
    assert artifact_path.exists()
    artifact_payload = _require_mapping(json.loads(artifact_path.read_text(encoding="utf-8")))
    assert artifact_payload["label_version"] == "held_action_shadow_label_hold_quality_v3"
    sample_stats = _require_mapping(result["sample_stats"])
    readiness = _require_mapping(sample_stats["strength_explanation_contract_readiness"])
    assert readiness["status"] == "owner_source_contract_read_ready"
    assert readiness["owner_source_ready_count"] == readiness["sample_count"]
    assert readiness["old_strength_values_still_required"] is True
    assert readiness["feature_cols_or_labels_changed"] is False
    artifact_sample_stats = _require_mapping(artifact_payload["sample_stats"])
    artifact_strength_readiness = _require_mapping(artifact_sample_stats["strength_explanation_contract_readiness"])
    assert artifact_strength_readiness["status"] == (
        "owner_source_contract_read_ready"
    )
    intent_readiness = _require_mapping(sample_stats["learning_intent_successor_candidate_readiness"])
    assert intent_readiness["status"] == "readonly_candidate_read_ready"
    assert intent_readiness["consumer"] == "held_action_shadow_training_samples"
    assert intent_readiness["readonly_candidate_readable_count"] == intent_readiness["sample_count"]
    assert intent_readiness["used_for_behavior_count"] == 0
    assert intent_readiness["release_allowed_now"] is False
    assert intent_readiness["old_rl_intent_fields_still_required"] is True
    assert intent_readiness["feature_cols_or_labels_changed"] is False
    assert intent_readiness["reward_observation_action_space_training_label_changed"] is False
    artifact_intent_readiness = _require_mapping(artifact_sample_stats["learning_intent_successor_candidate_readiness"])
    assert artifact_intent_readiness["status"] == (
        "readonly_candidate_read_ready"
    )
    independent_readiness = _require_mapping(sample_stats["learning_intent_independent_producer_shadow_readiness"])
    assert independent_readiness["status"] == "independent_shadow_read_ready"
    assert independent_readiness["consumer"] == "held_action_shadow_training_samples"
    assert independent_readiness["independent_shadow_readable_count"] == independent_readiness["sample_count"]
    assert independent_readiness["used_for_behavior_count"] == 0
    assert independent_readiness["forbidden_source_present_count"] == 0
    assert independent_readiness["release_allowed_now"] is False
    assert independent_readiness["old_rl_intent_fields_still_required"] is True
    assert independent_readiness["feature_cols_or_labels_changed"] is False
    assert independent_readiness["reward_observation_action_space_training_label_changed"] is False
    artifact_independent_readiness = _require_mapping(
        artifact_sample_stats["learning_intent_independent_producer_shadow_readiness"]
    )
    assert artifact_independent_readiness["status"] == (
        "independent_shadow_read_ready"
    )
    models = _require_mapping_rows(result["models"])
    assert any(item["trader_type"] == "trend" and item["success"] for item in models)
    assert any(item["trader_type"] == "explorer" and item["success"] for item in models)
    assert (runtime_dir / "tmp" / "held_action_shadow_training_last.json").exists()


def test_train_held_action_shadow_supervised_unifies_four_traders_with_readiness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reports_root = tmp_path / "reports" / "trader_plans"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    for day in range(1, 21):
        (reports_root / f"2026-03-{day:02d}").mkdir(parents=True, exist_ok=True)

    def _fake_generate(**kwargs: object) -> dict[str, object]:
        assert kwargs["evidence_mode"] == "diagnostic"
        as_of_date = _require_string(kwargs["as_of_date"])
        return {
            "per_trader": {
                "trend": _fake_report_trader_payload(as_of_date, "trend", f"600{as_of_date[-2:]}.SH", "keep"),
                "explorer": _fake_report_trader_payload(as_of_date, "explorer", f"300{as_of_date[-2:]}.SZ", "exit"),
                "stable": {"actions": []},
                "opportunistic": {"actions": []},
            }
        }

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.generate_held_action_score_report",
        _fake_generate,
    )
    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.load_ohlcv_df_for_shadow",
        lambda **kwargs: pd.DataFrame(
            {
                "close": [10 + i * 0.05 for i in range(80)],
                "high": [10.2 + i * 0.05 for i in range(80)],
                "low": [9.8 + i * 0.05 for i in range(80)],
                "volume": [1000 + i * 10 for i in range(80)],
                "amount": [5000 + i * 30 for i in range(80)],
            },
            index=pd.date_range("2026-01-01", periods=80, freq="B"),
        ),
    )

    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=[reports_root],
        job_id="held_shadow_job_all4",
        min_train_rows_per_trader=8,
    )

    assert result["success"] is True
    readiness = _require_mapping(result["model_readiness_by_trader"])
    assert readiness["trend"] == "trained"
    assert readiness["explorer"] == "trained"
    assert readiness["stable"] == "insufficient_samples"
    assert readiness["opportunistic"] == "insufficient_samples"
    metadata = _require_mapping(result["resolved_shadow_metadata"])
    artifact_path = runtime_dir / _require_string(metadata["held_action_shadow_artifact_path"]).replace("runtime_data/", "", 1)
    artifact_payload = _require_mapping(json.loads(artifact_path.read_text(encoding="utf-8")))
    artifact_readiness = _require_mapping(artifact_payload["model_readiness_by_trader"])
    assert artifact_readiness["stable"] == "insufficient_samples"
    assert artifact_readiness["trend"] == "trained"


def test_train_held_action_shadow_supervised_keeps_previous_metadata_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reports_root = tmp_path / "reports" / "trader_plans"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    (reports_root / "2026-03-01").mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.generate_held_action_score_report",
        lambda **kwargs: {"per_trader": {"trend": {"actions": []}}},
    )

    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=[reports_root],
        job_id="held_shadow_job_fail",
        selected_traders=["trend"],
        min_train_rows_per_trader=4,
        previous_training_metadata={
            "held_action_shadow_version_id": "supervised_shadow::prev_held",
            "held_action_shadow_label_version": "held_action_shadow_label_hold_quality_v3",
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/prev.json",
            "held_action_shadow_trained_at": "2026-04-19T10:00:00+08:00",
        },
    )

    assert result["success"] is False
    assert result["status"] == "stale_previous_version_kept"
    meta = _require_mapping(result["resolved_shadow_metadata"])
    assert meta["held_action_shadow_version_id"] == "supervised_shadow::prev_held"


def test_trend_held_action_shadow_label_penalizes_frontloaded_drawdown_more_than_smooth_followthrough() -> None:
    index = pd.date_range("2026-03-02", periods=45, freq="B")
    base = [10.0] * 20
    frontloaded = base + [
        10.0,
        9.75,
        9.55,
        9.40,
        9.30,
        9.25,
        9.35,
        9.45,
        9.60,
        9.78,
        9.92,
        10.05,
        10.16,
        10.24,
        10.30,
        10.36,
        10.42,
        10.48,
        10.54,
        10.60,
        10.66,
        10.72,
        10.78,
        10.84,
        10.90,
    ]
    smooth = base + [
        10.0,
        10.06,
        10.12,
        10.18,
        10.24,
        10.30,
        10.36,
        10.42,
        10.48,
        10.54,
        10.60,
        10.66,
        10.72,
        10.78,
        10.84,
        10.90,
        10.96,
        11.02,
        11.08,
        11.14,
        11.20,
        11.26,
        11.32,
        11.38,
        11.44,
    ]

    def _frame(close_values: list[float]) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "close": close_values,
                "high": [value * 1.01 for value in close_values],
                "low": [value * 0.98 for value in close_values],
                "volume": [1_000_000.0] * len(close_values),
                "amount": [10_000_000.0] * len(close_values),
            },
            index=index,
        )

    frontloaded_label = build_held_action_shadow_label(
        trader_type="trend",
        as_of_date=str(index[20].date()),
        ohlcv_df=_frame(frontloaded),
    )
    smooth_label = build_held_action_shadow_label(
        trader_type="trend",
        as_of_date=str(index[20].date()),
        ohlcv_df=_frame(smooth),
    )

    assert frontloaded_label is not None
    assert smooth_label is not None
    frontloaded_score, frontloaded_meta = frontloaded_label
    smooth_score, _smooth_meta = smooth_label

    assert frontloaded_score < 0.5
    assert smooth_score > frontloaded_score
    frontloaded_horizons = _require_mapping(frontloaded_meta["label_horizons"])
    assert frontloaded_horizons["mode"] == "trend_hold_quality_frontloaded_risk_v2"


def test_stable_held_action_shadow_label_prefers_mid_term_compounding_over_short_bounce() -> None:
    index = pd.date_range("2026-03-02", periods=45, freq="B")
    base = [10.0] * 20
    short_bounce = base + [
        10.0,
        10.16,
        10.24,
        10.20,
        10.12,
        10.02,
        9.94,
        9.90,
        9.86,
        9.82,
        9.80,
        9.78,
        9.76,
        9.74,
        9.72,
        9.70,
        9.69,
        9.68,
        9.67,
        9.66,
        9.65,
        9.64,
        9.63,
        9.62,
        9.61,
    ]
    compounding = base + [
        10.0,
        10.02,
        10.04,
        10.06,
        10.09,
        10.12,
        10.15,
        10.18,
        10.22,
        10.26,
        10.30,
        10.34,
        10.38,
        10.42,
        10.46,
        10.50,
        10.54,
        10.58,
        10.62,
        10.66,
        10.70,
        10.74,
        10.78,
        10.82,
        10.86,
    ]

    def _frame(close_values: list[float]) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "close": close_values,
                "high": [value * 1.01 for value in close_values],
                "low": [value * 0.98 for value in close_values],
                "volume": [1_000_000.0] * len(close_values),
                "amount": [10_000_000.0] * len(close_values),
            },
            index=index,
        )

    short_bounce_label = build_held_action_shadow_label(
        trader_type="stable",
        as_of_date=str(index[20].date()),
        ohlcv_df=_frame(short_bounce),
    )
    compounding_label = build_held_action_shadow_label(
        trader_type="stable",
        as_of_date=str(index[20].date()),
        ohlcv_df=_frame(compounding),
    )

    assert short_bounce_label is not None
    assert compounding_label is not None
    short_bounce_score, short_bounce_meta = short_bounce_label
    compounding_score, _compounding_meta = compounding_label

    assert compounding_score > short_bounce_score
    short_bounce_horizons = _require_mapping(short_bounce_meta["label_horizons"])
    assert short_bounce_horizons["mode"] == "stable_compounding_exit_protection_v1"


def test_train_held_action_shadow_supervised_uses_formal_plan_action_hint_for_trend_weights(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reports_root = tmp_path / "reports" / "trader_plans"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    for day in range(1, 5):
        (reports_root / f"2026-03-0{day}").mkdir(parents=True, exist_ok=True)

    def _fake_generate(**kwargs: object) -> dict[str, object]:
        as_of_date = _require_string(kwargs["as_of_date"])
        return {
            "per_trader": {
                "trend": {
                    "actions": [
                        {
                            "symbol": f"600{as_of_date[-2:]}.SH",
                            "action_hint": "keep",
                            "formal_plan_action_hint": "exit",
                            "confidence_0_1": 0.7,
                            "urgency_0_1": 0.5,
                            "snapshot_metrics": {"current_position_ratio": 0.15, "avg_cost": 10.0},
                        }
                    ]
                }
            }
        }

    captured_action_hints: list[str] = []

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.generate_held_action_score_report",
        _fake_generate,
    )
    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.load_ohlcv_df_for_shadow",
        lambda **kwargs: pd.DataFrame(
            {
                "close": [10 + i * 0.05 for i in range(80)],
                "high": [10.2 + i * 0.05 for i in range(80)],
                "low": [9.8 + i * 0.05 for i in range(80)],
                "volume": [1000 + i * 10 for i in range(80)],
                "amount": [5000 + i * 30 for i in range(80)],
            },
            index=pd.date_range("2026-01-01", periods=80, freq="B"),
        ),
    )
    def _fake_compute_held_action_sample_weight(
        *, trader_type: str, action_hint: str, label_score_0_1: float | None
    ) -> tuple[float, dict[str, object]]:
        del trader_type, label_score_0_1
        captured_action_hints.append(str(action_hint))
        return 1.0, {"policy": "test", "action_hint": action_hint}

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.compute_held_action_sample_weight",
        _fake_compute_held_action_sample_weight,
    )

    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=[reports_root],
        job_id="held_shadow_weight_hint_demo",
        selected_traders=["trend"],
        sample_window_months=18,
        min_train_rows_per_trader=1,
    )

    assert result["success"] is True
    assert captured_action_hints
    assert set(captured_action_hints).issubset({"exit", "keep"})
    assert captured_action_hints.count("exit") >= 3


def test_runtime_relative_preserves_nested_runtime_test_root(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data" / "test" / "demo_run"
    artifact_path = runtime_dir / "held_action_shadow_supervised" / "demo_manifest.json"
    assert runtime_relative(artifact_path, runtime_dir=runtime_dir) == "runtime_data/test/demo_run/held_action_shadow_supervised/demo_manifest.json"


def test_train_held_action_shadow_supervised_uses_extended_forward_window_for_stable_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reports_root = tmp_path / "reports" / "trader_plans"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    for day in range(1, 5):
        (reports_root / f"2026-03-0{day}").mkdir(parents=True, exist_ok=True)

    def _fake_generate(**kwargs: object) -> dict[str, object]:
        as_of_date = _require_string(kwargs["as_of_date"])
        return {
            "per_trader": {
                "stable": {
                    "actions": [
                        {
                            "symbol": f"600{as_of_date[-2:]}.SH",
                            "action_hint": "keep",
                            "formal_plan_action_hint": "exit",
                            "confidence_0_1": 0.55,
                            "urgency_0_1": 0.72,
                            "snapshot_metrics": {"current_position_ratio": 0.12, "avg_cost": 10.6},
                            "signal_metrics": {
                                "signal_action": "sell",
                                "seat_action_mode": "held_exit",
                                "target_position": 0.0,
                                "delta_target_position": -0.12,
                            },
                        }
                    ]
                }
            }
        }

    captured_forward_days: list[int] = []

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.generate_held_action_score_report",
        _fake_generate,
    )

    def _fake_load_ohlcv_df_for_shadow(**kwargs: object) -> pd.DataFrame:
        captured_forward_days.append(_require_int(kwargs.get("forward_days", 0)))
        return pd.DataFrame(
            {
                "close": [10.0 + 0.01 * i for i in range(120)],
                "high": [10.1 + 0.01 * i for i in range(120)],
                "low": [9.9 + 0.01 * i for i in range(120)],
                "volume": [1000 + i * 10 for i in range(120)],
                "amount": [5000 + i * 30 for i in range(120)],
            },
            index=pd.date_range("2026-01-01", periods=120, freq="B"),
        )

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.load_ohlcv_df_for_shadow",
        _fake_load_ohlcv_df_for_shadow,
    )

    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=[reports_root],
        job_id="held_shadow_stable_forward_window_demo",
        selected_traders=["stable"],
        sample_window_months=18,
        min_train_rows_per_trader=1,
    )

    assert result["success"] is True
    assert captured_forward_days
    assert min(captured_forward_days) >= 80


def test_apply_formal_action_hint_target_shaping_only_applies_to_trend_weak_exit() -> None:
    shaped_score, diag = apply_formal_action_hint_target_shaping(
        trader_type="trend",
        formal_action_hint="exit",
        label_score_0_1=0.74,
        label_meta={
            "future_metrics_by_horizon": {
                "3": {"return_close_to_close": -0.08, "max_drawdown_from_base": -0.10},
                "5": {"return_close_to_close": -0.05, "max_drawdown_from_base": -0.10},
            }
        },
    )

    assert shaped_score <= 0.22
    assert shaped_score < 0.74
    assert diag["applied"] is True
    assert _require_float(diag["weight_multiplier"]) > 1.0
    assert diag["reason"] == "trend_formal_exit_conflict_targeted_v1"


def test_apply_formal_action_hint_target_shaping_applies_to_stable_medium_term_exit_break() -> None:
    shaped_score, diag = apply_formal_action_hint_target_shaping(
        trader_type="stable",
        formal_action_hint="exit",
        label_score_0_1=0.72,
        label_meta={
            "future_metrics_by_horizon": {
                "10": {"return_close_to_close": -0.09, "max_drawdown_from_base": -0.12},
                "20": {"return_close_to_close": -0.15, "max_drawdown_from_base": -0.18},
            }
        },
    )

    assert shaped_score <= 0.30
    assert shaped_score < 0.72
    assert diag["applied"] is True
    assert _require_float(diag["weight_multiplier"]) > 1.0
    assert diag["reason"] == "stable_exit_protection_semantics_v1"
    assert diag["weakness_mode"] == "mid_term_compounding_10d_20d"


def test_apply_formal_action_hint_target_shaping_skips_unsupported_trader_and_nonweak_cases() -> None:
    explorer_score, explorer_diag = apply_formal_action_hint_target_shaping(
        trader_type="explorer",
        formal_action_hint="exit",
        label_score_0_1=0.74,
        label_meta={
            "future_metrics_by_horizon": {
                "3": {"return_close_to_close": -0.08, "max_drawdown_from_base": -0.10},
                "5": {"return_close_to_close": -0.05, "max_drawdown_from_base": -0.10},
            }
        },
    )
    keep_score, keep_diag = apply_formal_action_hint_target_shaping(
        trader_type="trend",
        formal_action_hint="keep",
        label_score_0_1=0.74,
        label_meta={
            "future_metrics_by_horizon": {
                "3": {"return_close_to_close": -0.08, "max_drawdown_from_base": -0.10},
                "5": {"return_close_to_close": -0.05, "max_drawdown_from_base": -0.10},
            }
        },
    )
    weakless_score, weakless_diag = apply_formal_action_hint_target_shaping(
        trader_type="trend",
        formal_action_hint="reduce",
        label_score_0_1=0.74,
        label_meta={
            "future_metrics_by_horizon": {
                "3": {"return_close_to_close": 0.01, "max_drawdown_from_base": -0.01},
                "5": {"return_close_to_close": 0.02, "max_drawdown_from_base": -0.01},
            }
        },
    )

    assert explorer_score == 0.74
    assert explorer_diag["applied"] is False
    assert explorer_diag["reason"] == "non_targeted_trader"
    assert keep_score == 0.74
    assert keep_diag["applied"] is False
    assert keep_diag["reason"] == "formal_action_not_reduce_exit"
    assert weakless_score == 0.74
    assert weakless_diag["applied"] is False
    assert weakless_diag["reason"] == "short_weakness_below_threshold"


def test_build_held_action_feature_row_bridges_signal_exit_pressure_when_snapshot_missing() -> None:
    index = pd.date_range("2026-03-02", periods=40, freq="B")
    frame = pd.DataFrame(
        {
            "close": [10.0 + 0.03 * i for i in range(34)] + [10.9, 10.7, 10.4, 10.1, 9.9, 9.8],
            "high": [10.1 + 0.03 * i for i in range(34)] + [11.0, 10.8, 10.5, 10.2, 10.0, 9.9],
            "low": [9.9 + 0.03 * i for i in range(34)] + [10.8, 10.6, 10.2, 9.9, 9.7, 9.6],
            "volume": [1000 + i * 10 for i in range(40)],
            "amount": [5000 + i * 30 for i in range(40)],
        },
        index=index,
    )
    features = build_held_action_feature_row(
        action_row={
            "confidence_0_1": 0.42,
            "urgency_0_1": 0.61,
            "snapshot_metrics": {
                "current_position_ratio": 0.10,
                "avg_cost": 10.2,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "approved_buying_power": 10000.0,
                "deployable_cash": 0.0,
            },
            "signal_metrics": {
                "signal_action": "sell",
                "seat_action_mode": "held_exit",
                "target_position": 0.0,
                "delta_target_position": -0.10,
                "signal_strength": 0.08,
                "raw_strength": 0.09,
            },
        },
        trader_type="trend",
        as_of_date=str(index[-1].date()),
        ohlcv_df=frame,
    )

    assert features is not None
    assert features["signal_exit_pressure"] >= 0.99
    assert features["signal_target_zero_flag"] == 1.0
    assert features["signal_urgency_confidence_gap"] > 0.0
    assert features["short_return_1d"] < 0.0
    assert features["close_vs_ma5"] < 0.0


def test_build_held_action_feature_row_exposes_stable_exit_protection_features() -> None:
    index = pd.date_range("2026-01-02", periods=80, freq="B")
    close_values = [10.0 + 0.03 * i for i in range(60)] + [11.7, 11.6, 11.5, 11.3, 11.1, 10.9, 10.7, 10.6, 10.5, 10.4, 10.3, 10.2, 10.1, 10.0, 9.9, 9.85, 9.8, 9.78, 9.76, 9.74]
    frame = pd.DataFrame(
        {
            "close": close_values,
            "high": [value * 1.01 for value in close_values],
            "low": [value * 0.99 for value in close_values],
            "volume": [1000 + i * 10 for i in range(80)],
            "amount": [5000 + i * 30 for i in range(80)],
        },
        index=index,
    )
    features = build_held_action_feature_row(
        action_row={
            "confidence_0_1": 0.40,
            "urgency_0_1": 0.72,
            "snapshot_metrics": {
                "current_position_ratio": 0.12,
                "avg_cost": 10.6,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "approved_buying_power": 10000.0,
                "deployable_cash": 0.0,
            },
            "signal_metrics": {
                "signal_action": "sell",
                "seat_action_mode": "held_exit",
                "target_position": 0.0,
                "delta_target_position": -0.12,
                "signal_strength": 0.09,
                "raw_strength": 0.10,
            },
        },
        trader_type="stable",
        as_of_date=str(index[-1].date()),
        ohlcv_df=frame,
    )

    assert features is not None
    feature_row: dict[str, object] = {}
    for key, value in features.items():
        feature_row[key] = value
    feature_cols = default_feature_cols_for_trader("stable", [feature_row])
    assert "close_vs_ma20" in feature_cols
    assert "return_60d" in feature_cols
    assert "pullback_from_60d_high" in feature_cols
    assert "signal_exit_pressure" in feature_cols
    assert features["signal_exit_pressure"] >= 0.99
    assert features["close_vs_ma20"] < 0.0
    assert features["return_60d"] < 0.0
    assert features["pullback_from_60d_high"] < 0.0


def test_train_held_action_shadow_supervised_records_trend_formal_hint_target_shaping_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reports_root = tmp_path / "reports" / "trader_plans"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    for day in range(1, 5):
        (reports_root / f"2026-03-0{day}").mkdir(parents=True, exist_ok=True)

    def _fake_generate(**kwargs: object) -> dict[str, object]:
        as_of_date = _require_string(kwargs["as_of_date"])
        return {
            "per_trader": {
                "trend": {
                    "actions": [
                        {
                            "symbol": f"600{as_of_date[-2:]}.SH",
                            "action_hint": "keep",
                            "formal_plan_action_hint": "exit",
                            "confidence_0_1": 0.7,
                            "urgency_0_1": 0.5,
                            "snapshot_metrics": {"current_position_ratio": 0.15, "avg_cost": 10.0},
                        }
                    ]
                }
            }
        }

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.generate_held_action_score_report",
        _fake_generate,
    )
    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.load_ohlcv_df_for_shadow",
        lambda **kwargs: pd.DataFrame(
            {
                "close": ([10.0] * 45)
                + [
                    10.0,
                    9.2,
                    8.9,
                    8.7,
                    8.6,
                    8.8,
                    8.9,
                    9.0,
                    9.05,
                    9.1,
                ]
                + [9.15 + 0.01 * i for i in range(25)],
                "high": ([10.1] * 45)
                + [
                    10.1,
                    9.3,
                    9.0,
                    8.8,
                    8.7,
                    8.9,
                    9.0,
                    9.1,
                    9.15,
                    9.2,
                ]
                + [9.25 + 0.01 * i for i in range(25)],
                "low": ([9.9] * 45)
                + [
                    9.7,
                    9.0,
                    8.7,
                    8.5,
                    8.4,
                    8.6,
                    8.7,
                    8.8,
                    8.9,
                    9.0,
                ]
                + [9.05 + 0.01 * i for i in range(25)],
                "volume": [1000 + i * 10 for i in range(80)],
                "amount": [5000 + i * 30 for i in range(80)],
            },
            index=pd.date_range("2026-01-01", periods=80, freq="B"),
        ),
    )

    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=[reports_root],
        job_id="held_shadow_target_shaping_demo",
        selected_traders=["trend"],
        sample_window_months=18,
        min_train_rows_per_trader=1,
    )

    assert result["success"] is True
    models = _require_mapping_rows(result["models"])
    trend_model = next(item for item in models if item["trader_type"] == "trend")
    summary = _require_mapping(trend_model["formal_hint_target_shaping_summary"])
    assert _require_int(summary["applied_count"]) >= 1
    assert _require_int(summary["exit_applied_count"]) >= 1
    assert _require_float(summary["max_weight_multiplier"]) > 1.0


def test_train_held_action_shadow_supervised_records_stable_formal_hint_target_shaping_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reports_root = tmp_path / "reports" / "trader_plans"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    for day in range(1, 5):
        (reports_root / f"2026-03-0{day}").mkdir(parents=True, exist_ok=True)

    def _fake_generate(**kwargs: object) -> dict[str, object]:
        as_of_date = _require_string(kwargs["as_of_date"])
        return {
            "per_trader": {
                "stable": {
                    "actions": [
                        {
                            "symbol": f"600{as_of_date[-2:]}.SH",
                            "action_hint": "keep",
                            "formal_plan_action_hint": "exit",
                            "confidence_0_1": 0.55,
                            "urgency_0_1": 0.72,
                            "snapshot_metrics": {"current_position_ratio": 0.12, "avg_cost": 10.6},
                            "signal_metrics": {
                                "signal_action": "sell",
                                "seat_action_mode": "held_exit",
                                "target_position": 0.0,
                                "delta_target_position": -0.12,
                                "signal_strength": 0.09,
                                "raw_strength": 0.10,
                            },
                        }
                    ]
                }
            }
        }

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.generate_held_action_score_report",
        _fake_generate,
    )
    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.load_ohlcv_df_for_shadow",
        lambda **kwargs: pd.DataFrame(
            {
                "close": ([10.0] * 45)
                + [
                    10.0,
                    9.98,
                    9.95,
                    9.92,
                    9.88,
                    9.84,
                    9.80,
                    9.76,
                    9.72,
                    9.68,
                    9.64,
                    9.60,
                    9.56,
                    9.52,
                    9.48,
                    9.44,
                    9.40,
                    9.36,
                    9.32,
                    9.28,
                    9.24,
                    9.20,
                    9.16,
                    9.12,
                    9.08,
                ]
                + [9.05 + 0.01 * i for i in range(10)],
                "high": ([10.1] * 45) + [value + 0.06 for value in ([10.0, 9.98, 9.95, 9.92, 9.88, 9.84, 9.80, 9.76, 9.72, 9.68, 9.64, 9.60, 9.56, 9.52, 9.48, 9.44, 9.40, 9.36, 9.32, 9.28, 9.24, 9.20, 9.16, 9.12, 9.08] + [9.05 + 0.01 * i for i in range(10)])],
                "low": ([9.9] * 45) + [value - 0.08 for value in ([10.0, 9.98, 9.95, 9.92, 9.88, 9.84, 9.80, 9.76, 9.72, 9.68, 9.64, 9.60, 9.56, 9.52, 9.48, 9.44, 9.40, 9.36, 9.32, 9.28, 9.24, 9.20, 9.16, 9.12, 9.08] + [9.05 + 0.01 * i for i in range(10)])],
                "volume": [1000 + i * 10 for i in range(80)],
                "amount": [5000 + i * 30 for i in range(80)],
            },
            index=pd.date_range("2026-01-01", periods=80, freq="B"),
        ),
    )

    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=[reports_root],
        job_id="held_shadow_stable_target_shaping_demo",
        selected_traders=["stable"],
        sample_window_months=18,
        min_train_rows_per_trader=1,
    )

    assert result["success"] is True
    models = _require_mapping_rows(result["models"])
    stable_model = next(item for item in models if item["trader_type"] == "stable")
    summary = _require_mapping(stable_model["formal_hint_target_shaping_summary"])
    assert _require_int(summary["applied_count"]) >= 1
    assert _require_int(summary["exit_applied_count"]) >= 1
    assert _require_float(summary["max_weight_multiplier"]) > 1.0


def test_train_held_action_shadow_supervised_prune_keeps_previous_successful_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reports_root = tmp_path / "reports" / "trader_plans"
    artifact_dir = runtime_dir / "held_action_shadow_supervised"
    models_out_dir = model_dir / "held_action_shadow_supervised"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    models_out_dir.mkdir(parents=True, exist_ok=True)
    for day in range(1, 4):
        (reports_root / f"2026-03-0{day}").mkdir(parents=True, exist_ok=True)

    previous_model_path = models_out_dir / "trend__previous.pkl"
    previous_model_path.write_bytes(b"demo")
    previous_manifest_path = artifact_dir / "2026-04-23_held_action_shadow_manifest__previous.json"
    previous_manifest_path.write_text(
        json.dumps(
            {
                "models": [
                    {
                        "trader_type": "trend",
                        "success": True,
                        "model_path": "models/held_action_shadow_supervised/trend__previous.pkl",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    old_model_path = models_out_dir / "trend__old.pkl"
    old_model_path.write_bytes(b"old")
    old_manifest_path = artifact_dir / "2026-04-22_held_action_shadow_manifest__old.json"
    old_manifest_path.write_text(
        json.dumps(
            {
                "models": [
                    {
                        "trader_type": "trend",
                        "success": True,
                        "model_path": "models/held_action_shadow_supervised/trend__old.pkl",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    def _fake_generate(**kwargs: object) -> dict[str, object]:
        as_of_date = _require_string(kwargs["as_of_date"])
        return {
            "per_trader": {
                "trend": {
                    "actions": [
                        {
                            "symbol": f"600{as_of_date[-2:]}.SH",
                            "action_hint": "exit",
                            "formal_plan_action_hint": "exit",
                            "confidence_0_1": 0.7,
                            "urgency_0_1": 0.5,
                            "snapshot_metrics": {"current_position_ratio": 0.15, "avg_cost": 10.0},
                            "signal_metrics": {
                                "signal_action": "sell",
                                "seat_action_mode": "held_exit",
                                "target_position": 0.0,
                                "delta_target_position": -0.15,
                            },
                        }
                    ]
                }
            }
        }

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.generate_held_action_score_report",
        _fake_generate,
    )
    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.load_ohlcv_df_for_shadow",
        lambda **kwargs: pd.DataFrame(
            {
                "close": [10 + i * 0.03 for i in range(80)],
                "high": [10.1 + i * 0.03 for i in range(80)],
                "low": [9.9 + i * 0.03 for i in range(80)],
                "volume": [1000 + i * 10 for i in range(80)],
                "amount": [5000 + i * 30 for i in range(80)],
            },
            index=pd.date_range("2026-01-01", periods=80, freq="B"),
        ),
    )

    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=[reports_root],
        job_id="held_shadow_keep_previous_demo",
        selected_traders=["trend"],
        sample_window_months=18,
        min_train_rows_per_trader=1,
        history_keep_successful=1,
        previous_training_metadata={
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/2026-04-23_held_action_shadow_manifest__previous.json",
        },
    )

    assert result["success"] is True
    assert previous_manifest_path.exists()
    assert previous_model_path.exists()


@pytest.mark.parametrize(
    "has_v2_alignment",
    [pytest.param(True, id="v2-aligned"), pytest.param(False, id="missing-alignment")],
)
def test_discover_default_reports_roots_requires_v2_for_production_aligned_replay(
    tmp_path: Path, has_v2_alignment: bool
) -> None:
    replay_rel_path = "runtime_data/production_aligned_replay_generated_plans/demo_run"
    repo_root = tmp_path / "repo"
    runtime_dir = repo_root / "runtime_data"
    official = repo_root / "reports" / "trader_plans"
    replay_root = repo_root / replay_rel_path
    official.mkdir(parents=True, exist_ok=True)
    replay_root.mkdir(parents=True, exist_ok=True)
    results: dict[str, object] = {"effective_plan_root": replay_rel_path}
    if has_v2_alignment:
        results["lane_comparability_evidence"] = {
            "actual_execution_alignment": {
                "status": "ok",
                "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
            }
        }
    (runtime_dir / "production_aligned_replay_last.json").write_text(
        json.dumps(
            {
                "request": {
                    "account_snapshot_root": "runtime_data/held_action_replay_sandboxes/demo/accounting/account_snapshot_history"
                },
                "results": results,
            }
        ),
        encoding="utf-8",
    )

    roots = discover_default_reports_roots(repo_root=repo_root, runtime_dir=runtime_dir)

    assert official in roots
    assert (replay_root in roots) is has_v2_alignment
