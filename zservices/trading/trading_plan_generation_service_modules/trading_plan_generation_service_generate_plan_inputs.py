"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py
文件名：trading_plan_generation_service_generate_plan_inputs.py
文件职责：
- 承载 `trading_plan_generation_service_generate.py` 中与 `plan_inputs / seat_state_snapshot` 相关的纯 helper；
- 保持主脚本 `generate_trading_plan_for_date` 作为稳定入口；
- 子模块不直接作为对外稳定入口。
"""

from __future__ import annotations

import json
from typing import Any, Callable


def build_seat_ownership_summary_from_signals_list(
    signals_list: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    if not isinstance(signals_list, list) or not signals_list:
        return None

    owned_symbols: list[str] = []
    shared_symbols: list[str] = []
    found = False
    for row in signals_list:
        if not isinstance(row, dict):
            continue
        owner = str(row.get("owner_trader") or "").strip()
        seat_id = str(row.get("seat_id") or "").strip()
        supporting = row.get("supporting_traders") if isinstance(row.get("supporting_traders"), list) else []
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        if owner or seat_id:
            found = True
            owned_symbols.append(symbol)
        if supporting:
            shared_symbols.append(symbol)
    if not found:
        return None
    return {
        "owned_symbols": list(dict.fromkeys(owned_symbols)),
        "shared_symbols": list(dict.fromkeys(shared_symbols)),
        "legacy_unassigned_symbols": [],
        "owner_assignment_method": "signal_payload_owner_v1",
    }


def build_team_seat_budget_feedback(*, team_budget: dict[str, Any] | None, trader_type: str) -> dict[str, Any]:
    payload = team_budget if isinstance(team_budget, dict) else {}
    seat_id = str(trader_type or "").strip()
    seats = payload.get("seats") if isinstance(payload.get("seats"), dict) else {}
    seat_row = seats.get(seat_id) if isinstance(seats.get(seat_id), dict) else {}
    perf = seat_row.get("performance_evidence") if isinstance(seat_row.get("performance_evidence"), dict) else {}
    evidence = payload.get("evidence_source_summary") if isinstance(payload.get("evidence_source_summary"), dict) else {}

    out: dict[str, Any] = {
        "facts_only": True,
        "seat_id": seat_id,
        "budget_version": payload.get("budget_version"),
        "apply_mode_effective": payload.get("apply_mode_effective"),
        "mode": payload.get("mode"),
        "status": str(seat_row.get("status") or (payload.get("status") if not seat_row else "missing") or "missing"),
        "reason": payload.get("reason") if not seat_row else "ok",
        "constraints_applied": list(seat_row.get("constraints_applied") or []),
        "current_position_count": int(seat_row.get("current_position_count") or 0),
        "current_position_symbols": [str(x) for x in (seat_row.get("current_position_symbols") or [])[:10] if str(x)],
        "seat_cash": seat_row.get("seat_cash"),
        "reserved_cash": seat_row.get("reserved_cash"),
        "deployable_cash": seat_row.get("deployable_cash"),
        "performance_evidence_status": str(perf.get("status") or "missing"),
        "performance_available_horizons": [int(x) for x in (perf.get("available_horizons") or []) if str(x)],
        "evidence_source_summary": {
            "seat_ledger_status": ((evidence.get("seat_ledger") or {}).get("status") if isinstance(evidence.get("seat_ledger"), dict) else None),
            "account_exposure_status": ((evidence.get("account_exposure") or {}).get("status") if isinstance(evidence.get("account_exposure"), dict) else None),
            "performance_evidence_status": ((evidence.get("performance_evidence") or {}).get("status") if isinstance(evidence.get("performance_evidence"), dict) else None),
            "risk_hard_limits_status": ((evidence.get("risk_hard_limits") or {}).get("status") if isinstance(evidence.get("risk_hard_limits"), dict) else None),
        },
    }
    if not seat_row:
        out["reason"] = "seat_missing_in_team_budget"
    return out


def build_plan_input_seat_state_snapshot(
    *,
    as_of_date: str,
    trader_type: str | None,
    account_config: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    load_json: Callable[[str], dict[str, Any] | None],
) -> dict[str, Any] | None:
    if not isinstance(account_config, dict) or not isinstance(diagnostics, dict):
        diagnostics = diagnostics if isinstance(diagnostics, dict) else {}
        if not isinstance(account_config, dict):
            return None

    budget = diagnostics.get("team_seat_budget") if isinstance(diagnostics.get("team_seat_budget"), dict) else {}
    exposure = diagnostics.get("team_account_exposure") if isinstance(diagnostics.get("team_account_exposure"), dict) else {}
    seats_budget = budget.get("seats") if isinstance(budget.get("seats"), dict) else {}

    seat_ledger_meta = account_config.get("seat_ledger") if isinstance(account_config.get("seat_ledger"), dict) else {}
    seat_ledger_path = str(seat_ledger_meta.get("path") or "").strip()
    seat_ledger = load_json(seat_ledger_path) if seat_ledger_path else {}
    ledger_seats = seat_ledger.get("seats") if isinstance(seat_ledger.get("seats"), dict) else {}
    evidence = budget.get("evidence_source_summary") if isinstance(budget.get("evidence_source_summary"), dict) else {}

    def _num(value: Any, default: float = 0.0) -> float:
        try:
            if value is None or value == "":
                return float(default)
            return float(value)
        except Exception:
            return float(default)

    seats_out: dict[str, Any] = {}
    for seat_id, budget_row_raw in list(seats_budget.items()):
        budget_row = budget_row_raw if isinstance(budget_row_raw, dict) else {}
        ledger_row = ledger_seats.get(str(seat_id)) if isinstance(ledger_seats.get(str(seat_id)), dict) else {}
        positions = ledger_row.get("positions") if isinstance(ledger_row.get("positions"), dict) else {}
        perf = budget_row.get("performance_evidence") if isinstance(budget_row.get("performance_evidence"), dict) else {}

        owner_trader = str(seat_id)
        committed_capital = 0.0
        symbol_count = 0
        sellable_symbol_count = 0
        locked_symbol_count = 0
        for _symbol, pos_row in positions.items():
            if not isinstance(pos_row, dict):
                continue
            symbol_count += 1
            if _num(pos_row.get("sellable_shares"), 0.0) > 0.0:
                sellable_symbol_count += 1
            if _num(pos_row.get("locked_shares_today"), 0.0) > 0.0:
                locked_symbol_count += 1
            shares_total = _num(pos_row.get("shares_total"), 0.0)
            avg_cost = _num(pos_row.get("avg_cost"), 0.0)
            committed_capital += max(0.0, shares_total * avg_cost)
            row_owner = str(pos_row.get("owner_trader") or "").strip()
            if row_owner:
                owner_trader = row_owner

        budget_deployable_cash = _num(budget_row.get("deployable_cash"), 0.0)
        budget_deployable_cash_limit = _num(budget_row.get("deployable_cash_limit_value"), -1.0)
        approved_buying_power = _num(budget_row.get("max_new_risk_this_cycle"), -1.0)
        if (
            approved_buying_power >= 0.0
            and budget_deployable_cash_limit >= 0.0
            and approved_buying_power <= 1.0
            and budget_deployable_cash_limit > 1.0
        ):
            approved_buying_power = float(budget_deployable_cash_limit)
        if approved_buying_power < 0.0:
            approved_buying_power = _num(budget_row.get("deployable_cash_limit_value"), -1.0)
        if approved_buying_power < 0.0:
            approved_buying_power = _num(budget_row.get("deployable_cash"), 0.0)
        if approved_buying_power < 0.0:
            approved_buying_power = 0.0
        if ledger_row:
            deployable_cash = _num(ledger_row.get("deployable_cash"), budget_deployable_cash)
            deployable_cash_source = "seat_ledger.deployable_cash"
        else:
            if budget_deployable_cash_limit >= 0.0:
                deployable_cash = float(budget_deployable_cash_limit)
                deployable_cash_source = "team_seat_budget.deployable_cash_limit_value"
            else:
                deployable_cash = float(budget_deployable_cash)
                deployable_cash_source = "team_seat_budget.deployable_cash"
        if not ledger_row and approved_buying_power <= 0.0 and budget_deployable_cash_limit >= 0.0:
            approved_buying_power = float(budget_deployable_cash_limit)
        reserved_cash = _num(ledger_row.get("reserved_cash"), _num(budget_row.get("reserved_cash"), 0.0))
        approved_buying_power = float(max(0.0, approved_buying_power))
        total_capital_estimate = float(max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power))
        constraints_applied = list(budget_row.get("constraints_applied") or [])
        if not ledger_row and deployable_cash_source != "team_seat_budget.deployable_cash":
            constraints_applied = list(
                dict.fromkeys(constraints_applied + ["seat_ledger_named_seat_missing_budget_limit_fallback"])
            )
        override_reason = str(budget_row.get("status_reason") or budget.get("reason") or "")
        if not ledger_row and deployable_cash_source == "team_seat_budget.deployable_cash_limit_value":
            override_reason = "seat_ledger_named_seat_missing_budget_limit_fallback"

        seats_out[str(seat_id)] = {
            "owner_trader": str(owner_trader or seat_id),
            "status": str(budget_row.get("status") or "missing"),
            "deployable_cash": float(deployable_cash),
            "reserved_cash": float(reserved_cash),
            "committed_capital": float(committed_capital),
            "approved_buying_power": float(approved_buying_power),
            "constraints_applied": constraints_applied,
            "override_reason": str(override_reason),
            "performance_evidence_status": str(perf.get("status") or "missing"),
            "evidence_source_summary": {
                "seat_ledger_status": ((evidence.get("seat_ledger") or {}).get("status") if isinstance(evidence.get("seat_ledger"), dict) else None),
                "account_exposure_status": ((evidence.get("account_exposure") or {}).get("status") if isinstance(evidence.get("account_exposure"), dict) else None),
                "performance_evidence_status": ((evidence.get("performance_evidence") or {}).get("status") if isinstance(evidence.get("performance_evidence"), dict) else None),
                "risk_hard_limits_status": ((evidence.get("risk_hard_limits") or {}).get("status") if isinstance(evidence.get("risk_hard_limits"), dict) else None),
                "deployable_cash_source": str(deployable_cash_source),
            },
            "positions_summary": {
                "symbol_count": int(symbol_count),
                "sellable_symbol_count": int(sellable_symbol_count),
                "locked_symbol_count": int(locked_symbol_count),
            },
            "feature_snapshot": {
                "status": str(budget_row.get("status") or "missing"),
                "total_capital_estimate": float(total_capital_estimate),
                "deployable_cash_ratio": float(min(1.0, max(0.0, deployable_cash / total_capital_estimate))),
                "reserved_cash_ratio": float(min(1.0, max(0.0, reserved_cash / total_capital_estimate))),
                "committed_capital_ratio": float(min(1.0, max(0.0, committed_capital / total_capital_estimate))),
                "approved_buying_power_ratio": float(min(1.0, max(0.0, approved_buying_power / total_capital_estimate))),
                "symbol_count": int(symbol_count),
                "sellable_symbol_count": int(sellable_symbol_count),
                "locked_symbol_count": int(locked_symbol_count),
            },
        }

    if not seats_out and ledger_seats:
        requested_trader = str(trader_type or "").strip()
        for seat_id, ledger_row_raw in list(ledger_seats.items()):
            ledger_row = ledger_row_raw if isinstance(ledger_row_raw, dict) else {}
            owner_trader = str(ledger_row.get("owner_trader") or seat_id).strip()
            if requested_trader and requested_trader not in {str(seat_id).strip(), owner_trader}:
                continue
            positions = ledger_row.get("positions") if isinstance(ledger_row.get("positions"), dict) else {}
            committed_capital = 0.0
            symbol_count = 0
            sellable_symbol_count = 0
            locked_symbol_count = 0
            for _symbol, pos_row in positions.items():
                if not isinstance(pos_row, dict):
                    continue
                symbol_count += 1
                if _num(pos_row.get("sellable_shares"), 0.0) > 0.0:
                    sellable_symbol_count += 1
                if _num(pos_row.get("locked_shares_today"), 0.0) > 0.0:
                    locked_symbol_count += 1
                committed_capital += max(
                    0.0,
                    _num(pos_row.get("shares_total"), 0.0) * _num(pos_row.get("avg_cost"), 0.0),
                )
            deployable_cash = _num(ledger_row.get("deployable_cash"), 0.0)
            reserved_cash = _num(ledger_row.get("reserved_cash"), 0.0)
            seats_out[str(seat_id)] = {
                "owner_trader": owner_trader or str(seat_id),
                "status": "active" if deployable_cash > 0.0 or committed_capital > 0.0 else "missing",
                "deployable_cash": float(max(0.0, deployable_cash)),
                "reserved_cash": float(max(0.0, reserved_cash)),
                "committed_capital": float(max(0.0, committed_capital)),
                "approved_buying_power": float(max(0.0, deployable_cash)),
                "constraints_applied": ["seat_ledger_only_fallback"],
                "override_reason": "seat_state_snapshot_fallback_from_ledger",
                "performance_evidence_status": "missing",
                "evidence_source_summary": {
                    "seat_ledger_status": "ok",
                    "account_exposure_status": None,
                    "performance_evidence_status": None,
                    "risk_hard_limits_status": None,
                },
                "positions_summary": {
                    "symbol_count": int(symbol_count),
                    "sellable_symbol_count": int(sellable_symbol_count),
                    "locked_symbol_count": int(locked_symbol_count),
                },
                "feature_snapshot": {
                    "status": "fallback",
                    "total_capital_estimate": float(max(1.0, committed_capital + deployable_cash + reserved_cash)),
                    "deployable_cash_ratio": None,
                    "reserved_cash_ratio": None,
                    "committed_capital_ratio": None,
                    "approved_buying_power_ratio": None,
                    "symbol_count": int(symbol_count),
                    "sellable_symbol_count": int(sellable_symbol_count),
                    "locked_symbol_count": int(locked_symbol_count),
                },
            }
            if requested_trader:
                break

    if not seats_out:
        return None

    seat_schema_version = None
    try:
        seat_schema_version = int(seat_ledger.get("schema_version")) if seat_ledger.get("schema_version") is not None else None
    except Exception:
        seat_schema_version = None
    seat_ledger_version = f"seat_ledger_v{seat_schema_version}" if seat_schema_version is not None else None

    return {
        "facts_only": True,
        "read_only": True,
        "as_of_date": str(as_of_date),
        "source_versions": {
            "seat_ledger_version": seat_ledger_version,
            "exposure_version": str(exposure.get("exposure_version") or "") or None,
            "budget_version": str(budget.get("budget_version") or "") or ("seat_ledger_only_fallback_v1" if not seats_budget else None),
        },
        "artifacts": {
            "seat_ledger_last_path": seat_ledger_path or None,
            "team_account_exposure_last_path": str(((exposure.get("artifacts") or {}).get("last_path") if isinstance(exposure.get("artifacts"), dict) else "") or "") or None,
            "team_seat_budget_last_path": str(((budget.get("artifacts") or {}).get("last_path") if isinstance(budget.get("artifacts"), dict) else "") or "") or None,
        },
        "seats": seats_out,
    }


def with_plan_input_seat_state_snapshot(
    *,
    plan_inputs: dict[str, Any] | None,
    as_of_date: str,
    trader_type: str | None,
    account_config: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    load_json: Callable[[str], dict[str, Any] | None],
) -> dict[str, Any] | None:
    snapshot = build_plan_input_seat_state_snapshot(
        as_of_date=str(as_of_date),
        trader_type=str(trader_type or "").strip() or None,
        account_config=account_config,
        diagnostics=diagnostics,
        load_json=load_json,
    )
    if not isinstance(snapshot, dict) or not snapshot:
        return plan_inputs if isinstance(plan_inputs, dict) else None

    out = json.loads(json.dumps(plan_inputs if isinstance(plan_inputs, dict) else {}, ensure_ascii=False))
    default_payload = out.get("default") if isinstance(out.get("default"), dict) else {}
    portfolio_context = default_payload.get("portfolio_context") if isinstance(default_payload.get("portfolio_context"), dict) else {}
    portfolio_context["seat_state_snapshot"] = snapshot

    diagnostics_payload = diagnostics if isinstance(diagnostics, dict) else {}
    market_env = diagnostics_payload.get("market_env") if isinstance(diagnostics_payload.get("market_env"), dict) else {}
    if market_env:
        portfolio_context["market_env_snapshot"] = {
            "status": str(market_env.get("status") or "missing"),
            "environment": str(market_env.get("environment") or ""),
            "confidence": market_env.get("confidence"),
            "risk_level": str(market_env.get("risk_level") or ""),
            "trend_direction": str(market_env.get("trend_direction") or ""),
            "trend_strength": market_env.get("trend_strength"),
            "volatility_state": str(market_env.get("volatility_state") or ""),
        }
    default_payload["portfolio_context"] = portfolio_context
    out["default"] = default_payload
    return out


def without_held_add_experiment_flag_for_trader(
    *,
    plan_inputs: dict[str, Any] | None,
    trader_type: str | None,
) -> dict[str, Any] | None:
    if not isinstance(plan_inputs, dict):
        return None
    trader_label = str(trader_type or "").strip()
    if not trader_label:
        return json.loads(json.dumps(plan_inputs, ensure_ascii=False))

    out = json.loads(json.dumps(plan_inputs, ensure_ascii=False))
    default_payload = out.get("default") if isinstance(out.get("default"), dict) else {}
    portfolio_context = default_payload.get("portfolio_context") if isinstance(default_payload.get("portfolio_context"), dict) else {}
    experiment_flags = portfolio_context.get("experiment_flags") if isinstance(portfolio_context.get("experiment_flags"), dict) else {}
    flag_key = f"{trader_label}_held_add"
    if flag_key in experiment_flags:
        updated_flags = dict(experiment_flags)
        updated_flags.pop(flag_key, None)
        if updated_flags:
            portfolio_context["experiment_flags"] = updated_flags
        else:
            portfolio_context.pop("experiment_flags", None)
        default_payload["portfolio_context"] = portfolio_context
        out["default"] = default_payload
    return out
