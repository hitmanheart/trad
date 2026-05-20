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
from collections.abc import Callable
from typing import Any

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

READONLY_PLAN_INPUTS_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    TypeError,
    ValueError,
    OverflowError,
    AttributeError,
    KeyError,
)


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
        except (TypeError, ValueError, OverflowError):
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
    except (TypeError, ValueError, OverflowError):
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


def _build_generation_payload_for_target(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    trader_type: str | None,
) -> dict[str, Any]:
    payload_root = plan_inputs_payload if isinstance(plan_inputs_payload, dict) else {}
    if trader_type is None:
        default_payload = payload_root.get("default")
        return dict(default_payload) if isinstance(default_payload, dict) else {}

    default_payload = payload_root.get("default") if isinstance(payload_root.get("default"), dict) else {}
    trader_payload = payload_root.get(trader_type) if isinstance(payload_root.get(trader_type), dict) else {}
    out = dict(default_payload)
    for nested_key in ("candidate_pool", "portfolio_context"):
        if isinstance(default_payload.get(nested_key), dict) or isinstance(trader_payload.get(nested_key), dict):
            out[nested_key] = {
                **(default_payload.get(nested_key) if isinstance(default_payload.get(nested_key), dict) else {}),
                **(trader_payload.get(nested_key) if isinstance(trader_payload.get(nested_key), dict) else {}),
            }
    out.update(trader_payload)
    return out


def _prepare_payload_snapshot_context(
    *,
    payload: dict[str, Any] | None,
    snapshot_auto_exclusions_cache: dict[str, tuple[set[str], dict[str, Any]]],
    as_of_date: str,
    cfg: Any,
    data_manager: Any,
    extract_excluded_symbols_from_plan_inputs_payload,
    extract_stock_selection_snapshot_path,
    try_load_json,
    filter_stock_selection_snapshot_excluding_symbols,
    compute_auto_exclusions_for_snapshot,
) -> dict[str, Any]:
    payload_dict = payload if isinstance(payload, dict) else {}
    excluded_symbols = extract_excluded_symbols_from_plan_inputs_payload(payload_dict)
    excluded_info: dict[str, Any] | None = None
    if excluded_symbols:
        cp = payload_dict.get("candidate_pool") if isinstance(payload_dict.get("candidate_pool"), dict) else {}
        excluded_info = {
            "count": int(len(excluded_symbols)),
            "preview": sorted(list(excluded_symbols))[:10],
            "reason": cp.get("excluded_reason"),
        }

    snapshot_path = str(extract_stock_selection_snapshot_path(payload_dict) or "")
    snapshot = try_load_json(snapshot_path)
    snapshot_universe_exclusions: dict[str, Any] | None = None
    local_market_data_preflight_diag: dict[str, Any] | None = None
    if isinstance(snapshot, dict):
        try:
            ue = snapshot.get("universe_exclusions")
            snapshot_universe_exclusions = dict(ue) if isinstance(ue, dict) else None
        except (TypeError, ValueError):
            snapshot_universe_exclusions = None

        if excluded_symbols:
            snapshot = filter_stock_selection_snapshot_excluding_symbols(
                snapshot,
                excluded_symbols=excluded_symbols,
            )

        if snapshot_path and bool(getattr(cfg, "enable_local_market_data_preflight", True)):
            cached = snapshot_auto_exclusions_cache.get(snapshot_path)
            if cached is None:
                auto_excluded, auto_diag = compute_auto_exclusions_for_snapshot(
                    snapshot=snapshot,
                    as_of_date=str(as_of_date),
                    cfg=cfg,
                    data_manager=data_manager,
                )
                snapshot_auto_exclusions_cache[snapshot_path] = (set(auto_excluded), dict(auto_diag))
                cached = snapshot_auto_exclusions_cache.get(snapshot_path)
            auto_excluded, auto_diag = cached if cached is not None else (set(), {})
            if isinstance(auto_diag, dict) and auto_diag:
                local_market_data_preflight_diag = dict(auto_diag)
            if isinstance(auto_diag, dict) and str(auto_diag.get("status") or "") == "error":
                reason = str(auto_diag.get("reason") or "local_market_data_preflight_failed")
                detail = ""
                pf = auto_diag.get("preflight_error")
                if isinstance(pf, dict):
                    for key in ("error", "reason", "message"):
                        if pf.get(key):
                            detail = str(pf.get(key))
                            break
                if detail:
                    raise RuntimeError(f"local_market_data_preflight_failed: {reason}: {detail}")
                raise RuntimeError(f"local_market_data_preflight_failed: {reason}")
            if auto_excluded:
                excluded_symbols |= set(auto_excluded)
                snapshot = filter_stock_selection_snapshot_excluding_symbols(
                    snapshot,
                    excluded_symbols=excluded_symbols,
                )
                if excluded_info is None:
                    excluded_info = {"count": 0, "preview": [], "reason": None}
                excluded_info = dict(excluded_info)
                excluded_info["auto_exclusions"] = {
                    "count": int(len(auto_excluded)),
                    "preview": sorted(list(auto_excluded))[:10],
                    "diagnostics": dict(auto_diag),
                }

    return {
        "excluded_symbols": set(excluded_symbols),
        "excluded_info": dict(excluded_info) if isinstance(excluded_info, dict) else None,
        "snapshot_path": snapshot_path,
        "snapshot": dict(snapshot) if isinstance(snapshot, dict) else None,
        "snapshot_universe_exclusions": (
            dict(snapshot_universe_exclusions) if isinstance(snapshot_universe_exclusions, dict) else None
        ),
        "local_market_data_preflight_diag": (
            dict(local_market_data_preflight_diag)
            if isinstance(local_market_data_preflight_diag, dict)
            else None
        ),
    }


