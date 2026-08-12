"""
文件路径：tests/unit/zservices/trading/test_trading_plan_artifact_contracts.py
文件名：test_trading_plan_artifact_contracts.py
文件职责：补齐正式交易计划产物最小契约测试，优先保护 signals/orders/diagnostics/plan_inputs 的关键字段。
"""

from __future__ import annotations

from typing import Any

from zservices.trading.contracts.trading_plan_contracts import TradingPlanArtifact


def _artifact(
    *,
    signals: list[dict[str, Any]] | None = None,
    trading_plan: dict[str, Any] | None = None,
    diagnostics: dict[str, Any] | None = None,
    plan_inputs: dict[str, Any] | None = None,
) -> TradingPlanArtifact:
    return TradingPlanArtifact(
        plan_metadata={
            "as_of_date": "2026-07-03",
            "trader_type": "default",
            "generator_id": "test",
        },
        trading_plan=trading_plan if trading_plan is not None else {"status": "ok", "orders": []},
        signals=signals if signals is not None else [],
        diagnostics=diagnostics,
        plan_inputs=plan_inputs,
    )


def _valid_current_symbol_position() -> dict[str, Any]:
    return {
        "symbol": "000001.SZ",
        "owner_trader": "stable",
        "seat_id": "stable",
        "shares_total": 100.0,
        "sellable_shares": 80.0,
        "locked_shares_today": 20.0,
        "avg_cost": 10.0,
        "has_position": True,
    }


def test_batch01_active_buy_signal_contract_requires_budget_fields() -> None:
    artifact = _artifact(
        signals=[
            {
                "symbol": "000001.SZ",
                "target_position": 0.2,
                "owner_trader": "stable",
                "seat_id": "stable",
                "seat_action_mode": "active_buy",
                "seat_state_applied": True,
            }
        ]
    )

    issues = artifact.validate_minimal()

    assert "signals_missing:approved_buying_power:0" in issues
    assert "signals_missing:cash_reserve_ratio_hint:0" in issues


def test_batch02_held_signal_contract_rejects_position_breakdown_over_total() -> None:
    position = _valid_current_symbol_position()
    position["sellable_shares"] = 90.0
    position["locked_shares_today"] = 20.0
    artifact = _artifact(
        signals=[
            {
                "symbol": "000001.SZ",
                "target_position": 0.1,
                "owner_trader": "stable",
                "seat_id": "stable",
                "seat_action_mode": "held_reduce",
                "seat_state_applied": True,
                "reasoning": "reduce held risk",
                "local_intended_target_position_before_position_sizing": 0.1,
                "training_run_id": "run-1",
                "current_symbol_position": position,
            }
        ]
    )

    issues = artifact.validate_minimal()

    assert "signals_current_symbol_position_invalid:share_breakdown_exceeds_total:0" in issues


def test_batch02a_held_add_signal_contract_requires_position_and_budget_facts() -> None:
    artifact = _artifact(
        signals=[
            {
                "symbol": "000001.SZ",
                "target_position": 0.2,
                "owner_trader": "stable",
                "seat_id": "stable",
                "seat_action_mode": "held_add",
                "seat_state_applied": True,
                "approved_buying_power": 50000.0,
                "cash_reserve_ratio_hint": 0.2,
                "current_symbol_position": _valid_current_symbol_position(),
                "reasoning": "add to an existing position within the seat budget",
                "local_intended_target_position_before_position_sizing": 0.2,
                "training_run_id": "run-held-add-1",
            }
        ]
    )

    assert artifact.validate_minimal() == []


def test_batch03_rl_mainline_signal_contract_requires_manifest_and_budget_reason() -> None:
    artifact = _artifact(
        signals=[
            {
                "symbol": "000001.SZ",
                "target_position": 0.2,
                "decision_source": "trader_rl_incumbent_serving",
                "seat_budget_ok": False,
                "current_position": 0.0,
                "delta_target_position": 0.2,
                "local_urgency_before_rebalance_scheduler": 0.8,
                "policy_entry_score_source": "rl",
                "local_urgency_source": "rl",
                "rl_signature_summary": {},
            }
        ]
    )

    issues = artifact.validate_minimal()

    assert "signals_missing:budget_block_reason:0" in issues
    assert "signals_missing:rl_manifest_path:0" in issues
    assert "signals_missing:rl_artifact_id:0" in issues


def test_batch04_order_contract_requires_global_override_reason() -> None:
    artifact = _artifact(
        trading_plan={
            "status": "ok",
            "orders": [
                {
                    "symbol": "000001.SZ",
                    "action": "sell",
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "policy_scope": "global",
                }
            ],
        }
    )

    issues = artifact.validate_minimal()

    assert "orders_missing:override_reason:0" in issues


