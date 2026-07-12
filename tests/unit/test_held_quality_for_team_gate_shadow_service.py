"""
文件路径：tests/unit/test_held_quality_for_team_gate_shadow_service.py
文件名：test_held_quality_for_team_gate_shadow_service.py
文件职责：保护 Team Gate held 聚合 shadow 的只读契约。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_type_hints

from zservices.preflight import held_quality_for_team_gate_shadow_service
from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    build_held_quality_for_team_gate_shadow_summary,
    generate_held_quality_for_team_gate_shadow,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _require_text(value: object) -> str:
    assert isinstance(value, str)
    return value


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_held_quality_shadow_keeps_typed_readout_boundaries() -> None:
    generate_hints = get_type_hints(generate_held_quality_for_team_gate_shadow)
    summary_hints = get_type_hints(build_held_quality_for_team_gate_shadow_summary)
    assert generate_hints["return"] is held_quality_for_team_gate_shadow_service.HeldQualityShadowPayload
    assert summary_hints["return"] is held_quality_for_team_gate_shadow_service.HeldQualityShadowCompactSummary


def test_generate_held_quality_shadow_aggregates_trader_level_only(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime_data"
    _write_json(
        runtime / "tmp" / "held_action_formal_candidate_evidence_last.json",
        {
            "by_trader": {
                "stable": {
                    "held_action_count": 10,
                    "supervised_action_count": 10,
                    "same_direction_count": 6,
                    "formal_candidate_allowed_count": 5,
                    "rule_fallback_count": 0,
                },
                "trend": {
                    "held_action_count": 4,
                    "supervised_action_count": 4,
                    "same_direction_count": 1,
                    "formal_candidate_allowed_count": 1,
                    "rule_fallback_count": 0,
                },
            }
        },
    )
    _write_json(
        runtime / "tmp" / "held_action_h3_independent_override_readiness_last.json",
        {
            "by_trader": {
                "stable": {"sample_count": 20, "h3_candidate": False, "primary_block_reason": "h3_compare_not_ready"},
                "trend": {"sample_count": 10, "h3_candidate": False, "primary_block_reason": "h3_compare_not_ready"},
                "opportunistic": {"sample_count": 0, "h3_candidate": False, "primary_block_reason": "no_held_actions"},
                "explorer": {"sample_count": 5, "h3_candidate": False, "primary_block_reason": "h3_compare_not_ready"},
            }
        },
    )

    out = generate_held_quality_for_team_gate_shadow(input_root=runtime, output_root=runtime, write=True)

    assert out["status"] == "shadow_ready"
    assert out["rl_feedback_policy"] == "forbid_direct_feedback_except_auxiliary_context_experiment"
    assert out["default_rl_feedback_allowed"] is False
    assert out["formal_rl_feedback_allowed"] is False
    assert out["allowed_rl_research_mode"] == "auxiliary_context_experiment"
    assert set(_require_texts(out["forbidden_rl_feedback_surfaces"])) == {
        "reward",
        "observation",
        "training_label",
        "serving",
    }
    assert out["team_gate_shadow_allowed"] is True
    assert out["team_gate_formal_weight_allowed"] is False
    assert out["behavior_changed"] is False
    assert out["formal_holding_decision_override"] is False
    assert out["summary"]["usable_trader_count"] == 2
    assert out["by_trader"]["stable"]["same_direction_rate"] == 0.6
    assert out["by_trader"]["stable"]["conflict_rate"] == 0.4
    assert out["by_trader"]["trend"]["conflict_count"] == 3
    assert out["by_trader"]["opportunistic"]["stability_bucket"] == "no_held_actions"
    metric_semantics = _require_object(out["metric_semantics"])
    assert (
        metric_semantics["same_direction_rate"]
        == "compatibility_with_current_formal_plan_direction_only_not_correctness_or_profitability"
    )
    assert "wrong_baseline" in _require_text(metric_semantics["baseline_warning"])
    assert "team_gate_formal_weight_change_forbidden" in _require_texts(out["global_blockers"])
    saved = json.loads((runtime / "tmp" / "held_quality_for_team_gate_shadow_last.json").read_text(encoding="utf-8"))
    assert saved["consumer_boundaries"]["forbidden"][0] == "Team Gate formal weight"
    assert saved["rl_feedback_policy"] == "forbid_direct_feedback_except_auxiliary_context_experiment"


def test_build_held_quality_shadow_summary_compacts_missing_traders() -> None:
    out = build_held_quality_for_team_gate_shadow_summary(
        {
            "status": "shadow_ready",
            "current_stage": "h3_team_gate_held_shadow",
            "apply_path": "capital_behavior_change",
            "rl_feedback_policy": "forbid_direct_feedback_except_auxiliary_context_experiment",
            "default_rl_feedback_allowed": False,
            "team_gate_shadow_allowed": True,
            "team_gate_formal_weight_allowed": False,
            "behavior_changed": False,
            "formal_holding_decision_override": False,
            "summary": {"headline": "ok", "usable_trader_count": 1, "blocked_trader_count": 3},
            "global_blockers": ["team_gate_formal_weight_change_forbidden"],
            "by_trader": {"stable": {"held_action_count": 2, "same_direction_count": 1, "conflict_count": 1}},
        }
    )

    assert out["status"] == "shadow_ready"
    assert out["rl_feedback_policy"] == "forbid_direct_feedback_except_auxiliary_context_experiment"
    assert out["default_rl_feedback_allowed"] is False
    assert out["team_gate_formal_weight_allowed"] is False
    assert out["by_trader"]["stable"]["held_action_count"] == 2
    assert out["by_trader"]["trend"]["stability_bucket"] == "missing"
