"""
文件路径：tests/unit/zservices/test_phaseA_seat_contracts.py
文件名：test_phaseA_seat_contracts.py
文件职责：集中保护 Phase A 席位制最小契约，避免 owner/seat/policy_scope 相关字段被后续改动悄悄退回旧口径。
"""

from __future__ import annotations

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from zservices.trading.contracts import TradingPlanArtifact


def test_phaseA_seat_contracts_accept_complete_owner_and_policy_fields() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {
                "orders": [
                    {
                        "symbol": "AAA",
                        "action": "sell",
                        "value": 5000.0,
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "policy_scope": "global",
                        "override_reason": "risk_cap_reduce",
                    }
                ],
                "status": "ok",
            },
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.10,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "supporting_traders": ["trend"],
                }
            ],
            "diagnostics": {
                "seat_ownership_summary": {
                    "owned_symbols": ["AAA"],
                    "shared_symbols": [],
                    "legacy_unassigned_symbols": [],
                    "owner_assignment_method": "team_contribution_max",
                }
            },
        }
    )

    assert artifact.validate_minimal() == []


def test_phaseA_seat_contracts_reject_missing_seat_owner_policy_fields() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {
                "orders": [
                    {
                        "symbol": "AAA",
                        "action": "sell",
                        "value": 5000.0,
                        "owner_trader": "stable",
                        "policy_scope": "global",
                    }
                ],
                "status": "ok",
            },
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.10,
                    "owner_trader": "stable",
                    "supporting_traders": "trend",
                }
            ],
            "diagnostics": {
                "seat_ownership_summary": {
                    "owned_symbols": ["AAA"],
                    "shared_symbols": [],
                }
            },
        }
    )

    issues = artifact.validate_minimal()
    assert "signals_missing:seat_id:0" in issues
    assert "signals_invalid:supporting_traders:0" in issues
    assert "orders_missing:seat_id:0" in issues
    assert "orders_missing:override_reason:0" in issues
    assert "seat_ownership_summary_missing:legacy_unassigned_symbols" in issues
    assert "seat_ownership_summary_missing:owner_assignment_method" in issues


def test_phaseC_signal_contract_accepts_formal_seat_action_modes() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.10,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "active_buy",
                    "approved_buying_power": 100000.0,
                    "cash_reserve_ratio_hint": 0.10,
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.00,
                    "owner_trader": "explorer",
                    "seat_id": "explorer",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "current_symbol_position": {
                        "symbol": "BBB",
                        "owner_trader": "explorer",
                        "seat_id": "explorer",
                        "shares_total": 600.0,
                        "sellable_shares": 600.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 10.2,
                        "has_position": True,
                    },
                    "reasoning": "held_keep_minimal",
                    "local_intended_target_position_before_position_sizing": 0.08,
                    "training_run_id": "rl_explorer_shadow_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_explorer_shadow_001/manifest.json",
                },
            ],
        }
    )

    assert artifact.validate_minimal() == []


def test_phaseC_signal_contract_rejects_missing_or_invalid_seat_action_mode() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.10,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.00,
                    "owner_trader": "explorer",
                    "seat_id": "explorer",
                    "seat_state_applied": True,
                    "seat_action_mode": "unsupported_mode",
                },
            ],
        }
    )

    issues = artifact.validate_minimal()
    assert "signals_missing:seat_action_mode:0" in issues
    assert "signals_invalid:seat_action_mode:1:unsupported_mode" in issues