def test_batch05_team_seat_budget_contract_requires_stable_row_fields() -> None:
    artifact = _artifact(
        diagnostics={
            "team_seat_budget": {
                "budget_version": "team_seat_budget_v1",
                "mode": "formal",
                "apply_mode_effective": "enforce",
                "inputs": {},
                "global_budget": {},
                "seats": {"stable": {"status": "active", "constraints_applied": []}},
            }
        }
    )

    issues = artifact.validate_minimal()

    assert "team_seat_budget_row_missing:stable:nav_target_ratio" in issues
    assert "team_seat_budget_row_missing:stable:max_gross_exposure" in issues
    assert "team_seat_budget_row_missing:stable:max_new_risk_this_cycle" in issues


def test_batch06_team_account_exposure_contract_requires_same_symbol_summary() -> None:
    artifact = _artifact(
        diagnostics={
            "team_account_exposure": {
                "exposure_version": "team_account_exposure_v1",
                "inputs": {},
                "same_symbol": {},
                "industry_exposure": {},
                "theme_exposure": {},
                "summary": {},
            }
        }
    )

    issues = artifact.validate_minimal()

    assert "team_account_exposure_same_symbol_missing:multi_seat_symbol_count" in issues
    assert "team_account_exposure_same_symbol_missing:shared_signal_symbol_count" in issues
    assert "team_account_exposure_same_symbol_missing:by_symbol" in issues


def test_batch07_rebalance_scheduler_contract_accepts_legacy_desired_delta_alias() -> None:
    artifact = _artifact(
        diagnostics={
            "rebalance_scheduler": {
                "apply_mode_requested": "enforce",
                "apply_mode_effective": "enforce",
                "status": "success",
                "reason": "ok",
                "per_symbol": {
                    "000001.SZ": {
                        "current_position": 0.1,
                        "final_target_position": 0.2,
                        "target_position_source": "signal",
                        "local_urgency_before_rebalance_scheduler": 0.5,
                        "local_urgency_source": "rl",
                        "desired_delta": 0.1,
                        "scheduled_delta_today": 0.05,
                        "scheduled_target_today": 0.15,
                        "blocked_reasons": [],
                        "notes": [],
                    }
                },
            }
        }
    )

    issues = artifact.validate_minimal()

    assert not any(issue.startswith("rebalance_scheduler_row_missing:000001.SZ") for issue in issues)


def test_batch08_learned_fields_team_summary_contract_requires_by_trader_counts() -> None:
    artifact = _artifact(
        diagnostics={
            "learned_fields_team_summary": {
                "facts_only": True,
                "traders_total": 1,
                "traders_with_hook": 1,
                "traders_with_learning_fields_emitted": 1,
                "by_trader": {"stable": {"hook_present": True}},
            }
        }
    )

    issues = artifact.validate_minimal()

    assert "learned_fields_team_summary_row_missing:stable:learning_fields_emitted_symbol_count" in issues
    assert "learned_fields_team_summary_row_missing:stable:local_urgency_before_rebalance_scheduler_count" in issues
    assert "learned_fields_team_summary_row_missing:stable:d1_observation_context_ready_count" in issues


def test_batch09_phase25_verify_summary_contract_requires_business_readout_fields() -> None:
    artifact = _artifact(
        diagnostics={
            "phase25_verify_summary": {
                "facts_only": True,
                "training_sufficiency_summary": {},
                "shadow_verify_summary": {},
                "offline_eval_verify_summary": {},
                "promotion_verify_summary": {},
                "business_readout": {"headline": "ok"},
            }
        }
    )

    issues = artifact.validate_minimal()

    assert "phase25_verify_summary_business_readout_missing:claim_boundary" in issues
    assert "phase25_verify_summary_business_readout_missing:next_focus" in issues


def test_batch10_plan_inputs_seat_state_snapshot_contract_requires_sources_and_artifacts() -> None:
    artifact = _artifact(
        plan_inputs={
            "default": {
                "portfolio_context": {
                    "seat_state_snapshot": {
                        "as_of_date": "2026-07-03",
                        "source_versions": {},
                        "artifacts": {},
                        "seats": {"stable": {"owner_trader": "stable", "constraints_applied": []}},
                    }
                }
            }
        }
    )

    issues = artifact.validate_minimal()

    assert "plan_inputs_seat_state_snapshot_source_versions_missing:account_snapshot_version" in issues
    assert "plan_inputs_seat_state_snapshot_artifacts_missing:team_seat_budget_last_path" in issues
    assert "plan_inputs_seat_state_snapshot_row_missing:stable:approved_buying_power" in issues
