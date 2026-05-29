"""
文件路径：tests/unit/test_held_action_h3_independent_override_readiness_service.py
文件名：test_held_action_h3_independent_override_readiness_service.py
文件职责：保护 H3 independent_override 只读准入研究卡契约。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.held_action_h3_independent_override_readiness_service import (
    build_h3_apply_candidate_dry_run_fixture_diff,
    build_h3_apply_candidate_real_plan_cache_diff,
    build_h3_apply_candidate_real_plan_cache_diff_scan,
    build_h3_independent_override_readiness_summary,
    build_h3_single_signal_formal_apply_real_plan_cache_probe,
    build_h3_single_signal_formal_apply_real_plan_cache_probe_scan,
    build_h3_small_scope_formal_apply_fixture_contract,
    generate_held_action_h3_independent_override_readiness,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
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


def test_h3_behavior_delta_dry_run_fixture_diff_passes_without_protected_behavior_delta() -> None:
    baseline = {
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
    candidate = {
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
    assert {row["field"] for row in out["allowed_signal_deltas"]} == {
        "h3_candidate_held_action",
        "h3_held_behavior_delta_dry_run",
    }
    assert "h3_held_behavior_delta_dry_run" in out["allowed_signal_fields"]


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


def test_h3_small_scope_formal_apply_fixture_contract_explains_single_signal_delta() -> None:
    baseline = {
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
    candidate = {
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
    assert {row["field"] for row in out["explained_behavior_deltas"]} >= {
        "orders",
        "positions",
        "target_position",
        "action_hint",
    }
    assert "training_label" in out["forbidden_fields"]
    assert out["profit_improvement_required"] is False
    assert "h3_formal_apply_allowed" in out["must_not_read_as"]


def test_h3_small_scope_formal_apply_fixture_contract_blocks_unexplained_or_training_delta() -> None:
    baseline = {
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
    candidate = {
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
    assert "unexplained_behavior_deltas" in out["blockers"]
    assert "forbidden_reward_observation_action_space_training_or_serving_delta" in out["blockers"]
    assert out["formal_apply_allowed"] is False
    assert out["forbidden_deltas"][0]["field"] == "training_label"


def test_h3_apply_candidate_real_plan_cache_diff_annotates_existing_held_position(tmp_path: Path) -> None:
    plan_path = tmp_path / "reports" / "trader_plans" / "2026-04-27" / "trading_plan_default.json"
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
    assert out["allowed_signal_deltas"][0]["field"] == "h3_apply_candidate"
    assert out["formal_apply_allowed"] is False


def test_h3_apply_candidate_real_plan_cache_diff_skips_plan_without_held_position(tmp_path: Path) -> None:
    plan_path = tmp_path / "reports" / "trader_plans" / "2026-04-27" / "trading_plan_default.json"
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
    plan_path = tmp_path / "reports" / "trader_plans" / "2026-04-27" / "trading_plan_default.json"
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
    changed_fields = {str(row.get("field") or "") for row in out["explained_behavior_deltas"]}
    assert {"seat_action_mode", "signal_action", "action_hint", "target_position", "target_pct", "projection"} <= changed_fields
    assert out["runtime_apply_enabled"] is False
    assert out["formal_apply_allowed"] is False
    assert out["profit_improvement_required"] is False
    assert "default_h3_formal_apply_enabled" in out["must_not_read_as"]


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
            plan_root / day / "trading_plan_default.json",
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
    assert "default_h3_formal_apply_enabled" in out["must_not_read_as"]


def test_h3_apply_candidate_real_plan_cache_diff_scan_passes_three_valid_samples(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    for day, symbol, current, target in [
        ("2026-04-27", "000725.SZ", 0.10, 0.0),
        ("2026-04-23", "000001.SZ", 0.20, 0.10),
        ("2026-04-21", "000002.SZ", 0.10, 0.20),
    ]:
        _write_json(
            plan_root / day / "trading_plan_default.json",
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


def test_h3_apply_candidate_real_plan_cache_diff_scan_blocks_when_valid_samples_insufficient(
    tmp_path: Path,
) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_json(
        plan_root / "2026-04-27" / "trading_plan_default.json",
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
    assert "insufficient_valid_plan_cache_samples" in out["blockers"]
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
            plan_root / day / "trading_plan_default.json",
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
    dry_run = out["apply_candidate_dry_run_fixture_diff"]
    assert dry_run["status"] == "passed_h3_apply_candidate_dry_run_scope_check"
    assert dry_run["fixture_source"] == "generated_from_h3_readiness_h2_candidate"
    assert dry_run["fixture_trader"] == "stable"
    assert dry_run["formal_apply_allowed"] is False
    assert dry_run["blockers"] == []
    assert dry_run["protected_plan_deltas"] == []
    assert dry_run["protected_signal_deltas"] == []
    assert dry_run["profit_improvement_required"] is False
    scan = out["apply_candidate_real_plan_cache_diff_scan"]
    assert scan["status"] == "passed_h3_real_plan_cache_diff_scan_scope_check"
    assert scan["valid_sample_count"] == 3
    assert scan["protected_plan_delta_count"] == 0
    assert scan["protected_signal_delta_count"] == 0
    probe = out["single_signal_formal_apply_real_plan_cache_probe"]
    assert probe["status"] == "passed_h3_small_scope_formal_apply_fixture_contract"
    assert probe["probe_scope"] == "h3_single_signal_formal_apply_real_plan_cache_probe"
    assert probe["changed_signal_count"] == 1
    assert probe["runtime_apply_enabled"] is False
    assert probe["formal_apply_allowed"] is False
    assert probe["profit_improvement_required"] is False
    assert probe["forbidden_deltas"] == []
    assert "default_h3_formal_apply_enabled" in probe["must_not_read_as"]
    probe_scan = out["single_signal_formal_apply_real_plan_cache_probe_scan"]
    assert probe_scan["status"] == "passed_h3_real_plan_cache_formal_apply_probe_scan"
    assert probe_scan["valid_sample_count"] == 3
    assert probe_scan["changed_signal_count"] == 3
    assert probe_scan["forbidden_delta_count"] == 0
    assert probe_scan["unexplained_behavior_delta_count"] == 0
    assert probe_scan["multi_signal_change_count"] == 0
    assert probe_scan["formal_apply_allowed"] is False
    release_decision = out["manual_release_decision"]
    assert release_decision["status"] == "ready_for_controlled_manual_single_stable_signal_mode"
    assert release_decision["decision"] == "allow_manual_controlled_single_stable_signal_mode"
    assert release_decision["runtime_default"] == "off"
    assert release_decision["allowed_manual_mode"] == "single_stable_signal"
    assert release_decision["profit_improvement_required"] is False
    assert release_decision["blockers"] == []
    assert "default_h3_formal_apply_enabled" in release_decision["must_not_read_as"]
    summary = build_h3_independent_override_readiness_summary(out)
    summary_probe = summary["single_signal_formal_apply_real_plan_cache_probe"]
    assert summary_probe["status"] == "passed_h3_small_scope_formal_apply_fixture_contract"
    assert summary_probe["formal_apply_allowed"] is False
    summary_probe_scan = summary["single_signal_formal_apply_real_plan_cache_probe_scan"]
    assert summary_probe_scan["status"] == "passed_h3_real_plan_cache_formal_apply_probe_scan"
    assert summary_probe_scan["formal_apply_allowed"] is False
    summary_release_decision = summary["manual_release_decision"]
    assert summary_release_decision["decision"] == "allow_manual_controlled_single_stable_signal_mode"
    assert summary_release_decision["runtime_default"] == "off"
    checklist = summary["responsibility_handoff_admission_review"]["formal_apply_precheck_minimal_checklist"]
    assert checklist["required_items"][0]["current_status"] == "closed_by_real_plan_cache_diff_scan"
    assert checklist["required_items"][1]["current_status"] == "closed_by_project_owner_ack_scope_limited_not_formal_apply"
    assert checklist["required_items"][2]["current_status"] == "closed_as_no_change_scope_signed_out_not_formal_apply"
    assert checklist["required_items"][3]["current_status"] == (
        "closed_by_user_manual_backup_responsibility_not_formal_apply"
    )
    assert checklist["required_items"][4]["current_status"] == (
        "closed_no_behavior_delta_no_protected_field_delta_not_profit_gate"
    )
    assert checklist["closed_items"] == [
        "h3_isolation_compare_for_declared_behavior_delta_scope",
        "manual_capital_behavior_signout",
        "orders_positions_target_position_action_hint_scope_signed_out",
        "disable_or_manual_backup_restore_path_confirmed",
        "no_h3_attributable_clear_new_damage",
    ]
    assert "h3_isolation_compare_for_declared_behavior_delta_scope" not in checklist["open_items"]
    assert "manual_capital_behavior_signout" not in checklist["open_items"]
    assert "orders_positions_target_position_action_hint_scope_signed_out" not in checklist["open_items"]
    assert checklist["open_item_count"] == 0
    assert checklist["all_required_items_closed"] is True
    assert checklist["formal_apply_allowed_after_checklist"] is False
    admission = summary["responsibility_handoff_admission_review"]
    assert admission["formal_apply_allowed"] is False
    assert admission["manual_capital_behavior_signout_review"]["formal_apply_allowed_after_review"] is False
    assert admission["order_position_scope_signout_review"]["scope_signout_record"][
        "future_field_change_requires_new_contract"
    ] is True
    assert admission["backup_restore_signout_review"]["manual_backup_responsibility_record"][
        "codex_should_not_block_h3_on_backup_generation"
    ] is True
    assert admission["no_h3_attributable_clear_new_damage_review"]["profit_improvement_required_to_close"] is False
    assert admission["manual_capital_behavior_signout_review"]["manual_capital_behavior_signout_record"]["ack_scope"] == (
        "h3_future_held_keep_reduce_exit_add_responsibility_handoff_only"
    )
    saved = json.loads(
        (runtime / "tmp" / "held_action_h3_independent_override_readiness_last.json").read_text(encoding="utf-8")
    )
    assert saved["consumer_boundaries"]["forbidden"][0] == "formal holding decision"
    assert saved["rl_feedback_policy"] == "forbid_direct_feedback_except_auxiliary_context_experiment"
    assert saved["apply_candidate_dry_run_fixture_diff"]["status"] == (
        "passed_h3_apply_candidate_dry_run_scope_check"
    )
    assert saved["apply_candidate_real_plan_cache_diff_scan"]["status"] == (
        "passed_h3_real_plan_cache_diff_scan_scope_check"
    )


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