def test_phaseC_signal_contract_rejects_missing_formal_seat_mode_payload_fields() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.10,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "active_buy",
                    "approved_buying_power": 100000.0,
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.05,
                    "owner_trader": "trend",
                    "seat_id": "trend",
                    "seat_state_applied": True,
                    "seat_action_mode": "limited_buy",
                    "cash_reserve_ratio_hint": 0.20,
                },
                {
                    "symbol": "CCC",
                    "target_position": 0.00,
                    "owner_trader": "opportunistic",
                    "seat_id": "opportunistic",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "reasoning": "held_keep_minimal",
                },
                {
                    "symbol": "DDD",
                    "target_position": 0.00,
                    "owner_trader": "explorer",
                    "seat_id": "explorer",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_reduce",
                    "current_symbol_position": "not-a-dict",
                },
                {
                    "symbol": "EEE",
                    "target_position": 0.00,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_exit",
                    "current_symbol_position": {
                        "symbol": "EEE",
                        "owner_trader": "stable",
                    },
                },
                {
                    "symbol": "FFF",
                    "target_position": 0.00,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "current_symbol_position": {
                        "symbol": "FFF",
                        "owner_trader": "trend",
                        "seat_id": "explorer",
                        "shares_total": 500.0,
                        "sellable_shares": 500.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 9.8,
                        "has_position": True,
                    },
                    "reasoning": "held_keep_minimal",
                    "local_intended_target_position_before_position_sizing": 0.05,
                    "training_run_id": "rl_stable_shadow_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_shadow_001/manifest.json",
                },
                {
                    "symbol": "GGG",
                    "target_position": 0.00,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_reduce",
                    "current_symbol_position": {
                        "symbol": "GGG",
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "shares_total": 100.0,
                        "sellable_shares": 80.0,
                        "locked_shares_today": 40.0,
                        "avg_cost": 11.3,
                        "has_position": True,
                    },
                    "reasoning": "held_reduce_minimal",
                    "local_intended_target_position_before_position_sizing": 0.03,
                    "training_run_id": "rl_stable_shadow_002",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_shadow_002/manifest.json",
                },
                {
                    "symbol": "HHH",
                    "target_position": 0.00,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_exit",
                    "current_symbol_position": {
                        "symbol": "HHH",
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "shares_total": 0.0,
                        "sellable_shares": 0.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 0.0,
                        "has_position": True,
                    },
                    "reasoning": "held_exit_minimal",
                    "local_intended_target_position_before_position_sizing": 0.0,
                    "training_run_id": "rl_stable_shadow_003",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_shadow_003/manifest.json",
                },
                {
                    "symbol": "III",
                    "target_position": 0.00,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "current_symbol_position": {
                        "symbol": "III",
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "shares_total": 200.0,
                        "sellable_shares": 200.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 7.5,
                        "has_position": False,
                    },
                    "reasoning": "held_keep_minimal",
                    "local_intended_target_position_before_position_sizing": 0.04,
                    "training_run_id": "rl_stable_shadow_004",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_shadow_004/manifest.json",
                },
                {
                    "symbol": "JJJ",
                    "target_position": 0.00,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "current_symbol_position": {
                        "symbol": "JJJ",
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "shares_total": "oops",
                        "sellable_shares": 10.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 8.8,
                        "has_position": True,
                    },
                    "reasoning": "held_keep_minimal",
                    "local_intended_target_position_before_position_sizing": 0.02,
                    "training_run_id": "rl_stable_shadow_005",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_shadow_005/manifest.json",
                },
            ],
        }
    )

    issues = artifact.validate_minimal()
    assert "signals_missing:cash_reserve_ratio_hint:0" in issues
    assert "signals_missing:approved_buying_power:1" in issues
    assert "signals_missing:current_symbol_position:2" in issues
    assert "signals_missing:local_intended_target_position_before_position_sizing:2" in issues
    assert "signals_invalid:current_symbol_position:3" in issues
    assert "signals_missing:reasoning:3" in issues
    assert "signals_missing:local_intended_target_position_before_position_sizing:3" in issues
    assert "signals_missing:reasoning:4" in issues
    assert "signals_missing:local_intended_target_position_before_position_sizing:4" in issues
    assert "signals_current_symbol_position_missing:seat_id:4" in issues
    assert "signals_current_symbol_position_missing:shares_total:4" in issues
    assert "signals_current_symbol_position_missing:sellable_shares:4" in issues
    assert "signals_current_symbol_position_missing:locked_shares_today:4" in issues
    assert "signals_current_symbol_position_missing:avg_cost:4" in issues
    assert "signals_current_symbol_position_missing:has_position:4" in issues
    assert "signals_current_symbol_position_owner_mismatch:5" in issues
    assert "signals_current_symbol_position_seat_mismatch:5" in issues
    assert "signals_current_symbol_position_invalid:share_breakdown_exceeds_total:6" in issues
    assert "signals_current_symbol_position_invalid:has_position_without_shares:7" in issues
    assert "signals_current_symbol_position_invalid:no_position_with_shares:8" in issues
    assert "signals_current_symbol_position_invalid:shares_total:9" in issues


