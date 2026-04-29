"""
文件路径：tests/unit/test_held_action_h3_independent_override_readiness_service.py
文件名：test_held_action_h3_independent_override_readiness_service.py
文件职责：保护 H3 independent_override 只读准入研究卡契约。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.held_action_h3_independent_override_readiness_service import (
    build_h3_apply_candidate_dry_run_fixture_diff,
    build_h3_independent_override_readiness_summary,
    generate_held_action_h3_independent_override_readiness,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_h3_apply_candidate_dry_run_fixture_diff_passes_when_only_h3_candidate_changes() -> None:
    baseline = {
        "orders": [],
        "positions": {"000001.SZ": {"qty": 100}},
        "signals": [
            {
                "trader_type": "stable",
                "symbol": "000001.SZ",
                "seat_action_mode": "held_exit",
                "signal_action": "sell",
                "target_position": 0.0,
                "target_pct": 0.0,
                "action_hint": "sell",
                "projection": {"next_action": "sell"},
            }
        ],
    }
    candidate = {
        "orders": [],
        "positions": {"000001.SZ": {"qty": 100}},
        "signals": [
            {
                "trader_type": "stable",
                "symbol": "000001.SZ",
                "seat_action_mode": "held_exit",
                "signal_action": "sell",
                "target_position": 0.0,
                "target_pct": 0.0,
                "action_hint": "sell",
                "projection": {"next_action": "sell"},
                "h3_apply_candidate": {
                    "owner_candidate": "h3_independent_override",
                    "held_action": "held_exit",
                    "reason": "fixture_only",
                },
            }
        ],
    }

    out = build_h3_apply_candidate_dry_run_fixture_diff(
        baseline_plan=baseline,
        candidate_plan=candidate,
    )

    assert out["status"] == "passed_h3_apply_candidate_dry_run_scope_check"
    assert out["formal_apply_allowed"] is False
    assert out["behavior_changed"] is False
    assert out["h3_candidate_row_count"] == 1
    assert out["blockers"] == []
    assert out["protected_plan_deltas"] == []
    assert out["protected_signal_deltas"] == []
    assert out["allowed_signal_deltas"][0]["field"] == "h3_apply_candidate"
    assert out["profit_improvement_required"] is False
    assert out["long_compare_required"] is False


def test_h3_apply_candidate_dry_run_fixture_diff_blocks_protected_signal_and_order_changes() -> None:
    baseline = {
        "orders": [],
        "positions": {},
        "signals": [
            {
                "trader_type": "trend",
                "symbol": "000002.SZ",
                "seat_action_mode": "held_reduce",
                "signal_action": "sell",
                "target_position": 0.2,
                "action_hint": "sell",
            }
        ],
    }
    candidate = {
        "orders": [{"symbol": "000002.SZ", "side": "sell"}],
        "positions": {},
        "signals": [
            {
                "trader_type": "trend",
                "symbol": "000002.SZ",
                "seat_action_mode": "held_reduce",
                "signal_action": "sell",
                "target_position": 0.0,
                "action_hint": "sell",
                "h3_candidate_held_action": "buy",
            }
        ],
    }

    out = build_h3_apply_candidate_dry_run_fixture_diff(
        baseline_plan=baseline,
        candidate_plan=candidate,
    )

    assert out["status"] == "blocked_h3_apply_candidate_dry_run"
    assert "orders_or_positions_changed" in out["blockers"]
    assert "protected_signal_fields_changed" in out["blockers"]
    assert "h3_candidate_outside_held_action_family" in out["blockers"]
    assert out["protected_plan_deltas"][0]["field"] == "orders"
    assert out["protected_signal_deltas"][0]["field"] == "target_position"
    assert out["candidate_scope_violations"][0]["value"] == "buy"
    assert out["formal_apply_allowed"] is False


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