def _build_local_market_data_preflight_team_diagnostics(
    local_market_data_preflight_diag: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(local_market_data_preflight_diag, dict) or not local_market_data_preflight_diag:
        return None
    pf = (
        local_market_data_preflight_diag.get("preflight")
        if isinstance(local_market_data_preflight_diag.get("preflight"), dict)
        else {}
    )
    pfe_obj = local_market_data_preflight_diag.get("preflight_error")
    pfe: dict[str, Any] | None = dict(pfe_obj) if isinstance(pfe_obj, dict) else None
    pfe_out: dict[str, Any] | None = None
    if isinstance(pfe, dict):
        pfe_out = {
            k: pfe.get(k)
            for k in (
                "status",
                "reason",
                "error",
                "missing_files",
                "behind_count",
                "insufficient_history",
            )
            if k in pfe
        }
    return {
        "local_market_data_preflight": {
            "status": local_market_data_preflight_diag.get("status"),
            "reason": local_market_data_preflight_diag.get("reason"),
            "as_of_date": local_market_data_preflight_diag.get("as_of_date"),
            "candidate_symbols_checked": local_market_data_preflight_diag.get("candidate_symbols_checked"),
            "excluded": {
                "total": local_market_data_preflight_diag.get("excluded_total"),
                "behind": local_market_data_preflight_diag.get("excluded_behind"),
                "insufficient_history": local_market_data_preflight_diag.get("excluded_insufficient_history"),
                "not_tradable_as_of": local_market_data_preflight_diag.get("excluded_not_tradable_as_of"),
                "preview": list((local_market_data_preflight_diag.get("excluded_preview") or [])[:10]),
            },
            "preflight": {
                k: pf.get(k)
                for k in (
                    "status",
                    "need_start_yyyymmdd",
                    "need_end_yyyymmdd",
                    "window_start",
                    "window_end_iso",
                    "checked",
                    "missing_files",
                    "behind_count",
                    "insufficient_history",
                    "excluded_symbols_count",
                    "max_date_global",
                    "min_date_global",
                    "degraded",
                    "cache_hit",
                )
                if k in pf
            },
            "preflight_error": pfe_out,
        },
        "local_market_data_preflight_artifacts": {
            "last": "runtime_data/local_market_data_preflight_last.json"
        },
    }


def _extract_plan_input_seat_state_snapshot(
    plan_inputs_payload: dict[str, Any] | None,
    trader_type: str,
) -> dict[str, Any] | None:
    payload = plan_inputs_payload if isinstance(plan_inputs_payload, dict) else {}
    trader_keys = [str(trader_type or "").strip(), "default"]
    for key in trader_keys:
        if not key:
            continue
        node = payload.get(key) if isinstance(payload.get(key), dict) else {}
        portfolio_context = node.get("portfolio_context") if isinstance(node.get("portfolio_context"), dict) else {}
        snapshot = portfolio_context.get("seat_state_snapshot")
        if isinstance(snapshot, dict):
            return dict(snapshot)
    return None


def _build_order_builder_seat_state_snapshot(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    as_of_date: str,
    trader_type: str,
    account_config: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    load_json,
) -> dict[str, Any] | None:
    enriched = with_plan_input_seat_state_snapshot(
        plan_inputs=plan_inputs_payload,
        as_of_date=str(as_of_date),
        trader_type=str(trader_type or "default"),
        account_config=account_config,
        diagnostics=diagnostics,
        load_json=load_json,
    )
    return _extract_plan_input_seat_state_snapshot(enriched, str(trader_type or "default"))


def _build_default_order_builder_plan_inputs_with_live_team_budget(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    as_of_date: str,
    trader_types: list[str] | None,
    signals: dict[str, dict[str, Any]] | None,
    account_config: dict[str, Any] | None,
    cfg: Any,
    risk_hard_limits: dict[str, Any] | None,
    load_json,
) -> dict[str, Any] | None:
    if not isinstance(account_config, dict):
        return plan_inputs_payload
    signals_list = [
        {"symbol": str(sym), **(row if isinstance(row, dict) else {})}
        for sym, row in list((signals or {}).items())
        if str(sym or "").strip()
    ]
    if not signals_list:
        return plan_inputs_payload
    try:
        from zservices.trading.team_account_exposure_service import build_team_account_exposure_snapshot
        from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot
    except (ImportError, AttributeError):
        return plan_inputs_payload

    budget_trader_types = [str(x) for x in (trader_types or []) if str(x).strip()]
    if not budget_trader_types:
        budget_trader_types = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)

    try:
        live_account_exposure = build_team_account_exposure_snapshot(
            as_of_date=str(as_of_date),
            account_config=account_config,
            signals_list=list(signals_list),
        )
        live_team_budget = build_team_seat_budget_snapshot(
            as_of_date=str(as_of_date),
            trader_types=list(budget_trader_types),
            signals_list=list(signals_list),
            account_config=account_config,
            cfg=cfg,
            risk_hard_limits=dict(risk_hard_limits or {}),
            account_exposure=dict(live_account_exposure or {}),
        )
        return with_plan_input_seat_state_snapshot(
            plan_inputs=plan_inputs_payload,
            as_of_date=str(as_of_date),
            trader_type="default",
            account_config=account_config,
            diagnostics={
                "team_account_exposure": dict(live_account_exposure or {}),
                "team_seat_budget": dict(live_team_budget or {}),
            },
            load_json=load_json,
        )
    except READONLY_PLAN_INPUTS_EXCEPTIONS:
        return plan_inputs_payload