def test_phaseC_signal_contract_rejects_invalid_current_symbol_position_numeric_fields() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.00,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "current_symbol_position": {
                        "symbol": "AAA",
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "shares_total": -1.0,
                        "sellable_shares": 0.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 8.8,
                        "has_position": True,
                    },
                    "reasoning": "held_keep_minimal",
                    "local_intended_target_position_before_position_sizing": 0.02,
                    "training_run_id": "rl_stable_shadow_006",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_shadow_006/manifest.json",
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.00,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "current_symbol_position": {
                        "symbol": "BBB",
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "shares_total": 10.0,
                        "sellable_shares": 10.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": -3.0,
                        "has_position": True,
                    },
                    "reasoning": "held_keep_minimal",
                    "local_intended_target_position_before_position_sizing": 0.02,
                    "training_run_id": "rl_stable_shadow_007",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_shadow_007/manifest.json",
                },
                {
                    "symbol": "CCC",
                    "target_position": 0.00,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "current_symbol_position": {
                        "symbol": "CCC",
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "shares_total": 10.0,
                        "sellable_shares": 10.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 3.0,
                        "has_position": "yes",
                    },
                    "reasoning": "held_keep_minimal",
                    "local_intended_target_position_before_position_sizing": 0.02,
                    "training_run_id": "rl_stable_shadow_008",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_shadow_008/manifest.json",
                },
            ],
        }
    )

    issues = artifact.validate_minimal()
    assert "signals_current_symbol_position_invalid:shares_total:0" in issues
    assert "signals_current_symbol_position_invalid:avg_cost:1" in issues
    assert "signals_current_symbol_position_invalid:has_position:2" in issues


def test_phaseA_rl_signal_contract_accepts_complete_incumbent_fields() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-04-08",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "AAA.SZ",
                    "target_position": 0.10,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "signal_action": "buy",
                    "seat_state_applied": True,
                    "seat_action_mode": "active_buy",
                    "approved_buying_power": 80000.0,
                    "cash_reserve_ratio_hint": 0.10,
                    "policy_entry_score_source": "trader_rl_serving_composite_v1",
                    "strength_explanation_owner": "effective_scores_rank_based_strength_supplier",
                    "strength_explanation_owner_status": "replacement_strength_supplier_fields_retained",
                    "strength_explanation_source": "rank_based_effective_score_v1",
                    "effective_scores_strength_consumer_source": "effective_scores_rank_based_strength_fields_only",
                    "effective_scores_strength_consumer_status": "rank_based_strength_fields_applied",
                    "seat_budget_ok": True,
                    "current_position": 0.02,
                    "delta_target_position": 0.08,
                    "local_urgency_before_rebalance_scheduler": 0.86,
                    "local_urgency_source": "learning_intent_successor_v1",
                    "decision_source": "trader_rl_incumbent_serving",
                    "training_run_id": "rl_stable_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
                    "rl_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
                    "rl_artifact_id": "artifact-stable-001",
                    "rl_signature_summary": {
                        "feature_set_id": "d1_feature_v9",
                        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                    },
                }
            ],
        }
    )

    assert artifact.validate_minimal() == []


def test_phaseA_rl_signal_contract_accepts_learning_intent_successor_replacement_fields() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-04-08",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "AAA.SZ",
                    "target_position": 0.10,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "signal_action": "buy",
                    "seat_state_applied": True,
                    "seat_action_mode": "active_buy",
                    "approved_buying_power": 80000.0,
                    "cash_reserve_ratio_hint": 0.10,
                    "policy_entry_score_source": "trader_rl_serving_composite_v1",
                    "strength_explanation_owner": "effective_scores_rank_based_strength_supplier",
                    "strength_explanation_owner_status": "replacement_strength_supplier_fields_retained",
                    "strength_explanation_source": "rank_based_effective_score_v1",
                    "effective_scores_strength_consumer_source": "effective_scores_rank_based_strength_fields_only",
                    "effective_scores_strength_consumer_status": "rank_based_strength_fields_applied",
                    "seat_budget_ok": True,
                    "current_position": 0.02,
                    "delta_target_position": 0.08,
                    "local_intended_target_position_before_position_sizing": 0.12,
                    "local_urgency_before_rebalance_scheduler": 0.86,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                    "learning_intent_behavior_source": "learning_intent_successor_v1",
                    "decision_source": "trader_rl_incumbent_serving",
                    "training_run_id": "rl_stable_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
                    "rl_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
                    "rl_artifact_id": "artifact-stable-001",
                    "rl_signature_summary": {
                        "feature_set_id": "d1_feature_v9",
                        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                    },
                }
            ],
        }
    )

    assert artifact.validate_minimal() == []


