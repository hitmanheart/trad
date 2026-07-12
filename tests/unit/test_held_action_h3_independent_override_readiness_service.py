"""
文件路径：tests/unit/test_held_action_h3_independent_override_readiness_service.py
文件名：test_held_action_h3_independent_override_readiness_service.py
文件职责：保护 H3 independent_override 只读准入研究卡契约。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, get_type_hints

from zservices.preflight.held_action_h3_independent_override_readiness_service import (
    _build_minimal_responsibility_handoff_card_gap_audit,
    _build_minimal_responsibility_handoff_static_contract,
    _build_responsibility_handoff_admission_review,
    _build_trader_readiness,
    build_h3_apply_candidate_dry_run_fixture_diff,
    build_h3_apply_candidate_real_plan_cache_diff,
    build_h3_apply_candidate_real_plan_cache_diff_scan,
    build_h3_independent_override_readiness_summary,
    build_h3_single_signal_formal_apply_real_plan_cache_probe,
    build_h3_single_signal_formal_apply_real_plan_cache_probe_scan,
    build_h3_small_scope_formal_apply_fixture_contract,
    generate_held_action_h3_independent_override_readiness,
)


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _mapping_rows(value: object) -> list[Mapping[str, object]]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    return [_mapping_or_empty(item) for item in value if isinstance(item, Mapping)]


def _string_values(value: object) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    return [str(item) for item in value]


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_build_trader_readiness_contract_is_typed() -> None:
    hints = get_type_hints(_build_trader_readiness)

    out = _build_trader_readiness(
        trader="stable",
        h2_candidate_by_trader={"stable": False},
        h2_reason_by_trader={"stable": "same_direction_missing"},
        sample_count_by_trader={"stable": 0},
        model_readiness_by_trader={"stable": "insufficient_samples"},
        feature_cols_by_trader={"stable": []},
        capital_blocker="promotion_recommendation_blocked",
    )

    assert hints["return"].__name__ == "TraderReadinessRow"
    assert out["trader_type"] == "stable"
    assert out["readiness_status"] == "blocked"
    assert out["readiness_block_reasons"] == [
        "no_training_samples",
        "model_not_trained",
        "feature_cols_missing",
        "same_direction_missing",
        "h3_compare_not_ready",
        "promotion_recommendation_blocked",
    ]
    assert out["primary_block_reason"] == "no_training_samples"


def test_minimal_responsibility_handoff_static_contract_is_typed() -> None:
    hints = get_type_hints(_build_minimal_responsibility_handoff_static_contract)

    out = _build_minimal_responsibility_handoff_static_contract({"status": "blocked_h3_frozen"})

    assert hints["return"].__name__ == "MinimalResponsibilityHandoffStaticContract"
    assert out["source_status"] == "blocked_h3_frozen"
    assert out["formal_apply_allowed"] is False
    assert "held_exit" in out["covered_actions"]
    assert "order_generation" in out["not_covered_actions"]
    assert "held_add" in out["rl_outputs_removed_or_retained"]["retained_now"]
    assert out["money_gate_readout"]["advisory_status"] == "advisory_only_for_responsibility_handoff"


def test_minimal_responsibility_handoff_gap_audit_contract_is_typed() -> None:
    hints = get_type_hints(_build_minimal_responsibility_handoff_card_gap_audit)

    out = _build_minimal_responsibility_handoff_card_gap_audit(
        {
            "schema_version": "held_action_h3_independent_override_readiness_v0",
            "status": "blocked_h3_frozen",
            "apply_path": "capital_behavior_change",
            "by_trader": {"stable": {"readiness_status": "blocked"}},
            "rl_feedback_policy": "forbid_direct_feedback",
            "rollback_plan": "ignore_readiness_card",
            "global_blockers": ["h3_compare_not_ready"],
            "forbidden_override_scope": ["order_generation", "target_position"],
            "forbidden_rl_feedback_surfaces": ["reward", "observation", "training_label", "serving"],
            "evidence_refs": {"held_action_shadow_manifest": "manifest.json"},
            "artifacts": {"last_path": "last.json", "history_dir": "history"},
            "consumer_boundaries": {
                "allowed": ["formal_evidence_summary", "trading_plan_brief", "review_case_pack"],
            },
        }
    )

    assert hints["return"].__name__ == "MinimalResponsibilityHandoffGapAudit"
    assert out["status"] == "ready_minimal_card_complete"
    assert out["missing_field_count"] == 0
    assert out["static_contract_applied"] is True
    assert out["formal_apply_allowed_after_audit"] is False
    assert "owner_module" in out["present_fields"]["identity"]
    assert "advisory_status" in out["present_fields"]["money_gate_readout"]


def test_responsibility_handoff_admission_review_contract_is_typed() -> None:
    hints = get_type_hints(_build_responsibility_handoff_admission_review)
    payload = {
        "schema_version": "held_action_h3_independent_override_readiness_v0",
        "status": "blocked_h3_frozen",
        "apply_path": "capital_behavior_change",
        "by_trader": {"stable": {"readiness_status": "blocked"}},
        "rl_feedback_policy": "forbid_direct_feedback",
        "rollback_plan": "ignore_readiness_card",
        "global_blockers": ["h3_compare_not_ready"],
        "forbidden_override_scope": ["order_generation", "target_position"],
        "forbidden_rl_feedback_surfaces": ["reward", "observation", "training_label", "serving"],
        "evidence_refs": {"held_action_shadow_manifest": "manifest.json"},
        "artifacts": {"last_path": "last.json", "history_dir": "history"},
        "consumer_boundaries": {
            "allowed": ["formal_evidence_summary", "trading_plan_brief", "review_case_pack"],
        },
        "formal_apply_allowed": False,
        "global_h3_enable_allowed": False,
        "behavior_changed": False,
        "apply_candidate_real_plan_cache_diff_scan": {
            "status": "passed_h3_real_plan_cache_diff_scan_scope_check",
            "valid_sample_count": 3,
            "min_valid_samples": 3,
            "protected_plan_delta_count": 0,
            "protected_signal_delta_count": 0,
            "blockers": [],
        },
    }
    static_contract = _build_minimal_responsibility_handoff_static_contract(payload)
    gap_audit = _build_minimal_responsibility_handoff_card_gap_audit(
        {**payload, "minimal_responsibility_handoff_static_contract": dict(static_contract)}
    )

    out = _build_responsibility_handoff_admission_review(
        payload=payload,
        static_contract=static_contract,
        gap_audit=gap_audit,
    )

    assert hints["return"].__name__ == "ResponsibilityHandoffAdmissionReview"
    assert out["status"] == "ready_for_responsibility_handoff_contract_review_not_formal_apply"
    assert out["contract_material_ready"] is True
    assert out["responsibility_handoff_admission_allowed"] is True
    assert out["formal_apply_allowed"] is False
    assert out["still_required_before_formal_apply"] == []
    checklist = out["formal_apply_precheck_minimal_checklist"]
    assert checklist["status"] == "complete_h3_responsibility_handoff_checklist_formal_apply_still_frozen"
    assert checklist["formal_apply_allowed_after_checklist"] is False


def test_h3_apply_candidate_dry_run_fixture_diff_passes_when_only_h3_candidate_changes() -> None:
    baseline: dict[str, object] = {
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
    candidate: dict[str, object] = {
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
    allowed_signal_deltas = _mapping_rows(out.get("allowed_signal_deltas"))
    assert allowed_signal_deltas
    assert allowed_signal_deltas[0].get("field") == "h3_apply_candidate"
    assert out["profit_improvement_required"] is False
    assert out["long_compare_required"] is False


def test_h3_behavior_delta_dry_run_fixture_diff_passes_without_protected_behavior_delta() -> None:
    baseline: dict[str, object] = {
        "orders": [],
        "positions": {"000001.SZ": {"qty": 100}},
        "signals": [
            {
                "trader_type": "stable",
                "symbol": "000001.SZ",
                "seat_action_mode": "held_keep",
                "signal_action": "hold",
                "target_position": 0.5,
                "target_pct": 0.5,
                "action_hint": "hold",
                "projection": {"next_action": "hold"},
            }
        ],
    }
    candidate: dict[str, object] = {
        "orders": [],
        "positions": {"000001.SZ": {"qty": 100}},
        "signals": [
            {
                "trader_type": "stable",
                "symbol": "000001.SZ",
                "seat_action_mode": "held_keep",
                "signal_action": "hold",
                "target_position": 0.5,
                "target_pct": 0.5,
                "action_hint": "hold",
                "projection": {"next_action": "hold"},
                "h3_candidate_held_action": "held_reduce",
                "h3_held_behavior_delta_dry_run": {
                    "status": "candidate_detected_formal_behavior_delta_still_frozen",
                    "current_held_action": "held_keep",
                    "candidate_held_action": "held_reduce",
                    "behavior_delta_candidate_detected": True,
                    "formal_behavior_delta_allowed": False,
                    "behavior_changed": False,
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
    allowed_signal_deltas = _mapping_rows(out.get("allowed_signal_deltas"))
    assert {row.get("field") for row in allowed_signal_deltas} == {
        "h3_candidate_held_action",
        "h3_held_behavior_delta_dry_run",
    }
    assert "h3_held_behavior_delta_dry_run" in _string_values(out.get("allowed_signal_fields"))


def test_h3_apply_candidate_dry_run_fixture_diff_blocks_protected_signal_and_order_changes() -> None:
    baseline: dict[str, object] = {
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
    candidate: dict[str, object] = {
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
    blockers = _string_values(out.get("blockers"))
    protected_plan_deltas = _mapping_rows(out.get("protected_plan_deltas"))
    protected_signal_deltas = _mapping_rows(out.get("protected_signal_deltas"))
    candidate_scope_violations = _mapping_rows(out.get("candidate_scope_violations"))
    assert "orders_or_positions_changed" in blockers
    assert "protected_signal_fields_changed" in blockers
    assert "h3_candidate_outside_held_action_family" in blockers
    assert protected_plan_deltas and protected_plan_deltas[0].get("field") == "orders"
    assert protected_signal_deltas and protected_signal_deltas[0].get("field") == "target_position"
    assert candidate_scope_violations and candidate_scope_violations[0].get("value") == "buy"
    assert out["formal_apply_allowed"] is False


def test_h3_small_scope_formal_apply_fixture_contract_explains_single_signal_delta() -> None:
    baseline: dict[str, object] = {
        "orders": [],
        "positions": {"000001.SZ": {"qty": 100, "target_position": 0.5}},
        "signals": [
            {
                "trader_type": "stable",
                "symbol": "000001.SZ",
                "seat_action_mode": "held_keep",
                "signal_action": "hold",
                "target_position": 0.5,
                "target_pct": 0.5,
                "action_hint": "hold",
                "projection": {"next_action": "hold"},
                "reward": 0.0,
                "observation": {"x": 1},
                "action_space": "incumbent",
                "training_label": "keep",
            }
        ],
        "reward": 0.0,
        "observation": {"x": 1},
        "action_space": "incumbent",
        "training_label": "keep",
    }
    candidate: dict[str, object] = {
        "orders": [{"symbol": "000001.SZ", "side": "sell", "target_position": 0.3}],
        "positions": {"000001.SZ": {"qty": 100, "target_position": 0.3}},
        "h3_small_scope_formal_apply_contract": {
            "owner": "h3_independent_override",
            "explained_plan_fields": ["orders", "positions"],
        },
        "signals": [
            {
                "trader_type": "stable",
                "symbol": "000001.SZ",
                "seat_action_mode": "held_reduce",
                "signal_action": "sell",
                "target_position": 0.3,
                "target_pct": 0.3,
                "action_hint": "reduce",
                "projection": {"next_action": "reduce"},
                "reward": 0.0,
                "observation": {"x": 1},
                "action_space": "incumbent",
                "training_label": "keep",
                "h3_formal_apply_contract": {
                    "owner": "h3_independent_override",
                    "current_held_action": "held_keep",
                    "candidate_held_action": "held_reduce",
                    "explained_signal_fields": [
                        "seat_action_mode",
                        "signal_action",
                        "target_position",
                        "target_pct",
                        "action_hint",
                        "projection",
                    ],
                },
            }
        ],
        "reward": 0.0,
        "observation": {"x": 1},
        "action_space": "incumbent",
        "training_label": "keep",
    }

    out = build_h3_small_scope_formal_apply_fixture_contract(
        baseline_plan=baseline,
        candidate_plan=candidate,
    )

    assert out["status"] == "passed_h3_small_scope_formal_apply_fixture_contract"
    assert out["runtime_apply_enabled"] is False
    assert out["formal_apply_allowed"] is False
    assert out["formal_behavior_delta_allowed"] is False
    assert out["behavior_changed"] is False
    assert out["changed_signal_count"] == 1
    assert out["blockers"] == []
    assert out["unexplained_behavior_deltas"] == []
    assert out["forbidden_deltas"] == []
    explained_behavior_deltas = _mapping_rows(out.get("explained_behavior_deltas"))
    assert {row.get("field") for row in explained_behavior_deltas} >= {
        "orders",
        "positions",
        "target_position",
        "action_hint",
    }
    assert "training_label" in _string_values(out.get("forbidden_fields"))
    assert out["profit_improvement_required"] is False
    assert "h3_formal_apply_allowed" in _string_values(out.get("must_not_read_as"))


def test_h3_small_scope_formal_apply_fixture_contract_blocks_unexplained_or_training_delta() -> None:
    baseline: dict[str, object] = {
        "orders": [],
        "positions": {},
        "signals": [
            {
                "trader_type": "stable",
                "symbol": "000001.SZ",
                "seat_action_mode": "held_keep",
                "target_position": 0.5,
                "action_hint": "hold",
                "training_label": "keep",
            }
        ],
        "training_label": "keep",
    }
    candidate: dict[str, object] = {
        "orders": [],
        "positions": {},
        "signals": [
            {
                "trader_type": "stable",
                "symbol": "000001.SZ",
                "seat_action_mode": "held_reduce",
                "target_position": 0.3,
                "action_hint": "reduce",
                "training_label": "reduce",
            }
        ],
        "training_label": "reduce",
    }

    out = build_h3_small_scope_formal_apply_fixture_contract(
        baseline_plan=baseline,
        candidate_plan=candidate,
    )

    assert out["status"] == "blocked_h3_small_scope_formal_apply_fixture_contract"
    blockers = _string_values(out.get("blockers"))
    assert "unexplained_behavior_deltas" in blockers
    assert "forbidden_reward_observation_action_space_training_or_serving_delta" in blockers
    assert out["formal_apply_allowed"] is False
    forbidden_deltas = _mapping_rows(out.get("forbidden_deltas"))
    assert forbidden_deltas and forbidden_deltas[0].get("field") == "training_label"


def test_h3_apply_candidate_real_plan_cache_diff_annotates_existing_held_position(tmp_path: Path) -> None:
    plan_path = tmp_path / "reports" / "trader_plans" / "2026-04-27" / "trading_plan_final.json"
    _write_json(
        plan_path,
        {
            "trading_plan": {"orders": []},
            "positions": {"000725.SZ": {"qty": 100}},
            "signals": [
                {
                    "owner_trader": "stable",
                    "symbol": "000725.SZ",
                    "current_position": 0.10,
                    "target_position": 0.0,
                    "target_pct": 0.0,
                    "action_hint": "",
                    "signal_action": "",
                    "projection": {"next_action": "sell"},
                    "seat_action_mode": "",
                }
            ],
        },
    )

    out = build_h3_apply_candidate_real_plan_cache_diff(plan_path=plan_path)

    assert out["status"] == "passed_h3_apply_candidate_dry_run_scope_check"
    assert out["dry_run_scope"] == "h3_apply_candidate_real_plan_cache_diff"
    assert out["selected_signal_index"] == 0
    assert out["selected_h3_candidate_action"] == "held_exit"
    assert out["fixture_source"] == "real_plan_cache_candidate_annotation_only"
    assert out["protected_plan_deltas"] == []
    assert out["protected_signal_deltas"] == []
    allowed_signal_deltas = _mapping_rows(out.get("allowed_signal_deltas"))
    assert allowed_signal_deltas and allowed_signal_deltas[0].get("field") == "h3_apply_candidate"
    assert out["formal_apply_allowed"] is False


def test_h3_apply_candidate_real_plan_cache_diff_skips_plan_without_held_position(tmp_path: Path) -> None:
    plan_path = tmp_path / "reports" / "trader_plans" / "2026-04-27" / "trading_plan_final.json"
    _write_json(
        plan_path,
        {
            "trading_plan": {"orders": []},
            "signals": [
                {
                    "owner_trader": "stable",
                    "symbol": "000725.SZ",
                    "current_position": 0.0,
                    "target_position": 0.1,
                }
            ],
        },
    )

    out = build_h3_apply_candidate_real_plan_cache_diff(plan_path=plan_path)

    assert out["status"] == "skipped_no_held_position_signal_in_plan_cache"
    assert out["blockers"] == ["no_held_position_signal_in_plan_cache"]
    assert out["formal_apply_allowed"] is False


def test_h3_single_signal_formal_apply_real_plan_cache_probe_explains_one_stable_delta(
    tmp_path: Path,
) -> None:
    plan_path = tmp_path / "reports" / "trader_plans" / "2026-04-27" / "trading_plan_final.json"
    _write_json(
        plan_path,
        {
            "trading_plan": {"orders": []},
            "positions": {"000725.SZ": {"qty": 100}},
            "signals": [
                {
                    "owner_trader": "stable",
                    "symbol": "000725.SZ",
                    "current_position": 0.10,
                    "target_position": 0.0,
                    "target_pct": 0.0,
                    "action_hint": "sell",
                    "signal_action": "sell",
                    "projection": {"next_action": "sell"},
                    "seat_action_mode": "held_exit",
                    "reward": 0.0,
                    "observation": {"x": 1},
                    "action_space": "incumbent",
                    "training_label": "exit",
                    "serving_default_inputs": {"schema": "unchanged"},
                },
                {
                    "owner_trader": "stable",
                    "symbol": "000001.SZ",
                    "current_position": 0.20,
                    "target_position": 0.10,
                    "target_pct": 0.10,
                    "action_hint": "reduce",
                    "signal_action": "reduce",
                    "projection": {"next_action": "reduce"},
                    "seat_action_mode": "held_reduce",
                },
            ],
        },
    )

    out = build_h3_single_signal_formal_apply_real_plan_cache_probe(plan_path=plan_path)

    assert out["status"] == "passed_h3_small_scope_formal_apply_fixture_contract"
    assert out["probe_scope"] == "h3_single_signal_formal_apply_real_plan_cache_probe"
    assert out["selected_signal_index"] == 0
    assert out["selected_current_held_action"] == "held_exit"
    assert out["selected_h3_candidate_action"] == "held_reduce"
    assert out["changed_signal_count"] == 1
    assert out["blockers"] == []
    assert out["forbidden_deltas"] == []
    assert out["unexplained_behavior_deltas"] == []
    changed_fields = {str(row.get("field") or "") for row in _mapping_rows(out.get("explained_behavior_deltas"))}
    assert {"seat_action_mode", "signal_action", "action_hint", "target_position", "target_pct", "projection"} <= changed_fields
    assert out["runtime_apply_enabled"] is False
    assert out["formal_apply_allowed"] is False
    assert out["profit_improvement_required"] is False
    assert "default_h3_formal_apply_enabled" in _string_values(out.get("must_not_read_as"))


def test_h3_single_signal_formal_apply_real_plan_cache_probe_scan_passes_three_valid_samples(
    tmp_path: Path,
) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    for day, symbol, current, target, action, mode in [
        ("2026-04-27", "000725.SZ", 0.10, 0.0, "sell", "held_exit"),
        ("2026-04-23", "000001.SZ", 0.20, 0.10, "reduce", "held_reduce"),
        ("2026-04-21", "000002.SZ", 0.10, 0.20, "buy", "held_add"),
    ]:
        _write_json(
            plan_root / day / "trading_plan_final.json",
            {
                "trading_plan": {"orders": []},
                "positions": {symbol: {"qty": 100}},
                "signals": [
                    {
                        "owner_trader": "stable",
                        "symbol": symbol,
                        "current_position": current,
                        "target_position": target,
                        "target_pct": target,
                        "action_hint": action,
                        "signal_action": action,
                        "projection": {"next_action": action},
                        "seat_action_mode": mode,
                        "reward": 0.0,
                        "observation": {"x": 1},
                        "action_space": "incumbent",
                        "training_label": mode,
                        "serving_default_inputs": {"schema": "unchanged"},
                    }
                ],
            },
        )
    _write_json(
        plan_root / "2026-04-20" / "trading_plan_default.json",
        {
            "trading_plan": {"orders": []},
            "signals": [{"owner_trader": "stable", "symbol": "000003.SZ", "current_position": 0.0}],
        },
    )

    out = build_h3_single_signal_formal_apply_real_plan_cache_probe_scan(
        plan_root=plan_root,
        max_valid_samples=5,
        min_valid_samples=3,
        max_files_scanned=10,
    )

    assert out["status"] == "passed_h3_real_plan_cache_formal_apply_probe_scan"
    assert out["valid_sample_count"] == 3
    assert out["changed_signal_count"] == 3
    assert out["forbidden_delta_count"] == 0
    assert out["unexplained_behavior_delta_count"] == 0
    assert out["multi_signal_change_count"] == 0
    assert out["selected_current_held_actions"] == ["held_exit", "held_reduce", "held_add"]
    assert out["selected_h3_candidate_actions"] == ["held_reduce", "held_exit", "held_keep"]
    assert out["blockers"] == []
    assert out["runtime_apply_enabled"] is False
    assert out["formal_apply_allowed"] is False
    assert out["profit_improvement_required"] is False
    assert "default_h3_formal_apply_enabled" in _string_values(out.get("must_not_read_as"))


def test_h3_apply_candidate_real_plan_cache_diff_scan_passes_three_valid_samples(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    for day, symbol, current, target in [
        ("2026-04-27", "000725.SZ", 0.10, 0.0),
        ("2026-04-23", "000001.SZ", 0.20, 0.10),
        ("2026-04-21", "000002.SZ", 0.10, 0.20),
    ]:
        _write_json(
            plan_root / day / "trading_plan_final.json",
            {
                "trading_plan": {"orders": []},
                "positions": {symbol: {"qty": 100}},
                "signals": [
                    {
                        "owner_trader": "stable",
                        "symbol": symbol,
                        "current_position": current,
                        "target_position": target,
                        "target_pct": target,
                        "action_hint": "",
                        "signal_action": "",
                        "projection": {"next_action": "hold"},
                        "seat_action_mode": "",
                    }
                ],
            },
        )
    _write_json(
        plan_root / "2026-04-20" / "trading_plan_default.json",
        {
            "trading_plan": {"orders": []},
            "signals": [{"owner_trader": "stable", "symbol": "000003.SZ", "current_position": 0.0}],
        },
    )

    out = build_h3_apply_candidate_real_plan_cache_diff_scan(
        plan_root=plan_root,
        max_valid_samples=5,
        min_valid_samples=3,
        max_files_scanned=10,
    )

    assert out["status"] == "passed_h3_real_plan_cache_diff_scan_scope_check"
    assert out["valid_sample_count"] == 3
    assert out["selected_h3_candidate_actions"] == ["held_exit", "held_reduce", "held_add"]
    assert out["protected_plan_delta_count"] == 0
    assert out["protected_signal_delta_count"] == 0
    assert out["blockers"] == []
    assert out["formal_apply_allowed"] is False
    assert out["profit_improvement_required"] is False
    assert out["long_compare_required"] is False


def test_h3_apply_candidate_real_plan_cache_diff_scan_passes_three_final_only_samples(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    for day, symbol, current, target in [
        ("2026-04-27", "000725.SZ", 0.10, 0.0),
        ("2026-04-23", "000001.SZ", 0.20, 0.10),
        ("2026-04-21", "000002.SZ", 0.10, 0.20),
    ]:
        _write_json(
            plan_root / day / "trading_plan_final.json",
            {
                "trading_plan": {"orders": []},
                "positions": {symbol: {"qty": 100}},
                "signals": [
                    {
                        "owner_trader": "stable",
                        "symbol": symbol,
                        "current_position": current,
                        "target_position": target,
                        "target_pct": target,
                        "action_hint": "",
                        "signal_action": "",
                        "projection": {"next_action": "hold"},
                        "seat_action_mode": "",
                    }
                ],
            },
        )
    _write_json(
        plan_root / "2026-04-20" / "trading_plan_default.json",
        {
            "trading_plan": {"orders": []},
            "signals": [{"owner_trader": "stable", "symbol": "000003.SZ", "current_position": 0.0}],
        },
    )

    out = build_h3_apply_candidate_real_plan_cache_diff_scan(
        plan_root=plan_root,
        max_valid_samples=5,
        min_valid_samples=3,
        max_files_scanned=10,
    )

    assert out["status"] == "passed_h3_real_plan_cache_diff_scan_scope_check"
    assert out["available_plan_file_count"] == 3
    assert out["valid_sample_count"] == 3
    selected_plan_paths = _string_values(out.get("selected_plan_paths"))
    assert selected_plan_paths and selected_plan_paths[0].endswith("/2026-04-27/trading_plan_final.json")
    assert out["selected_h3_candidate_actions"] == ["held_exit", "held_reduce", "held_add"]
    assert out["protected_plan_delta_count"] == 0
    assert out["protected_signal_delta_count"] == 0
    assert out["blockers"] == []
    assert out["formal_apply_allowed"] is False


def test_h3_apply_candidate_real_plan_cache_diff_scan_blocks_when_valid_samples_insufficient(
    tmp_path: Path,
) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_json(
        plan_root / "2026-04-27" / "trading_plan_final.json",
        {
            "trading_plan": {"orders": []},
            "positions": {"000725.SZ": {"qty": 100}},
            "signals": [
                {
                    "owner_trader": "stable",
                    "symbol": "000725.SZ",
                    "current_position": 0.10,
                    "target_position": 0.0,
                }
            ],
        },
    )
    _write_json(
        plan_root / "2026-04-26" / "trading_plan_default.json",
        {
            "trading_plan": {"orders": []},
            "signals": [{"owner_trader": "stable", "symbol": "000001.SZ", "current_position": 0.0}],
        },
    )

    out = build_h3_apply_candidate_real_plan_cache_diff_scan(
        plan_root=plan_root,
        max_valid_samples=5,
        min_valid_samples=3,
        max_files_scanned=10,
    )

    assert out["status"] == "blocked_h3_real_plan_cache_diff_scan"
    assert out["valid_sample_count"] == 1
    assert "insufficient_valid_plan_cache_samples" in _string_values(out.get("blockers"))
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
    plan_root = tmp_path / "reports" / "trader_plans"
    for day, symbol in [
        ("2026-04-27", "000725.SZ"),
        ("2026-04-23", "000001.SZ"),
        ("2026-04-21", "000002.SZ"),
    ]:
        _write_json(
            plan_root / day / "trading_plan_final.json",
            {
                "trading_plan": {"orders": []},
                "positions": {symbol: {"qty": 100}},
                "signals": [
                    {
                        "owner_trader": "stable",
                        "symbol": symbol,
                        "current_position": 0.10,
                        "target_position": 0.0,
                        "target_pct": 0.0,
                        "action_hint": "",
                        "signal_action": "",
                        "projection": {"next_action": "sell"},
                        "seat_action_mode": "",
                    }
                ],
            },
        )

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
    out_payload = _mapping_or_empty(out)
    assert set(_string_values(out_payload.get("forbidden_rl_feedback_surfaces"))) == {"reward", "observation", "training_label", "serving"}
    assert out["global_h3_enable_allowed"] is False
    assert out["formal_apply_allowed"] is False
    assert out["behavior_changed"] is False
    assert out["formal_holding_decision_override"] is False
    assert out["all_trader_enable_policy"] == "all_or_none"
    by_trader = _mapping_or_empty(out_payload.get("by_trader"))
    independent_feature_cols = _mapping_or_empty(out_payload.get("independent_feature_cols_by_trader"))
    h3_candidate_by_trader = _mapping_or_empty(out_payload.get("h3_candidate_by_trader"))
    readiness_blocks = _mapping_or_empty(out_payload.get("readiness_block_reason_by_trader"))
    dry_run = _mapping_or_empty(out_payload.get("apply_candidate_dry_run_fixture_diff"))
    assert set(by_trader) == {"stable", "trend", "opportunistic", "explorer"}
    assert out_payload.get("shared_feature_cols") == ["confidence_0_1", "return_5d"]
    assert independent_feature_cols.get("trend") == ["trend_extra"]
    assert h3_candidate_by_trader.get("stable") is False
    assert "h3_compare_not_ready" in _string_values(readiness_blocks.get("stable"))
    assert "no_held_actions_in_window" in _string_values(readiness_blocks.get("opportunistic"))
    assert "promotion_recommendation_blocked" in _string_values(out_payload.get("global_blockers"))
    assert dry_run.get("status") == "passed_h3_apply_candidate_dry_run_scope_check"


def test_h3_probe_scan_ignores_pre_epoch_formal_history(tmp_path: Path) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    _write_json(
        accounting_dir / "account_epoch.json",
        {
            "schema_version": 1,
            "epoch_id": "trading_reset_20260618_125401",
            "reset_at": "2026-06-18",
            "initial_capital": 200000.0,
        },
    )
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_json(
        plan_root / "2026-06-17" / "trading_plan_default.json",
        {
            "trading_plan": {"orders": []},
            "positions": {"000725.SZ": {"qty": 100}},
            "signals": [
                {
                    "owner_trader": "stable",
                    "symbol": "000725.SZ",
                    "current_position": 0.10,
                    "target_position": 0.0,
                    "target_pct": 0.0,
                    "action_hint": "sell",
                    "signal_action": "sell",
                    "projection": {"next_action": "sell"},
                    "seat_action_mode": "held_exit",
                    "reward": 0.0,
                    "observation": {"x": 1},
                    "action_space": "incumbent",
                    "training_label": "held_exit",
                    "serving_default_inputs": {"schema": "unchanged"},
                }
            ],
        },
    )
    _write_json(
        plan_root / "2026-06-18" / "trading_plan_final.json",
        {
            "trading_plan": {"orders": []},
            "positions": {"000001.SZ": {"qty": 100}},
            "signals": [
                {
                    "owner_trader": "stable",
                    "symbol": "000001.SZ",
                    "current_position": 0.20,
                    "target_position": 0.10,
                    "target_pct": 0.10,
                    "action_hint": "reduce",
                    "signal_action": "reduce",
                    "projection": {"next_action": "reduce"},
                    "seat_action_mode": "held_reduce",
                    "reward": 0.0,
                    "observation": {"x": 1},
                    "action_space": "incumbent",
                    "training_label": "held_reduce",
                    "serving_default_inputs": {"schema": "unchanged"},
                }
            ],
        },
    )

    out = build_h3_single_signal_formal_apply_real_plan_cache_probe_scan(
        plan_root=plan_root,
        runtime_root=tmp_path / "runtime_data",
        max_valid_samples=5,
        min_valid_samples=1,
        max_files_scanned=10,
    )

    assert out["status"] == "passed_h3_real_plan_cache_formal_apply_probe_scan"
    assert out["available_plan_file_count"] == 1
    assert out["valid_sample_count"] == 1
    assert out["changed_signal_count"] == 1
    assert out["forbidden_delta_count"] == 0
    assert out["unexplained_behavior_delta_count"] == 0
    assert out["multi_signal_change_count"] == 0
    selected_plan_paths = _string_values(out.get("selected_plan_paths"))
    assert selected_plan_paths and selected_plan_paths[0].endswith("/2026-06-18/trading_plan_final.json")
    assert out["selected_current_held_actions"] == ["held_reduce"]
    assert out["selected_h3_candidate_actions"] == ["held_exit"]
    assert out["formal_apply_allowed"] is False
    assert out["blockers"] == []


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
    by_trader = _mapping_or_empty(out.get("by_trader"))
    stable = _mapping_or_empty(by_trader.get("stable"))
    trend = _mapping_or_empty(by_trader.get("trend"))
    assert stable.get("sample_count") == 2
    assert trend.get("readiness_status") == "missing"
