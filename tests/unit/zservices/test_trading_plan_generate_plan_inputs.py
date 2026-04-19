"""
文件路径：tests/unit/zservices/test_trading_plan_generate_plan_inputs.py
文件名：test_trading_plan_generate_plan_inputs.py
文件职责：
- 回归保护：非 default trader 计划也必须能拿到统一的席位资金快照；
- 防止历史计划重导出时，订单层预算护栏因缺少 seat_state_snapshot 被静默关闭。
"""

from __future__ import annotations


def test_with_plan_input_seat_state_snapshot_injects_default_snapshot_for_non_default_trader() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as m,
    )

    out = m.with_plan_input_seat_state_snapshot(
        plan_inputs={"trend": {"portfolio_context": {"current_symbol_position": {"shares": 100}}}},
        as_of_date="2026-01-30",
        trader_type="trend",
        account_config={"seat_ledger": {"path": "runtime_data/accounting/seat_ledger_last.json"}},
        diagnostics={
            "team_seat_budget": {
                "budget_version": "team_seat_budget_v1",
                "seats": {
                    "trend": {
                        "status": "active",
                        "max_new_risk_this_cycle": 12000.0,
                        "deployable_cash": 11000.0,
                        "reserved_cash": 500.0,
                        "constraints_applied": [],
                        "performance_evidence": {"status": "ok"},
                    }
                },
                "evidence_source_summary": {
                    "seat_ledger": {"status": "ok"},
                    "account_exposure": {"status": "ok"},
                    "performance_evidence": {"status": "ok"},
                    "risk_hard_limits": {"status": "ok"},
                },
            },
            "team_account_exposure": {
                "exposure_version": "team_account_exposure_v1",
                "artifacts": {"last_path": "runtime_data/accounting/team_account_exposure_last.json"},
            },
        },
        load_json=lambda path: {
            "schema_version": 1,
            "seats": {
                "trend": {
                    "deployable_cash": 9000.0,
                    "reserved_cash": 500.0,
                    "positions": {
                        "300164.SZ": {
                            "owner_trader": "trend",
                            "shares_total": 100.0,
                            "avg_cost": 10.0,
                            "sellable_shares": 100.0,
                            "locked_shares_today": 0.0,
                        }
                    },
                }
            },
        },
    )

    assert isinstance(out, dict)
    default_payload = out.get("default") if isinstance(out.get("default"), dict) else {}
    portfolio_context = (
        default_payload.get("portfolio_context")
        if isinstance(default_payload.get("portfolio_context"), dict)
        else {}
    )
    snapshot = (
        portfolio_context.get("seat_state_snapshot")
        if isinstance(portfolio_context.get("seat_state_snapshot"), dict)
        else {}
    )
    seats = snapshot.get("seats") if isinstance(snapshot.get("seats"), dict) else {}
    trend = seats.get("trend") if isinstance(seats.get("trend"), dict) else {}

    assert snapshot.get("as_of_date") == "2026-01-30"
    assert float(trend.get("approved_buying_power") or 0.0) == 12000.0
    assert float(trend.get("deployable_cash") or 0.0) == 9000.0
    assert trend.get("status") == "active"


def test_with_plan_input_seat_state_snapshot_falls_back_to_seat_ledger_when_team_budget_missing() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as m,
    )

    out = m.with_plan_input_seat_state_snapshot(
        plan_inputs={"opportunistic": {"candidate_pool": {"symbols": ["000001.SZ"]}}},
        as_of_date="2026-01-30",
        trader_type="opportunistic",
        account_config={"seat_ledger": {"path": "runtime_data/accounting/seat_ledger_last.json"}},
        diagnostics={},
        load_json=lambda path: {
            "schema_version": 1,
            "seats": {
                "opportunistic": {
                    "owner_trader": "opportunistic",
                    "deployable_cash": 7800.0,
                    "reserved_cash": 200.0,
                    "positions": {
                        "000001.SZ": {
                            "owner_trader": "opportunistic",
                            "shares_total": 300.0,
                            "avg_cost": 12.0,
                            "sellable_shares": 300.0,
                            "locked_shares_today": 0.0,
                        }
                    },
                }
            },
        },
    )

    assert isinstance(out, dict)
    default_payload = out.get("default") if isinstance(out.get("default"), dict) else {}
    portfolio_context = default_payload.get("portfolio_context") if isinstance(default_payload.get("portfolio_context"), dict) else {}
    snapshot = portfolio_context.get("seat_state_snapshot") if isinstance(portfolio_context.get("seat_state_snapshot"), dict) else {}
    seats = snapshot.get("seats") if isinstance(snapshot.get("seats"), dict) else {}
    row = seats.get("opportunistic") if isinstance(seats.get("opportunistic"), dict) else {}

    assert snapshot.get("as_of_date") == "2026-01-30"
    assert (snapshot.get("source_versions") or {}).get("budget_version") == "seat_ledger_only_fallback_v1"
    assert float(row.get("deployable_cash") or 0.0) == 7800.0
    assert float(row.get("approved_buying_power") or 0.0) == 7800.0
    assert row.get("override_reason") == "seat_state_snapshot_fallback_from_ledger"


