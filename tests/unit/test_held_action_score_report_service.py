"""
文件路径：tests/unit/test_held_action_score_report_service.py
文件名：test_held_action_score_report_service.py
文件职责：保护 held_action_score 影子读板服务的最小契约，避免误接入正式持仓裁决、下单或 RL 训练标签。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.held_action_score_report_service import generate_held_action_score_report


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
                    "urgency": 0.63,
                    "target_position": 0.08,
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
    assert stable_action["snapshot_metrics"]["current_position_ratio"] == 0.02
    assert "target_position" not in _walk_keys(stable_action)
    trend_action = out["per_trader"]["trend"]["actions"][0]
    assert trend_action["action_hint"] == "reduce"
    assert trend_action["reasoning_key"] == "held_reduce_minimal"
    assert out["per_trader"]["opportunistic"]["status"] == "missing_held_action_inputs"
    assert (output_root / "tmp" / "held_action_score_report_last.json").exists()
    history_files = list((output_root / "tmp" / "held_action_score_report_history").glob("2026-04-18_*.json"))
    assert history_files


def test_generate_held_action_score_report_marks_missing_inputs(tmp_path: Path) -> None:
    out = generate_held_action_score_report(
        output_root=tmp_path / "runtime_data",
        reports_root=tmp_path / "reports" / "trader_plans",
        write=False,
    )

    assert out["status"] == "missing_held_action_score_inputs"
    assert out["formal_use_allowed"] is False
    assert out["summary"]["available_trader_count"] == 0
    assert out["per_trader"]["stable"]["status"] == "missing_held_action_inputs"


def test_generate_held_action_score_report_uses_supervised_shadow_when_available(tmp_path: Path, monkeypatch) -> None:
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
        lambda *_args, **_kwargs: {
            "held_action_source_mode": "supervised_shadow",
            "held_action_shadow_version_id": "supervised_shadow::held_demo",
            "held_action_shadow_label_version": "held_action_shadow_label_hold_quality_v1",
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "held_action_shadow_trained_at": "2026-04-20T11:00:00+08:00",
            "held_action_shadow_status": "supervised_shadow_trained",
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_supervised_shadow_models",
        lambda **_kwargs: {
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
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._predict_supervised_held_action_score",
        lambda **_kwargs: {
            "score": 0.71,
            "raw_score": 0.44,
            "raw_percentile": 0.71,
            "score_calibration_mode": "empirical_quantile_v1",
            "score_source": "supervised_shadow_model",
            "predicted_action_hint": "keep",
            "model_path": "models/held_action_shadow_supervised/trend__demo.pkl",
            "label_version": "held_action_shadow_label_hold_quality_v1",
            "label_spec": {"label_horizons": {"returns": [5, 10, 20], "risks": [5, 10, 20]}},
        },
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
    assert trend_action["formal_candidate_allowed"] is False
    assert trend_action["label_version"] == "held_action_shadow_label_hold_quality_v1"


def test_generate_held_action_score_report_keeps_four_traders_under_one_supervised_framework(tmp_path: Path, monkeypatch) -> None:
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
        lambda *_args, **_kwargs: {
            "held_action_source_mode": "supervised_shadow",
            "held_action_shadow_version_id": "supervised_shadow::held_demo",
            "held_action_shadow_label_version": "held_action_shadow_label_hold_quality_v1",
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "held_action_shadow_trained_at": "2026-04-20T11:00:00+08:00",
            "held_action_shadow_status": "supervised_shadow_trained",
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_supervised_shadow_models",
        lambda **_kwargs: {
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
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._predict_supervised_held_action_score",
        lambda **_kwargs: None,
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
    assert stable_action["score_source"] == "supervised_pending_rule_fallback"
    assert stable_action["formal_candidate_allowed"] is False
    assert stable_action["formal_candidate_mode"] == "same_direction_only"


def test_generate_held_action_score_report_tolerates_none_supervised_features(tmp_path: Path, monkeypatch) -> None:
    class _DummyPipeline:
        def predict(self, X):  # noqa: N803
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
        lambda *_args, **_kwargs: {
            "held_action_source_mode": "supervised_shadow",
            "held_action_shadow_version_id": "supervised_shadow::held_demo",
            "held_action_shadow_label_version": "held_action_shadow_label_hold_quality_v1",
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "held_action_shadow_trained_at": "2026-04-20T11:00:00+08:00",
            "held_action_shadow_status": "supervised_shadow_trained",
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service._load_supervised_shadow_models",
        lambda **_kwargs: {
            "status": "ok",
            "manifest_path": "runtime_data/held_action_shadow_supervised/demo.json",
            "models": {
                "trend": {
                    "pipeline": _DummyPipeline(),
                    "feature_cols": ["feat_a", "feat_b"],
                    "model_path": "models/held_action_shadow_supervised/trend__demo.pkl",
                    "label_version": "held_action_shadow_label_hold_quality_v1",
                    "label_spec": {"label_horizons": {"returns": [5, 10, 20], "risks": [5, 10, 20]}},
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
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service.load_ohlcv_df_for_shadow",
        lambda **_kwargs: object(),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service.build_held_action_feature_row",
        lambda **_kwargs: {"feat_a": None, "feat_b": 0.35},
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