def test_phaseA_rl_signal_contract_rejects_missing_minimal_incumbent_fields() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-04-08",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "AAA.SZ",
                    "target_position": 0.10,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "signal_action": "buy",
                    "seat_state_applied": True,
                    "seat_action_mode": "active_buy",
                    "approved_buying_power": 80000.0,
                    "cash_reserve_ratio_hint": 0.10,
                    "decision_source": "trader_rl_incumbent_serving",
                    "seat_budget_ok": False,
                    "delta_target_position": 0.08,
                    "rl_artifact_id": "artifact-stable-001",
                    "rl_signature_summary": "not-a-dict",
                }
            ],
        }
    )

    issues = artifact.validate_minimal()
    assert "signals_missing:policy_entry_score_source:0" in issues
    assert "signals_missing:current_position:0" in issues
    assert "signals_missing:local_urgency_before_rebalance_scheduler:0" in issues
    assert "signals_missing:local_urgency_source:0" in issues
    assert "signals_missing:rl_manifest_path:0" in issues
    assert "signals_invalid:rl_signature_summary:0" in issues
    assert "signals_missing:budget_block_reason:0" in issues


def test_phaseC_signal_contract_rejects_current_symbol_position_symbol_mismatch() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.00,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "current_symbol_position": {
                        "symbol": "BBB",
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "shares_total": 100.0,
                        "sellable_shares": 100.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 9.9,
                        "has_position": True,
                    },
                    "reasoning": "held_keep_minimal",
                    "local_intended_target_position_before_position_sizing": 0.05,
                    "training_run_id": "rl_stable_shadow_009",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_shadow_009/manifest.json",
                }
            ],
        }
    )

    issues = artifact.validate_minimal()
    assert "signals_current_symbol_position_symbol_mismatch:0" in issues


def test_phaseB_to_c1_plan_input_contract_accepts_minimal_seat_state_snapshot() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [],
            "plan_inputs": {
                "default": {
                    "portfolio_context": {
                        "seat_state_snapshot": {
                            "as_of_date": "2026-03-02",
                            "source_versions": {
                                "account_snapshot_version": "account_snapshot_v2",
                                "exposure_version": "team_account_exposure_v1",
                                "budget_version": "team_seat_budget_v1",
                            },
                            "artifacts": {
                                "account_snapshot_last_path": "runtime_data/accounting/account_snapshot_last.json",
                                "team_account_exposure_last_path": "runtime_data/team_account_exposure_last.json",
                                "team_seat_budget_last_path": "runtime_data/team_seat_budget_last.json",
                            },
                            "seats": {
                                "stable": {
                                    "owner_trader": "stable",
                                    "status": "active",
                                    "deployable_cash": 100000.0,
                                    "reserved_cash": 20000.0,
                                    "committed_capital": 30000.0,
                                    "approved_buying_power": 50000.0,
                                    "constraints_applied": ["same_symbol_crowding"],
                                    "override_reason": "",
                                    "performance_evidence_status": "ok",
                                    "evidence_source_summary": {
                                        "account_snapshot_status": "ok",
                                        "account_exposure_status": "ok",
                                        "performance_evidence_status": "ok",
                                    },
                                    "positions_summary": {
                                        "symbol_count": 2,
                                        "sellable_symbol_count": 1,
                                        "locked_symbol_count": 1,
                                    },
                                }
                            },
                        }
                    }
                }
            },
        }
    )

    assert artifact.validate_minimal() == []


