"""
文件路径：tests/unit/test_held_action_h3_independent_override_readiness_service.py
文件名：test_held_action_h3_independent_override_readiness_service.py
文件职责：保护 H3 independent_override 只读准入研究卡契约。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.held_action_h3_independent_override_readiness_service import (
    build_h3_independent_override_readiness_summary,
    generate_held_action_h3_independent_override_readiness,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_generate_h3_readiness_freezes_global_enable_and_keeps_four_traders(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime_data"
    manifest_path = runtime / "held_action_shadow_supervised" / "manifest.json"
    _write_json(
        runtime / "tmp" / "held_action_formal_candidate_evidence_last.json",
        {
            "h2_candidate_by_trader": {
                "stable": True,
                "trend": True,
                "opportunistic": False,
                "explorer": True,
            },
            "formal_disabled_with_reason_by_trader": {
                "stable": "system_level_apply_not_requested",
                "trend": "system_level_apply_not_requested",
                "opportunistic": "no_held_actions_in_window",
                "explorer": "system_level_apply_not_requested",
            },
        },
    )
    _write_json(
        runtime / "tmp" / "held_action_shadow_training_last.json",
        {
            "status": "supervised_shadow_trained",
            "resolved_shadow_metadata": {
                "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/manifest.json"
            },
            "sample_stats": {
                "by_trader_counts": {
                    "stable": 20,
                    "trend": 20,
                    "opportunistic": 0,
                    "explorer": 20,
                }
            },
        },
    )
    _write_json(
        manifest_path,
        {
            "sample_count_by_trader": {
                "stable": 20,
                "trend": 20,
                "opportunistic": 0,
                "explorer": 20,
            },
            "model_readiness_by_trader": {
                "stable": "trained",
                "trend": "trained",
                "opportunistic": "insufficient_samples",
                "explorer": "trained",
            },
            "feature_cols_by_trader": {
                "stable": ["confidence_0_1", "return_5d", "stable_extra"],
                "trend": ["confidence_0_1", "return_5d", "trend_extra"],
                "opportunistic": ["confidence_0_1", "return_5d", "opportunistic_extra"],
                "explorer": ["confidence_0_1", "return_5d", "explorer_extra"],
            },
        },
    )
    _write_json(
        runtime / "promotion_evidence_last.json",
        {
            "recommendation": {"decision": "propose_pause_and_investigate"},
            "profitability_gate": {
                "blocks_formal_capital_action": True,
            },
        },
    )
    _write_json(runtime / "profit_path_diagnostics_last.json", {"status": "ok"})

    out = generate_held_action_h3_independent_override_readiness(
        input_root=runtime,
        output_root=runtime,
        write=True,
    )

    assert out["status"] == "blocked_h3_frozen"
    assert out["apply_path"] == "capital_behavior_change"
    assert out["rl_feedback_policy"] == "forbid_direct_feedback_except_auxiliary_context_experiment"
    assert out["default_rl_feedback_allowed"] is False
    assert out["formal_rl_feedback_allowed"] is False
    assert out["allowed_rl_research_mode"] == "auxiliary_context_experiment"
    assert set(out["forbidden_rl_feedback_surfaces"]) == {"reward", "observation", "training_label", "serving"}
    assert out["global_h3_enable_allowed"] is False
    assert out["formal_apply_allowed"] is False
    assert out["behavior_changed"] is False
    assert out["formal_holding_decision_override"] is False
    assert out["all_trader_enable_policy"] == "all_or_none"
    assert set(out["by_trader"]) == {"stable", "trend", "opportunistic", "explorer"}
    assert out["shared_feature_cols"] == ["confidence_0_1", "return_5d"]
    assert out["independent_feature_cols_by_trader"]["trend"] == ["trend_extra"]
    assert out["h3_candidate_by_trader"]["stable"] is False
    assert "h3_compare_not_ready" in out["readiness_block_reason_by_trader"]["stable"]
    assert "no_held_actions_in_window" in out["readiness_block_reason_by_trader"]["opportunistic"]
    assert "promotion_recommendation_blocked" in out["global_blockers"]
    saved = json.loads(
        (runtime / "tmp" / "held_action_h3_independent_override_readiness_last.json").read_text(encoding="utf-8")
    )
    assert saved["consumer_boundaries"]["forbidden"][0] == "formal holding decision"
    assert saved["rl_feedback_policy"] == "forbid_direct_feedback_except_auxiliary_context_experiment"


def test_build_h3_readiness_summary_is_compact_and_defaults_missing() -> None:
    out = build_h3_independent_override_readiness_summary(
        {
            "status": "blocked_h3_frozen",
            "current_stage": "h3_research_readiness",
            "apply_path": "capital_behavior_change",
            "rl_feedback_policy": "forbid_direct_feedback_except_auxiliary_context_experiment",
            "default_rl_feedback_allowed": False,
            "global_h3_enable_allowed": False,
            "formal_apply_allowed": False,
            "behavior_changed": False,
            "formal_holding_decision_override": False,
            "all_trader_enable_policy": "all_or_none",
            "shared_feature_cols": ["a", "b"],
            "feature_scope_mode": "shared_held_factors_plus_trader_specific_features",
            "summary": {"headline": "H3 frozen", "ready_trader_count": 0, "blocked_trader_count": 4},
            "global_blockers": ["h3_compare_not_ready"],
            "by_trader": {"stable": {"sample_count": 2, "readiness_block_reasons": ["h3_compare_not_ready"]}},
        }
    )

    assert out["status"] == "blocked_h3_frozen"
    assert out["rl_feedback_policy"] == "forbid_direct_feedback_except_auxiliary_context_experiment"
    assert out["default_rl_feedback_allowed"] is False
    assert out["global_h3_enable_allowed"] is False
    assert out["shared_feature_count"] == 2
    assert out["by_trader"]["stable"]["sample_count"] == 2
    assert out["by_trader"]["trend"]["readiness_status"] == "missing"