def _maybe_preseed_plan_inputs_with_preview_seat_state_snapshot(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    as_of_date: str,
    trader_type: str | None,
    trader_types: list[str] | None,
    snapshot: dict[str, Any] | None,
    account_config: dict[str, Any] | None,
    cfg: Any,
    risk_hard_limits: dict[str, Any] | None,
    load_json,
) -> dict[str, Any] | None:
    target_label = str(trader_type or "default")
    if not isinstance(account_config, dict):
        return plan_inputs_payload
    if isinstance(_extract_plan_input_seat_state_snapshot(plan_inputs_payload, target_label), dict):
        return plan_inputs_payload

    preview_trader_types: list[str] = []
    by_trader = snapshot.get("stock_selection_by_trader") if isinstance(snapshot, dict) else {}
    if isinstance(by_trader, dict):
        preview_trader_types.extend(sorted(str(k) for k in by_trader.keys() if str(k).strip()))
    if isinstance(trader_types, list):
        preview_trader_types.extend(
            str(x) for x in trader_types if str(x).strip() and str(x).strip() != "default"
        )
    if target_label != "default":
        preview_trader_types.append(target_label)
    if not preview_trader_types:
        preview_trader_types = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    preview_trader_types = list(dict.fromkeys(preview_trader_types))

    try:
        from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

        preview_budget = build_team_seat_budget_snapshot(
            as_of_date=str(as_of_date),
            trader_types=list(preview_trader_types),
            signals_list=[],
            account_config=account_config,
            cfg=cfg,
            risk_hard_limits=dict(risk_hard_limits or {}),
            account_exposure={},
        )
        return with_plan_input_seat_state_snapshot(
            plan_inputs=plan_inputs_payload,
            as_of_date=str(as_of_date),
            trader_type=str(target_label),
            account_config=account_config,
            diagnostics={"team_seat_budget": dict(preview_budget or {})},
            load_json=load_json,
        )
    except READONLY_PLAN_INPUTS_EXCEPTIONS:
        return plan_inputs_payload
