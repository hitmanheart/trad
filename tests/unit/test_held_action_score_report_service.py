"""
文件路径：tests/unit/test_held_action_score_report_service.py
文件名：test_held_action_score_report_service.py
文件职责：保护 held_action_score 影子读板服务的最小契约，避免误接入正式持仓裁决、下单或 RL 训练标签。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args, get_type_hints

import pytest

from zservices.preflight.held_action_score_report_service import (
    _apply_formal_exit_semantics_bridge,
    _build_action_row,
    _derive_formal_action_semantics,
    _extract_snapshot_metrics,
    _extract_summary,
    _load_held_action_shadow_training_metadata,
    _load_supervised_shadow_models,
    _predict_supervised_held_action_score,
    build_held_action_score_refresh_summary,
    generate_held_action_score_report,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _walk_keys(payload: Any) -> list[str]:
    keys: list[str] = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            keys.append(str(key))
            keys.extend(_walk_keys(value))
    elif isinstance(payload, list):
        for item in payload:
            keys.extend(_walk_keys(item))
    return keys


def _payload_loader(payload: dict[str, Any]) -> Callable[..., dict[str, Any]]:
    def _loader(*_args: object, **_kwargs: object) -> dict[str, Any]:
        return payload

    return _loader


def _none_loader(*_args: object, **_kwargs: object) -> None:
    return None


def _object_loader(*_args: object, **_kwargs: object) -> object:
    return object()


def test_formal_action_semantics_contracts_are_typed() -> None:
    semantics_hints = get_type_hints(_derive_formal_action_semantics)
    bridge_hints = get_type_hints(_apply_formal_exit_semantics_bridge)
    action_row = {
        "formal_plan_action_hint": "exit",
        "urgency_0_1": 0.8,
        "confidence_0_1": 0.5,
        "signal_metrics": {
            "seat_action_mode": "held_exit",
            "signal_action": "sell",
            "target_position": 0.0,
            "delta_target_position": -0.1,
            "local_intended_target_position_before_position_sizing": 0.0,
        },
    }

    semantics = _derive_formal_action_semantics(action_row=action_row)
    bridge = _apply_formal_exit_semantics_bridge(
        trader_type="trend",
        action_row={**action_row, "formal_action_semantics": semantics},
        raw_model_action_hint="keep",
        raw_model_score_0_1=0.9,
    )

    assert semantics_hints["return"].__name__ == "FormalActionSemantics"
    assert bridge_hints["return"].__name__ == "FormalExitSemanticsBridgePayload"
    assert semantics["strong_semantics"] is True
    assert bridge["applied"] is True
    assert bridge["action_hint"] == "exit"


def test_held_action_shadow_training_metadata_contract_is_typed(tmp_path: Path) -> None:
    hints = get_type_hints(_load_held_action_shadow_training_metadata)
    _write_json(
        tmp_path / "tmp" / "held_action_shadow_training_last.json",
        {
            "held_action_source_mode": "supervised_shadow",
            "held_action_shadow_version_id": "supervised_shadow::demo",
            "held_action_shadow_label_version": "held_action_shadow_label_hold_quality_v3",
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "unrelated_runtime_field": {"ignored_by_consumer_contract": True},
        },
    )

    out = _load_held_action_shadow_training_metadata(tmp_path)

    assert hints["return"].__name__ == "HeldActionShadowTrainingMetadata"
    assert out["held_action_source_mode"] == "supervised_shadow"
    assert out["held_action_shadow_label_version"] == "held_action_shadow_label_hold_quality_v3"
    assert "unrelated_runtime_field" not in out


def test_supervised_shadow_model_payload_contracts_are_typed(tmp_path: Path) -> None:
    load_hints = get_type_hints(_load_supervised_shadow_models)
    predict_hints = get_type_hints(_predict_supervised_held_action_score)

    loaded = _load_supervised_shadow_models(
        input_root=tmp_path,
        training_meta={"held_action_source_mode": "rule_shadow"},
    )

    assert load_hints["return"].__name__ == "SupervisedShadowModelsLoadResult"
    assert any(
        getattr(item, "__name__", "") == "SupervisedHeldActionScorePrediction"
        for item in get_args(predict_hints["return"])
    )
    assert loaded["status"] == "rule_shadow_only"
    assert loaded["models"] == {}


def test_retired_supervised_shadow_never_loads_or_falls_back_to_rules(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "tmp" / "held_action_shadow_training_last.json",
        {
            "held_action_source_mode": "retired",
            "held_action_shadow_status": "retired_incompatible_sklearn_1_8_artifact",
        },
    )

    metadata = _load_held_action_shadow_training_metadata(tmp_path)
    loaded = _load_supervised_shadow_models(input_root=tmp_path, training_meta=metadata)

    assert metadata["held_action_source_mode"] == "retired"
    assert loaded["status"] == "retired"
    assert loaded["models"] == {}

    report = generate_held_action_score_report(
        input_root=tmp_path,
        output_root=tmp_path,
        reports_root=tmp_path / "reports" / "trader_plans",
        as_of_date="2026-07-14",
        write=False,
    )

    assert report["status"] == "retired"
    assert report["held_action_shadow_loaded_trader_count"] == 0
    assert all(row["status"] == "retired" and row["actions"] == [] for row in report["per_trader"].values())


def test_action_row_snapshot_contracts_are_typed() -> None:
    snapshot_hints = get_type_hints(_extract_snapshot_metrics)
    action_row_hints = get_type_hints(_build_action_row)
    signal = {
        "symbol": "603687.SH",
        "owner_trader": "trend",
        "seat_action_mode": "held_reduce",
        "confidence": 0.6,
        "local_urgency_before_rebalance_scheduler": 0.7,
        "current_position": 0.12,
        "avg_cost": 19.5,
        "reasoning": "held_reduce_minimal",
        "held_reasoning_snapshot": {
            "reasoning_key": "held_reduce_minimal",
            "current_position_ratio": 0.12,
            "style_metrics": {"trend_strength": 0.4},
        },
    }

    snapshot = signal["held_reasoning_snapshot"]
    assert isinstance(snapshot, dict)
    snapshot_metrics = _extract_snapshot_metrics(snapshot, signal=signal)
    action_row = _build_action_row(
        signal=signal,
        plan_display_path="reports/trader_plans/2026-04-18/trading_plan_trend.json",
        trader_type="trend",
        row_index=0,
    )

    assert snapshot_hints["return"].__name__ == "SnapshotMetrics"
    assert get_args(action_row_hints["return"])[0].__name__ == "HeldActionScoreActionRow"
    assert snapshot_metrics["current_position_ratio"] == 0.12
    assert snapshot_metrics["style_metrics"]["trend_strength"] == 0.4
    assert action_row is not None
    assert action_row["action_hint"] == "reduce"
    assert action_row["snapshot_metrics"]["current_position_ratio"] == 0.12


def test_seat_summary_and_refresh_summary_contracts_are_typed() -> None:
    extract_hints = get_type_hints(_extract_summary)
    refresh_hints = get_type_hints(build_held_action_score_refresh_summary)
    plan_payload = {
        "diagnostics": {
            "trader": {
                "seat_state_action_summary": {
                    "seat_action_mode_counts": {"held_reduce": 1},
                    "held_reasoning_snapshot_reason_counts": {"held_reduce_minimal": 1},
                    "held_add_count": 0,
                    "extra_debug_field": "ignored_by_contract",
                }
            }
        }
    }

    seat_summary = _extract_summary(plan_payload)
    empty_summary = _extract_summary({})
    refresh_summary = build_held_action_score_refresh_summary(
        {
            "status": "ok",
            "as_of_date": "2026-04-18",
            "formal_use_allowed": False,
            "summary": {
                "headline": "held action score ready",
                "available_trader_count": 1,
                "held_action_count": 2,
                "latest_plan_dir": "reports/trader_plans/2026-04-18",
            },
        }
    )

    assert extract_hints["return"].__name__ == "SeatStateActionSummary"
    assert refresh_hints["return"].__name__ == "HeldActionScoreRefreshSummary"
    assert seat_summary["seat_action_mode_counts"] == {"held_reduce": 1}
    assert "extra_debug_field" not in seat_summary
    assert empty_summary == {}
    assert refresh_summary["held_action_count"] == 2


def test_generate_held_action_score_report_reads_held_snapshots_and_writes_history(tmp_path: Path) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    output_root = tmp_path / "runtime_data"
    plan_dir = reports_root / "2026-04-18"
    _write_json(
        plan_dir / "trading_plan_stable.json",
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "stable",
                    "seat_action_mode": "active_buy",
                    "confidence": 0.72,
                    "local_urgency_before_rebalance_scheduler": 0.63,
                    "target_position": 0.08,
                    "local_intended_target_position_before_position_sizing": 0.08,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                    "learning_intent_successor_candidate_readonly_sample": {
                        "status": "readonly_candidate_sample_not_released",
                        "contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
                        "release_allowed_now": False,
                        "candidate_sample_complete": True,
                        "candidate_outputs": {
                            "local_intended_target_position_before_position_sizing": 0.08,
                            "local_urgency_before_rebalance_scheduler": 0.63,
                            "local_action_intent_before_h3_team_gate_orders": "increase",
                        },
                    },
                    "learning_intent_independent_producer_shadow_sample": {
                        "status": "independent_producer_shadow_sample_not_released",
                        "contract_id": "learning_intent_independent_producer_shadow_v1",
                        "release_allowed_now": False,
                        "used_for_behavior": False,
                        "candidate_sample_complete": True,
                        "candidate_outputs": {
                            "local_intended_target_position_before_position_sizing": 0.07,
                            "local_urgency_before_rebalance_scheduler": 0.58,
                            "local_action_intent_before_h3_team_gate_orders": "increase",
                        },
                    },
                    "reasoning": "held_add_minimal(trend_ok=True)",
                    "held_reasoning_snapshot": {
                        "reasoning_key": "held_add_minimal",
                        "current_position_ratio": 0.02,
                        "target_position": 0.08,
                        "approved_buying_power": 2000.0,
                        "deployable_cash": 8000.0,
                        "style_metrics": {"trend_strength": 0.05},
                    },
                }
            ],
            "diagnostics": {
                "trader": {
                    "seat_state_action_summary": {
                        "seat_action_mode_counts": {"active_buy": 1},
                        "held_reasoning_snapshot_reason_counts": {"held_add_minimal": 1},
                        "held_add_count": 1,
                    }
                }
            },
        },
    )
    _write_json(
        plan_dir / "trading_plan_trend.json",
        {
            "signals": [
                {
                    "symbol": "000002.SZ",
                    "owner_trader": "trend",
                    "seat_action_mode": "held_reduce",
                    "confidence": 0.6,
                    "reasoning": "held_reduce_minimal(trend_softened=True)",
                    "held_reasoning_snapshot": {
                        "reasoning_key": "held_reduce_minimal",
                        "current_position_ratio": 0.12,
                        "sellable_shares": 300.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 10.5,
                    },
                }
            ],
            "trader_evidence": {
                "diagnostics": {
                    "trader": {
                        "seat_state_action_summary": {
                            "seat_action_mode_counts": {"held_reduce": 1},
                            "held_reasoning_snapshot_reason_counts": {"held_reduce_minimal": 1},
                        }
                    }
                }
            },
        },
    )

    out = generate_held_action_score_report(
        input_root=output_root,
        output_root=output_root,
        reports_root=reports_root,
        as_of_date="2026-04-18",
        write=True,
        history_keep=3,
    )

    assert out["status"] == "ok"
    assert out["schema_version"] == "held_action_score_v0"
    assert out["evidence_mode"] == "shadow"
    assert out["formal_use_allowed"] is False
    assert out["rl_visibility"] == "readonly_candidate"
    assert out["summary"]["available_trader_count"] == 2
    assert out["summary"]["held_action_count"] == 2
    stable_action = out["per_trader"]["stable"]["actions"][0]
    assert stable_action["action_hint"] == "add_candidate"
    assert stable_action["formal_use_allowed"] is False
    assert stable_action["rl_visibility"] == "readonly_candidate"
    intent_trace = stable_action["learning_intent_successor_candidate_readonly_trace"]
    assert intent_trace["status"] == "readable_not_released"
    assert intent_trace["consumer"] == "held_action_shadow_training_samples"
    assert intent_trace["candidate_sample_complete"] is True
    assert intent_trace["candidate_local_intended_target_position_before_position_sizing"] == 0.08
    assert intent_trace["candidate_local_urgency_before_rebalance_scheduler"] == 0.63
    assert intent_trace["used_for_behavior"] is False
    assert intent_trace["feature_cols_or_labels_changed"] is False
    independent_trace = stable_action["learning_intent_independent_producer_shadow_trace"]
    assert independent_trace["status"] == "independent_producer_shadow_readable_not_released"
    assert independent_trace["consumer"] == "held_action_shadow_training_samples"
    assert independent_trace["candidate_sample_complete"] is True
    assert independent_trace["candidate_local_intended_target_position_before_position_sizing"] == 0.07
    assert independent_trace["candidate_local_urgency_before_rebalance_scheduler"] == 0.58
    assert independent_trace["used_for_behavior"] is False
    assert independent_trace["reward_observation_action_space_training_label_changed"] is False
    assert stable_action["snapshot_metrics"]["current_position_ratio"] == 0.02
    assert "target_position" not in stable_action["snapshot_metrics"]
    trend_action = out["per_trader"]["trend"]["actions"][0]
    assert trend_action["action_hint"] == "reduce"
    assert trend_action["reasoning_key"] == "held_reduce_minimal"
    assert trend_action["formal_action_semantics"]["direction"] == "reduce"
    assert out["per_trader"]["opportunistic"]["status"] == "missing_held_action_inputs"
    assert (output_root / "tmp" / "held_action_score_report_last.json").exists()
    history_files = list((output_root / "tmp" / "held_action_score_report_history").glob("2026-04-18_*.json"))
    assert history_files


def test_generate_held_action_score_report_marks_missing_inputs(tmp_path: Path) -> None:
    output_root = tmp_path / "runtime_data"
    out = generate_held_action_score_report(
        input_root=output_root,
        output_root=output_root,
        reports_root=tmp_path / "reports" / "trader_plans",
        write=False,
    )

    assert out["status"] == "missing_held_action_score_inputs"
    assert out["formal_use_allowed"] is False
    assert out["summary"]["available_trader_count"] == 0
    assert out["per_trader"]["stable"]["status"] == "missing_held_action_inputs"


def test_generate_held_action_score_report_uses_supervised_shadow_when_available(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    output_root = tmp_path / "runtime_data"
    plan_dir = reports_root / "2026-04-18"
    _write_json(
        plan_dir / "trading_plan_trend.json",
        {
            "signals": [
                {
                    "symbol": "000002.SZ",
                    "owner_trader": "trend",
                    "seat_action_mode": "held_reduce",
                    "confidence": 0.6,
                    "reasoning": "held_reduce_minimal(trend_softened=True)",
                    "held_reasoning_snapshot": {
                        "reasoning_key": "held_reduce_minimal",
                        "current_position_ratio": 0.12,
                        "sellable_shares": 300.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 10.5,
                    },
                }
            ]
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_held_action_shadow_training_metadata",
        _payload_loader({
            "held_action_source_mode": "supervised_shadow",
            "held_action_shadow_version_id": "supervised_shadow::held_demo",
            "held_action_shadow_label_version": "held_action_shadow_label_hold_quality_v3",
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "held_action_shadow_trained_at": "2026-04-20T11:00:00+08:00",
            "held_action_shadow_status": "supervised_shadow_trained",
        }),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_supervised_shadow_models",
        _payload_loader({
            "status": "ok",
            "manifest_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "models": {"trend": {"pipeline": object()}},
            "errors": {},
            "model_readiness_by_trader": {
                "stable": "insufficient_samples",
                "trend": "trained",
                "opportunistic": "insufficient_samples",
                "explorer": "pending_training",
            },
            "fallback_reason_by_trader": {
                "stable": "insufficient_samples",
                "opportunistic": "insufficient_samples",
                "explorer": "pending_training",
            },
        }),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._predict_supervised_held_action_score",
        _payload_loader({
            "score": 0.71,
            "raw_score": 0.44,
            "raw_percentile": 0.71,
            "score_calibration_mode": "empirical_quantile_v1",
            "score_source": "supervised_shadow_model",
            "predicted_action_hint": "keep",
            "model_path": "models/held_action_shadow_supervised/trend__demo.pkl",
            "label_version": "held_action_shadow_label_hold_quality_v3",
            "label_spec": {"label_horizons": {"returns": [3, 5, 10, 20], "risks": [3, 5, 10, 20]}},
        }),
    )

    out = generate_held_action_score_report(
        input_root=output_root,
        output_root=output_root,
        reports_root=reports_root,
        as_of_date="2026-04-18",
        write=False,
    )

    assert out["held_action_source_mode"] == "supervised_shadow"
    assert out["held_action_shadow_model_load_status"] == "ok"
    assert out["held_action_model_readiness_by_trader"]["stable"] == "insufficient_samples"
    trend_action = out["per_trader"]["trend"]["actions"][0]
    assert trend_action["score_source"] == "supervised_shadow_model"
    assert trend_action["action_hint"] == "keep"
    assert trend_action["rule_shadow_action_hint"] == "reduce"
    assert trend_action["formal_plan_action_hint"] == "reduce"
    assert trend_action["same_direction_with_formal_plan"] is False
    assert trend_action["same_sell_family_with_formal_plan"] is False
    assert trend_action["action_bridge_applied"] is False
    assert trend_action["formal_candidate_allowed"] is False
    assert trend_action["label_version"] == "held_action_shadow_label_hold_quality_v3"


def test_generate_held_action_score_report_falls_back_to_signal_level_held_metrics_when_snapshot_missing(tmp_path: Path) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    output_root = tmp_path / "runtime_data"
    plan_dir = reports_root / "2026-04-18"
    _write_json(
        plan_dir / "trading_plan_trend.json",
        {
            "signals": [
                {
                    "symbol": "603687.SH",
                    "owner_trader": "trend",
                    "seat_action_mode": "held_exit",
                    "confidence": 0.42,
                    "local_urgency_before_rebalance_scheduler": 0.49,
                    "current_position": 0.0885,
                    "sellable_shares": 100.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 19.0038,
                    "approved_buying_power": 19115.30,
                    "deployable_cash": 0.0,
                    "signal_action": "sell",
                    "target_position": 0.0,
                    "strength_explanation_owner": "effective_scores_rank_based_strength_supplier",
                    "strength_explanation_owner_status": "replacement_strength_supplier_fields_retained",
                    "strength_explanation_source": "effective_scores_rank_based",
                    "effective_scores_strength_consumer_source": "effective_scores_rank_based_strength_fields_only",
                    "effective_scores_strength_consumer_status": "rank_based_strength_fields_applied",
                    "reasoning": "rl_incumbent_target(slot=0,delta=-0.0885)",
                }
            ]
        },
    )

    out = generate_held_action_score_report(
        input_root=output_root,
        output_root=output_root,
        reports_root=reports_root,
        as_of_date="2026-04-18",
        write=False,
    )

    trend_action = out["per_trader"]["trend"]["actions"][0]
    assert trend_action["action_hint"] == "exit"
    assert trend_action["snapshot_metrics"]["current_position_ratio"] == 0.0885
    assert trend_action["snapshot_metrics"]["avg_cost"] == 19.0038
    assert trend_action["snapshot_metrics"]["sellable_shares"] == 100.0
    assert trend_action["snapshot_metrics"]["approved_buying_power"] == 19115.30
    assert trend_action["signal_metrics"]["signal_action"] == "sell"
    assert trend_action["signal_metrics"]["seat_action_mode"] == "held_exit"
    assert trend_action["signal_metrics"]["target_position"] == 0.0
    assert trend_action["strength_explanation_owner"] == "effective_scores_rank_based_strength_supplier"
    assert trend_action["strength_explanation_contract"]["consumer_read_order"][:5] == [
        "strength_explanation_owner",
        "strength_explanation_owner_status",
        "strength_explanation_source",
        "effective_scores_strength_consumer_source",
        "effective_scores_strength_consumer_status",
    ]
    assert trend_action["strength_explanation_contract"]["legacy_strength_values_retained"] is True
    assert trend_action["formal_action_semantics"]["direction"] == "exit"
    assert trend_action["formal_action_semantics"]["strong_semantics"] is True
    assert out["per_trader"]["trend"]["formal_action_semantics_summary"]["strong_semantics_count"] == 1
    assert out["summary"]["formal_action_semantics_summary"]["strong_semantics_count"] == 1


def test_generate_held_action_score_report_keeps_four_traders_under_one_supervised_framework(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    output_root = tmp_path / "runtime_data"
    plan_dir = reports_root / "2026-04-18"
    _write_json(
        plan_dir / "trading_plan_stable.json",
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "stable",
                    "seat_action_mode": "held_keep",
                    "confidence": 0.62,
                    "reasoning": "held_keep_minimal",
                    "held_reasoning_snapshot": {
                        "reasoning_key": "held_keep_minimal",
                        "current_position_ratio": 0.10,
                        "avg_cost": 10.0,
                    },
                }
            ]
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_held_action_shadow_training_metadata",
        _payload_loader({
            "held_action_source_mode": "supervised_shadow",
            "held_action_shadow_version_id": "supervised_shadow::held_demo",
            "held_action_shadow_label_version": "held_action_shadow_label_hold_quality_v3",
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "held_action_shadow_trained_at": "2026-04-20T11:00:00+08:00",
            "held_action_shadow_status": "supervised_shadow_trained",
        }),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_supervised_shadow_models",
        _payload_loader({
            "status": "ok",
            "manifest_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "models": {},
            "errors": {},
            "model_readiness_by_trader": {
                "stable": "insufficient_samples",
                "trend": "trained",
                "opportunistic": "insufficient_samples",
                "explorer": "trained",
            },
            "fallback_reason_by_trader": {
                "stable": "insufficient_samples",
                "opportunistic": "insufficient_samples",
            },
        }),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._predict_supervised_held_action_score",
        _none_loader,
    )

    out = generate_held_action_score_report(
        input_root=output_root,
        output_root=output_root,
        reports_root=reports_root,
        as_of_date="2026-04-18",
        write=False,
        evidence_mode="formal_candidate",
    )

    assert out["evidence_mode"] == "formal_candidate"
    assert out["held_action_model_readiness_by_trader"]["stable"] == "insufficient_samples"
    stable_payload = out["per_trader"]["stable"]
    assert stable_payload["model_readiness"] == "insufficient_samples"
    assert stable_payload["fallback_reason"] == "insufficient_samples"
    stable_action = stable_payload["actions"][0]
    assert stable_action["score_source"] == "supervised_pending_rule_degraded_read"
    assert stable_action["score_source_semantics"] == "supervised_shadow_pending_readback_only"
    assert "不表示正式业务降级" in str(stable_action["score_source_human_read"] or "")
    assert stable_action["formal_candidate_allowed"] is False
    assert stable_action["formal_candidate_mode"] == "same_direction_only"


def test_generate_held_action_score_report_tolerates_none_supervised_features(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _DummyPipeline:
        def predict(self, X: object) -> list[float]:  # noqa: N803
            return [0.42]

    reports_root = tmp_path / "reports" / "trader_plans"
    output_root = tmp_path / "runtime_data"
    plan_dir = reports_root / "2026-04-18"
    _write_json(
        plan_dir / "trading_plan_trend.json",
        {
            "signals": [
                {
                    "symbol": "000002.SZ",
                    "owner_trader": "trend",
                    "seat_action_mode": "held_keep",
                    "reasoning": "held_keep_minimal",
                    "held_reasoning_snapshot": {
                        "reasoning_key": "held_keep_minimal",
                        "current_position_ratio": 0.1,
                    },
                }
            ]
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_held_action_shadow_training_metadata",
        _payload_loader({
            "held_action_source_mode": "supervised_shadow",
            "held_action_shadow_version_id": "supervised_shadow::held_demo",
            "held_action_shadow_label_version": "held_action_shadow_label_hold_quality_v3",
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "held_action_shadow_trained_at": "2026-04-20T11:00:00+08:00",
            "held_action_shadow_status": "supervised_shadow_trained",
        }),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_supervised_shadow_models",
        _payload_loader({
            "status": "ok",
            "manifest_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "models": {
                "trend": {
                    "pipeline": _DummyPipeline(),
                    "feature_cols": ["feat_a", "feat_b"],
                    "model_path": "models/held_action_shadow_supervised/trend__demo.pkl",
                    "label_version": "held_action_shadow_label_hold_quality_v3",
                    "label_spec": {"label_horizons": {"returns": [3, 5, 10, 20], "risks": [3, 5, 10, 20]}},
                    "score_calibration": {
                        "method": "empirical_quantile_v1",
                        "quantiles": [0.0, 0.5, 1.0],
                        "raw_scores": [0.0, 0.5, 1.0],
                    },
                }
            },
            "errors": {},
            "model_readiness_by_trader": {"trend": "trained"},
            "fallback_reason_by_trader": {},
        }),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service.load_ohlcv_df_for_shadow",
        _object_loader,
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service.build_held_action_feature_row",
        _payload_loader({"feat_a": None, "feat_b": 0.35}),
    )

    out = generate_held_action_score_report(
        input_root=output_root,
        output_root=output_root,
        reports_root=reports_root,
        as_of_date="2026-04-18",
        write=False,
    )

    trend_action = out["per_trader"]["trend"]["actions"][0]
    assert out["status"] == "ok"
    assert trend_action["score_source"] == "supervised_shadow_model"
    assert trend_action["score_0_1"] >= 0.0


def test_generate_held_action_score_report_marks_strong_formal_exit_semantic_conflict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    output_root = tmp_path / "runtime_data"
    plan_dir = reports_root / "2026-04-18"
    _write_json(
        plan_dir / "trading_plan_trend.json",
        {
            "signals": [
                {
                    "symbol": "603687.SH",
                    "owner_trader": "trend",
                    "seat_action_mode": "held_exit",
                    "confidence": 0.42,
                    "local_urgency_before_rebalance_scheduler": 0.49,
                    "current_position": 0.0885,
                    "sellable_shares": 100.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 19.0038,
                    "approved_buying_power": 19115.30,
                    "deployable_cash": 0.0,
                    "signal_action": "sell",
                    "target_position": 0.0,
                    "delta_target_position": -0.0885,
                    "local_intended_target_position_before_position_sizing": 0.0,
                    "reasoning": "rl_incumbent_target(slot=0,delta=-0.0885)",
                }
            ]
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_held_action_shadow_training_metadata",
        _payload_loader({
            "held_action_source_mode": "supervised_shadow",
            "held_action_shadow_version_id": "supervised_shadow::held_demo",
            "held_action_shadow_label_version": "held_action_shadow_label_hold_quality_v3",
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "held_action_shadow_trained_at": "2026-04-20T11:00:00+08:00",
            "held_action_shadow_status": "supervised_shadow_trained",
        }),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_supervised_shadow_models",
        _payload_loader({
            "status": "ok",
            "manifest_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "models": {"trend": {"pipeline": object()}},
            "errors": {},
            "model_readiness_by_trader": {"trend": "trained"},
            "fallback_reason_by_trader": {},
        }),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._predict_supervised_held_action_score",
        _payload_loader({
            "score": 0.94,
            "raw_score": 0.79,
            "raw_percentile": 0.94,
            "score_calibration_mode": "empirical_quantile_v1",
            "score_source": "supervised_shadow_model",
            "predicted_action_hint": "keep",
            "model_path": "models/held_action_shadow_supervised/trend__demo.pkl",
            "label_version": "held_action_shadow_label_hold_quality_v3",
            "label_spec": {"label_horizons": {"returns": [3, 5, 10, 20], "risks": [3, 5, 10, 20]}},
        }),
    )

    out = generate_held_action_score_report(
        input_root=output_root,
        output_root=output_root,
        reports_root=reports_root,
        as_of_date="2026-04-18",
        write=False,
    )

    trend_action = out["per_trader"]["trend"]["actions"][0]
    assert trend_action["formal_plan_action_hint"] == "exit"
    assert trend_action["raw_model_action_hint"] == "keep"
    assert trend_action["action_hint"] == "exit"
    assert trend_action["formal_action_semantics"]["direction"] == "exit"
    assert trend_action["formal_action_semantics"]["strong_semantics"] is True
    assert trend_action["raw_model_same_sell_family_with_formal_plan"] is False
    assert trend_action["same_sell_family_with_formal_plan"] is True
    assert trend_action["strong_formal_action_semantics_conflict"] is True
    assert trend_action["strong_formal_action_semantics_conflict_reason"] == "strong_exit_semantics_but_model_not_exit"
    assert trend_action["action_bridge_applied"] is True
    assert trend_action["action_bridge_version"] == "formal_exit_semantics_bridge_v1"
    assert trend_action["same_direction_with_formal_plan"] is True
    assert out["per_trader"]["trend"]["formal_action_semantics_summary"]["strong_conflict_count"] == 1
    assert out["per_trader"]["trend"]["formal_action_semantics_summary"]["bridge_applied_count"] == 1
    assert out["summary"]["formal_action_semantics_summary"]["strong_conflict_count"] == 1
    assert out["summary"]["formal_action_semantics_summary"]["bridge_applied_count"] == 1


def test_generate_held_action_score_report_bridges_explorer_strong_reduce_to_reduce(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    output_root = tmp_path / "runtime_data"
    plan_dir = reports_root / "2026-04-18"
    _write_json(
        plan_dir / "trading_plan_explorer.json",
        {
            "signals": [
                {
                    "symbol": "603083.SH",
                    "owner_trader": "explorer",
                    "seat_action_mode": "held_reduce",
                    "confidence": 0.41,
                    "local_urgency_before_rebalance_scheduler": 0.35,
                    "current_position": 0.54,
                    "sellable_shares": 200.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 12.0,
                    "approved_buying_power": 10000.0,
                    "deployable_cash": 1000.0,
                    "signal_action": "reduce",
                    "target_position": 0.32,
                    "local_intended_target_position_before_position_sizing": 0.32,
                    "reasoning": "rl_incumbent_target(slot=1,delta=-0.2200)",
                }
            ]
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_held_action_shadow_training_metadata",
        _payload_loader({
            "held_action_source_mode": "supervised_shadow",
            "held_action_shadow_version_id": "supervised_shadow::held_demo",
            "held_action_shadow_label_version": "held_action_shadow_label_hold_quality_v3",
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "held_action_shadow_trained_at": "2026-04-20T11:00:00+08:00",
            "held_action_shadow_status": "supervised_shadow_trained",
        }),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_supervised_shadow_models",
        _payload_loader({
            "status": "ok",
            "manifest_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "models": {"explorer": {"pipeline": object()}},
            "errors": {},
            "model_readiness_by_trader": {"explorer": "trained"},
            "fallback_reason_by_trader": {},
        }),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._predict_supervised_held_action_score",
        _payload_loader({
            "score": 0.77,
            "raw_score": 0.61,
            "raw_percentile": 0.77,
            "score_calibration_mode": "empirical_quantile_v1",
            "score_source": "supervised_shadow_model",
            "predicted_action_hint": "keep",
            "model_path": "models/held_action_shadow_supervised/explorer__demo.pkl",
            "label_version": "held_action_shadow_label_hold_quality_v3",
            "label_spec": {"label_horizons": {"returns": [3, 5, 10], "risks": [5, 10, 20]}},
        }),
    )

    out = generate_held_action_score_report(
        input_root=output_root,
        output_root=output_root,
        reports_root=reports_root,
        as_of_date="2026-04-18",
        write=False,
    )

    explorer_action = out["per_trader"]["explorer"]["actions"][0]
    assert explorer_action["formal_plan_action_hint"] == "reduce"
    assert explorer_action["raw_model_action_hint"] == "keep"
    assert explorer_action["action_hint"] == "reduce"
    assert explorer_action["formal_action_semantics"]["strong_semantics"] is True
    assert explorer_action["raw_model_same_sell_family_with_formal_plan"] is False
    assert explorer_action["same_sell_family_with_formal_plan"] is True
    assert explorer_action["same_direction_with_formal_plan"] is True
    assert explorer_action["action_bridge_applied"] is True
    assert explorer_action["action_bridge_reason"] == "strong_reduce_semantics_bridge_applied"
    assert out["per_trader"]["explorer"]["formal_action_semantics_summary"]["bridge_applied_count"] == 1