def test_phaseB_to_c1_plan_input_contract_rejects_incomplete_seat_state_snapshot() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [],
            "plan_inputs": {
                "default": {
                    "portfolio_context": {
                        "seat_state_snapshot": {
                            "as_of_date": "2026-03-02",
                            "source_versions": {"account_snapshot_version": "account_snapshot_v2"},
                            "artifacts": {"account_snapshot_last_path": "runtime_data/accounting/account_snapshot_last.json"},
                            "seats": {
                                "stable": {
                                    "owner_trader": "stable",
                                    "status": "active",
                                    "deployable_cash": 100000.0,
                                    "reserved_cash": 20000.0,
                                    "constraints_applied": "same_symbol_crowding",
                                    "performance_evidence_status": "ok",
                                    "evidence_source_summary": [],
                                    "positions_summary": {"symbol_count": 2},
                                }
                            },
                        }
                    }
                }
            },
        }
    )

    issues = artifact.validate_minimal()
    assert "plan_inputs_seat_state_snapshot_source_versions_missing:exposure_version" in issues
    assert "plan_inputs_seat_state_snapshot_source_versions_missing:budget_version" in issues
    assert "plan_inputs_seat_state_snapshot_artifacts_missing:team_account_exposure_last_path" in issues
    assert "plan_inputs_seat_state_snapshot_artifacts_missing:team_seat_budget_last_path" in issues
    assert "plan_inputs_seat_state_snapshot_row_missing:stable:committed_capital" in issues
    assert "plan_inputs_seat_state_snapshot_row_missing:stable:approved_buying_power" in issues
    assert "plan_inputs_seat_state_snapshot_row_missing:stable:override_reason" in issues
    assert "plan_inputs_seat_state_snapshot_row_invalid:stable:constraints_applied" in issues
    assert "plan_inputs_seat_state_snapshot_row_invalid:stable:evidence_source_summary" in issues
    assert "plan_inputs_seat_state_snapshot_positions_summary_missing:stable:sellable_symbol_count" in issues
    assert "plan_inputs_seat_state_snapshot_positions_summary_missing:stable:locked_symbol_count" in issues


def test_phaseB_to_c1_plan_input_contract_accepts_seat_feature_snapshot() -> None:
    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {"as_of_date": "2026-03-02", "trader_type": "default", "generator_id": "unit-test"},
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [],
            "plan_inputs": {
                "default": {
                    "portfolio_context": {
                        "seat_state_snapshot": {
                            "as_of_date": "2026-03-02",
                            "source_versions": {"account_snapshot_version": "account_snapshot_v2", "exposure_version": "team_account_exposure_v1", "budget_version": "team_seat_budget_v1"},
                            "artifacts": {
                                "account_snapshot_last_path": "runtime_data/accounting/account_snapshot_last.json",
                                "team_account_exposure_last_path": "runtime_data/team_account_exposure_last.json",
                                "team_seat_budget_last_path": "runtime_data/team_seat_budget_last.json",
                            },
                            "seats": {
                                "stable": {
                                    "owner_trader": "stable",
                                    "status": "active",
                                    "deployable_cash": 50000.0,
                                    "reserved_cash": 10000.0,
                                    "committed_capital": 40000.0,
                                    "approved_buying_power": 30000.0,
                                    "constraints_applied": [],
                                    "override_reason": "",
                                    "performance_evidence_status": "ok",
                                    "evidence_source_summary": {
                                        "account_snapshot_status": "ok",
                                        "account_exposure_status": "ok",
                                        "performance_evidence_status": "ok",
                                        "risk_hard_limits_status": "unknown",
                                    },
                                    "positions_summary": {"symbol_count": 2, "sellable_symbol_count": 1, "locked_symbol_count": 1},
                                    "feature_snapshot": {
                                        "status": "active",
                                        "total_capital_estimate": 100000.0,
                                        "deployable_cash_ratio": 0.5,
                                        "reserved_cash_ratio": 0.1,
                                        "committed_capital_ratio": 0.4,
                                        "approved_buying_power_ratio": 0.3,
                                        "symbol_count": 2,
                                        "sellable_symbol_count": 1,
                                        "locked_symbol_count": 1,
                                    },
                                }
                            },
                        }
                    }
                }
            },
        }
    )
    assert artifact.validate_minimal() == []


