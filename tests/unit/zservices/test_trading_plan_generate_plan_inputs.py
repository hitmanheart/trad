"""
文件路径：tests/unit/zservices/test_trading_plan_generate_plan_inputs.py
文件名：test_trading_plan_generate_plan_inputs.py
文件职责：
- 回归保护：非 default trader 计划也必须能拿到统一的席位资金快照；
- 防止历史计划重导出时，订单层预算护栏因缺少 seat_state_snapshot 被静默关闭。
"""

from __future__ import annotations

from typing import Any, cast

from zservices.trading.trading_plan_generation_service import (
    with_plan_input_seat_state_snapshot,
)


def _dict_or_empty(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def test_with_plan_input_seat_state_snapshot_injects_default_snapshot_for_non_default_trader() -> None:
    out = with_plan_input_seat_state_snapshot(
        plan_inputs={"trend": {"portfolio_context": {"current_symbol_position": {"shares": 100}}}},
        as_of_date="2026-01-30",
        trader_type="trend",
        account_config={
            "account_snapshot": {"path": "runtime_data/accounting/account_snapshot_last.json", "schema_version": "account_snapshot_v2"},
            "seats": {"trend": {"deployable_cash": 9000.0, "reserved_cash": 500.0, "positions": {"300164.SZ": {"owner_trader": "trend", "shares_total": 100.0, "avg_cost": 10.0, "sellable_shares": 100.0, "locked_shares_today": 0.0}}}},
        },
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
                    "account_snapshot": {"status": "ok"},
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
    out_payload = _dict_or_empty(out)
    default_payload = _dict_or_empty(out_payload.get("default"))
    portfolio_context = _dict_or_empty(default_payload.get("portfolio_context"))
    snapshot = _dict_or_empty(portfolio_context.get("seat_state_snapshot"))
    seats = _dict_or_empty(snapshot.get("seats"))
    trend = _dict_or_empty(seats.get("trend"))

    assert snapshot.get("as_of_date") == "2026-01-30"
    assert float(trend.get("approved_buying_power") or 0.0) == 12000.0
    assert float(trend.get("deployable_cash") or 0.0) == 9000.0
    assert trend.get("status") == "active"


def test_with_plan_input_seat_state_snapshot_does_not_build_without_team_budget() -> None:
    out = with_plan_input_seat_state_snapshot(
        plan_inputs={"opportunistic": {"candidate_pool": {"symbols": ["000001.SZ"]}}},
        as_of_date="2026-01-30",
        trader_type="opportunistic",
        account_config={
            "account_snapshot": {"path": "runtime_data/accounting/account_snapshot_last.json"},
            "seats": {
                "opportunistic": {
                    "cash": 7800.0,
                    "positions": {
                        "000001.SZ": {
                            "owner_trader": "opportunistic",
                            "shares_total": 300.0,
                        }
                    },
                }
            },
        },
        diagnostics={},
        load_json=lambda _path: {},
    )

    assert isinstance(out, dict)
    assert "default" not in out
    out_payload = _dict_or_empty(out)
    opportunistic_payload = _dict_or_empty(out_payload.get("opportunistic"))
    assert opportunistic_payload.get("candidate_pool") == {"symbols": ["000001.SZ"]}


def test_with_plan_input_seat_state_snapshot_fails_closed_when_named_seat_missing() -> None:
    out = with_plan_input_seat_state_snapshot(
        plan_inputs={"stable": {"candidate_pool": {"symbols": ["000001.SZ"]}}},
        as_of_date="2026-04-10",
        trader_type="stable",
        account_config={"account_snapshot": {"schema_version": "account_snapshot_v2"}, "seats": {}},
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
                    "account_snapshot": {"status": "ok"},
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

    out_payload = _dict_or_empty(out)
    default_payload = _dict_or_empty(out_payload.get("default"))
    portfolio_context = _dict_or_empty(default_payload.get("portfolio_context"))
    snapshot = _dict_or_empty(portfolio_context.get("seat_state_snapshot"))
    seats = _dict_or_empty(snapshot.get("seats"))
    stable = _dict_or_empty(seats.get("stable"))
    evidence = _dict_or_empty(stable.get("evidence_source_summary"))

    assert float(stable.get("deployable_cash") or 0.0) == 0.0
    assert evidence.get("deployable_cash_source") == "account_snapshot_named_seat_missing"
    assert "account_snapshot_named_seat_missing" in _list_or_empty(
        stable.get("constraints_applied")
    )


def test_with_plan_input_seat_state_snapshot_uses_budget_limit_value_when_named_seat_exists() -> None:
    out = with_plan_input_seat_state_snapshot(
        plan_inputs={"stable": {"candidate_pool": {"symbols": ["000001.SZ"]}}},
        as_of_date="2026-04-10",
        trader_type="stable",
        account_config={
            "account_snapshot": {"schema_version": "account_snapshot_v2"},
            "seats": {"stable": {"deployable_cash": 12000.0, "reserved_cash": 0.0, "positions": {}}},
        },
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
                    "account_snapshot": {"status": "ok"},
                    "account_exposure": {"status": "ok"},
                    "performance_evidence": {"status": "ok"},
                    "risk_hard_limits": {"status": "ok"},
                },
            },
        },
        load_json=lambda path: {
            "schema_version": 1,
            "seats": {
                "stable": {
                    "deployable_cash": 12000.0,
                    "reserved_cash": 0.0,
                    "positions": {},
                }
            },
        },
    )

    out_payload = _dict_or_empty(out)
    default_payload = _dict_or_empty(out_payload.get("default"))
    portfolio_context = _dict_or_empty(default_payload.get("portfolio_context"))
    snapshot = _dict_or_empty(portfolio_context.get("seat_state_snapshot"))
    seats = _dict_or_empty(snapshot.get("seats"))
    stable = _dict_or_empty(seats.get("stable"))

    assert float(stable.get("approved_buying_power") or 0.0) == 25000.0
    assert float(stable.get("deployable_cash") or 0.0) == 12000.0