def test_with_plan_input_seat_state_snapshot_uses_budget_limit_when_named_seat_missing_in_ledger() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as m,
    )

    out = m.with_plan_input_seat_state_snapshot(
        plan_inputs={"stable": {"candidate_pool": {"symbols": ["000001.SZ"]}}},
        as_of_date="2026-04-10",
        trader_type="stable",
        account_config={"seat_ledger": {"path": "runtime_data/accounting/seat_ledger_last.json"}},
        diagnostics={
            "team_seat_budget": {
                "budget_version": "team_seat_budget_v1",
                "seats": {
                    "stable": {
                        "status": "active",
                        "max_new_risk_this_cycle": 0.0,
                        "deployable_cash": 0.0,
                        "deployable_cash_limit_value": 25000.0,
                        "reserved_cash": 0.0,
                        "constraints_applied": [],
                        "performance_evidence": {"status": "ok"},
                    }
                },
                "evidence_source_summary": {
                    "seat_ledger": {"status": "ok"},
                    "account_exposure": {"status": "ok"},
                    "performance_evidence": {"status": "ok"},
                    "risk_hard_limits": {"status": "ok"},
                },
            },
            "team_account_exposure": {
                "exposure_version": "team_account_exposure_v1",
                "artifacts": {"last_path": "runtime_data/accounting/team_account_exposure_last.json"},
            },
        },
        load_json=lambda path: {
            "schema_version": 1,
            "seats": {
                "legacy_unassigned": {
                    "deployable_cash": 90000.0,
                    "reserved_cash": 0.0,
                    "positions": {},
                }
            },
        },
    )

    default_payload = out.get("default") if isinstance(out.get("default"), dict) else {}
    portfolio_context = default_payload.get("portfolio_context") if isinstance(default_payload.get("portfolio_context"), dict) else {}
    snapshot = portfolio_context.get("seat_state_snapshot") if isinstance(portfolio_context.get("seat_state_snapshot"), dict) else {}
    seats = snapshot.get("seats") if isinstance(snapshot.get("seats"), dict) else {}
    stable = seats.get("stable") if isinstance(seats.get("stable"), dict) else {}

    assert float(stable.get("deployable_cash") or 0.0) == 25000.0
    assert float(stable.get("approved_buying_power") or 0.0) == 25000.0
    assert str(stable.get("override_reason") or "") == "seat_ledger_named_seat_missing_budget_limit_fallback"
    evidence = stable.get("evidence_source_summary") if isinstance(stable.get("evidence_source_summary"), dict) else {}
    assert str(evidence.get("deployable_cash_source") or "") == "team_seat_budget.deployable_cash_limit_value"
    constraints = [str(x) for x in list(stable.get("constraints_applied") or []) if str(x)]
    assert "seat_ledger_named_seat_missing_budget_limit_fallback" in constraints


def test_with_plan_input_seat_state_snapshot_does_not_treat_ratio_budget_as_cash_value() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as m,
    )

    out = m.with_plan_input_seat_state_snapshot(
        plan_inputs={"stable": {"candidate_pool": {"symbols": ["000001.SZ"]}}},
        as_of_date="2026-04-10",
        trader_type="stable",
        account_config={"seat_ledger": {"path": "runtime_data/accounting/seat_ledger_last.json"}},
        diagnostics={
            "team_seat_budget": {
                "budget_version": "team_seat_budget_v1",
                "seats": {
                    "stable": {
                        "status": "active",
                        "max_new_risk_this_cycle": 0.19125,
                        "deployable_cash": 0.0,
                        "deployable_cash_limit_value": 25000.0,
                        "reserved_cash": 0.0,
                        "constraints_applied": [],
                        "performance_evidence": {"status": "ok"},
                    }
                },
                "evidence_source_summary": {
                    "seat_ledger": {"status": "ok"},
                    "account_exposure": {"status": "ok"},
                    "performance_evidence": {"status": "ok"},
                    "risk_hard_limits": {"status": "ok"},
                },
            },
        },
        load_json=lambda path: {
            "schema_version": 1,
            "seats": {
                "legacy_unassigned": {
                    "deployable_cash": 90000.0,
                    "reserved_cash": 0.0,
                    "positions": {},
                }
            },
        },
    )

    default_payload = out.get("default") if isinstance(out.get("default"), dict) else {}
    portfolio_context = default_payload.get("portfolio_context") if isinstance(default_payload.get("portfolio_context"), dict) else {}
    snapshot = portfolio_context.get("seat_state_snapshot") if isinstance(portfolio_context.get("seat_state_snapshot"), dict) else {}
    seats = snapshot.get("seats") if isinstance(snapshot.get("seats"), dict) else {}
    stable = seats.get("stable") if isinstance(seats.get("stable"), dict) else {}

    assert float(stable.get("approved_buying_power") or 0.0) == 25000.0
