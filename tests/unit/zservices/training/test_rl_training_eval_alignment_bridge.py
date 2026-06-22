"""
文件路径：tests/unit/zservices/training/test_rl_training_eval_alignment_bridge.py
文件名：test_rl_training_eval_alignment_bridge.py
文件职责：验证 RL 训练后 compare summary / manifest metadata 已显式留痕评估尺桥接状态，避免把 SB3 rollout 结果误读成正式真钱等价证据。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.training.rl_training_runtime_eval_diagnostics import (
    _build_post_eval_gate_and_compare_payloads,
)
from zservices.training.rl_training_runtime_eval_flow_helpers import (
    _build_formal_reference_eval_sidecar_contract,
)
from zservices.training.rl_training_runtime_metadata import (
    _apply_completed_manifest_metadata,
    _build_artifact_save_metadata_payload,
)
from zservices.training.rl_training_runtime_promotion import _build_eval_compare_summary


def test_post_eval_compare_summary_marks_engine_family_and_formal_reference_pending() -> None:
    eval_metrics = {
        "profitability_mean": 0.12,
        "profitability_after_fee": 0.08,
        "risk_adjusted_return_mean": 0.2,
        "max_drawdown_mean": -0.04,
        "win_rate_mean": 0.55,
        "trade_win_rate_mean": 0.58,
        "cost_diagnostics": {
            "status": "ready",
            "estimated_fees_ratio_of_notional": {
                "realistic_with_min_commission": 0.01,
            },
        },
        "action_diagnostics": {
            "diagnostics_state": {
                "status": "ready",
            }
        },
    }
    recent_eval_metrics = dict(eval_metrics)

    result = _build_post_eval_gate_and_compare_payloads(
        eval_metrics=eval_metrics,
        recent_eval_metrics=recent_eval_metrics,
        trader_window_eval_metrics={},
        trader_window_band_eval_metrics={},
        trader_type="explorer",
        meta={},
        compare_cfg={"weights": {}},
        min_profitability=0.001,
        min_win_rate=0.01,
        build_eval_compare_summary_fn=_build_eval_compare_summary,
        compute_compare_score_fn=lambda summary, cfg: 1.23,
        build_eval_summary_payload_fn=lambda **kwargs: dict(kwargs["eval_metrics"]),
        curriculum_plan={},
    )

    challenger_compare_summary = result[6]
    assert challenger_compare_summary["evaluation_engine_family"] == "sb3_rollout_env"
    assert (
        challenger_compare_summary["production_reference_engine_family"]
        == "unified_training_evaluator_real_daily_backtest"
    )
    assert challenger_compare_summary["formal_reference_eval"]["status"] == "not_run"
    assert (
        challenger_compare_summary["formal_reference_eval"]["reason"]
        == "research_only_formal_reference_sidecar_not_yet_integrated"
    )
    assert challenger_compare_summary["evaluation_alignment_review"]["status"] == "production_reference_pending"
    assert (
        challenger_compare_summary["evaluation_alignment_review"]["sorting_guidance"]
        == "do_not_read_sb3_rollout_compare_score_as_formal_money_equivalent"
    )


def test_apply_completed_manifest_metadata_mirrors_eval_alignment_fields() -> None:
    manifest_metadata: dict[str, object] = {}
    runtime_metadata: dict[str, object] = {}
    challenger_compare_summary = {
        "evaluation_engine_family": "sb3_rollout_env",
        "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
        "formal_reference_eval": {
            "status": "not_run",
            "reason": "research_only_formal_reference_sidecar_not_yet_integrated",
        },
        "evaluation_alignment_review": {
            "status": "production_reference_pending",
            "facts_only": True,
        },
    }

    _apply_completed_manifest_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        learned_fields_artifact_path=Path("runtime_data/tmp/demo.json"),
        learning_fields_shadow_summary={},
        training_mode="baseline",
        parent_artifact_id=None,
        parent_trader_type=None,
        incumbent_artifact_id_before_run=None,
        optimization_context={},
        compatibility_signature={},
        challenger_compare_summary=challenger_compare_summary,
        challenger_compare_score=0.5,
        promotion_decision={},
        bootstrap_incumbent_decision={},
        disable_incumbent_resolution=False,
    )

    assert manifest_metadata["evaluation_engine_family"] == "sb3_rollout_env"
    assert runtime_metadata["evaluation_engine_family"] == "sb3_rollout_env"
    assert (
        manifest_metadata["production_reference_engine_family"]
        == "unified_training_evaluator_real_daily_backtest"
    )
    assert manifest_metadata["formal_reference_eval"] == challenger_compare_summary["formal_reference_eval"]
    assert runtime_metadata["evaluation_alignment_review"] == challenger_compare_summary["evaluation_alignment_review"]


def test_artifact_save_metadata_payload_includes_eval_alignment_fields() -> None:
    challenger_compare_summary = {
        "evaluation_engine_family": "sb3_rollout_env",
        "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
        "formal_reference_eval": {
            "status": "not_run",
            "reason": "research_only_formal_reference_sidecar_not_yet_integrated",
        },
        "evaluation_alignment_review": {
            "status": "production_reference_pending",
            "facts_only": True,
        },
    }

    payload = _build_artifact_save_metadata_payload(
        trainer="trader_rl_runtime",
        trader_type="explorer",
        run_id="demo_run",
        as_of_date="2026-06-22",
        window_days=20,
        seed=1,
        stage="broad_then_fine",
        algo="PPO",
        algo_cfg={},
        broad_stats={},
        fine_stats={},
        manifest_path=Path("runtime_data/training_runs/demo_run/manifest.json"),
        training_mode="baseline",
        parent_artifact_id=None,
        parent_trader_type=None,
        incumbent_artifact_id_before_run=None,
        optimization_context={},
        compatibility_signature={},
        shadow_reset_policy={},
        training_budget_effective={},
        curriculum_window_plan={},
        challenger_compare_summary=challenger_compare_summary,
        challenger_compare_score=0.5,
        compare_score_formula={},
        promotion_decision={},
        quality_gate={},
        evidence_gate={},
        warm_start={},
        disable_incumbent_resolution=False,
    )

    assert payload["evaluation_engine_family"] == "sb3_rollout_env"
    assert payload["production_reference_engine_family"] == "unified_training_evaluator_real_daily_backtest"
    assert payload["formal_reference_eval"] == challenger_compare_summary["formal_reference_eval"]
    assert payload["evaluation_alignment_review"] == challenger_compare_summary["evaluation_alignment_review"]


def test_formal_reference_sidecar_contract_generates_registry_override_and_request(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-06-22T00:00:00+00:00",
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="explorer",
        as_of_date="2026-06-22",
        artifact_id="explorer_candidate_artifact",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
    )

    assert result["status"] == "planned"
    request_path = Path(str(result["request_path"]))
    registry_override_path = Path(str(result["registry_override_path"]))
    assert request_path.exists()
    assert registry_override_path.exists()

    request_payload = json.loads(request_path.read_text(encoding="utf-8"))
    registry_override_payload = json.loads(registry_override_path.read_text(encoding="utf-8"))
    assert request_payload["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert request_payload["alignment_mode"] == "formal-current"
    assert request_payload["horizons"] == [25]
    assert result["requested_horizons"] == [25]
    assert request_payload["trader_rl_serving_registry_override_path"] == str(
        registry_override_path.as_posix()
    )
    assert registry_override_payload["incumbents"]["explorer"]["artifact_id"] == "explorer_candidate_artifact"
